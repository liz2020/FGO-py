"""FastAPI web server with task queue and WebSocket status streaming."""
import asyncio
import base64
import cv2
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import fgoDevice
from fgoLogging import getLogger
from fgoTaskQueue import Task, task_queue, task_worker, run_auto_battle, is_auto_battle_active, cancel_auto_battle, configure_progress
from fgoQuestCatalog import get_catalog

logger = getLogger('WebNew')


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _loop
    _loop = asyncio.get_running_loop()
    # Start the task worker thread
    task_worker.start()
    logger.info("Task worker started")
    yield


app = FastAPI(title="FGO-py", lifespan=lifespan)

# Serve static files (CSS/JS/images if any)
static_path = Path(__file__).parent / "fgoWebUI"
app.mount("/static", StaticFiles(directory=str(static_path)), name="static")


# --- WebSocket connection manager ---

class ConnectionManager:
    def __init__(self):
        self.active: list[tuple[WebSocket, asyncio.Queue]] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        queue = asyncio.Queue()
        self.active.append((websocket, queue))
        return queue

    def disconnect(self, websocket: WebSocket):
        self.active = [(ws, q) for ws, q in self.active if ws is not websocket]

    def enqueue(self, message: dict):
        """Thread-safe: put message into all connected clients' queues."""
        for _, queue in self.active[:]:
            queue.put_nowait(message)


ws_manager = ConnectionManager()

# Bridge: task_queue broadcasts sync events → ConnectionManager queues
_loop: asyncio.AbstractEventLoop | None = None


def _on_task_event(event: dict):
    """Called from worker thread; thread-safely enqueues event for all WebSocket clients."""
    loop = _loop
    if loop and loop.is_running():
        loop.call_soon_threadsafe(ws_manager.enqueue, event)


task_queue.subscribe(_on_task_event)


# --- Pydantic models ---

class QuestItem(BaseModel):
    quest: list[int]
    count: int


class AddTaskRequest(BaseModel):
    type: str  # "operation" | "battle" | "loop" | ...
    params: dict = {}
    children: list[dict] = []  # only for "loop" tasks


class MoveRequest(BaseModel):
    position: int


class ReorderRequest(BaseModel):
    # Legacy flat reorder: pending top-level ids only.
    ids: list[str] | None = None
    # Hierarchical reorder used by drag-and-drop; preserves loop nesting +
    # exact drop position. items: [{"id": str, "children": [ids]?}, ...]
    items: list[dict] | None = None


class LoopPatchRequest(BaseModel):
    remaining: int | None = None
    infinite: bool | None = None


class LoopChildRequest(BaseModel):
    task_id: str


class AutoBattleRequest(BaseModel):
    auto_select_support: bool = True
    skip_story: bool = True
    timeout_s: int = 180
    idle_action_delay_s: float = 0.5
    support_name: str = ""


# --- REST endpoints ---

@app.get("/")
async def root():
    html_path = static_path / "queue.html"
    return HTMLResponse(html_path.read_text(encoding="utf-8"))


@app.get("/api/queue")
async def get_queue():
    return task_queue.get_state()


VALID_TASK_TYPES = ("operation", "battle", "find_next_chapter", "start_auto_battle", "auto_interlude", "wait", "stop_emulator", "start_emulator", "launch_game", "loop")
VALID_CHILD_TYPES = ("operation", "battle", "find_next_chapter", "start_auto_battle", "auto_interlude", "wait", "stop_emulator", "start_emulator", "launch_game")


@app.post("/api/queue")
async def add_task(req: AddTaskRequest):
    if req.type not in VALID_TASK_TYPES:
        raise HTTPException(400, f"Unknown task type: {req.type}")
    if req.type == "loop":
        # Validate loop params
        remaining = req.params.get("remaining", 1)
        infinite = req.params.get("infinite", False)
        if not infinite and remaining < 1:
            raise HTTPException(400, "remaining must be >= 1")
        children = []
        for cd in req.children:
            if cd.get("type") not in VALID_CHILD_TYPES:
                raise HTTPException(400, f"Invalid child task type: {cd.get('type')}")
            children.append(Task(type=cd["type"], params=cd.get("params", {})))
        task = Task(type="loop", params={"remaining": remaining, "infinite": infinite}, children=children)
    else:
        task = Task(type=req.type, params=req.params)
    task_queue.add(task)
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"id": task.id, "task": task.to_dict()}


@app.delete("/api/queue/{task_id}")
async def remove_task(task_id: str):
    if not task_queue.remove(task_id):
        raise HTTPException(404, "Task not found in queue")
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"ok": True}


@app.patch("/api/queue/{loop_id}")
async def patch_loop(loop_id: str, req: LoopPatchRequest):
    """Update a pending loop task's remaining count and/or infinite flag."""
    if not task_queue.update_loop(loop_id, req.remaining, req.infinite):
        raise HTTPException(404, "Loop task not found in queue")
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"ok": True}


@app.post("/api/queue/{loop_id}/add-child")
async def add_child(loop_id: str, req: LoopChildRequest):
    """Move a pending task into a loop's children list."""
    if not task_queue.add_child_to_loop(loop_id, req.task_id):
        raise HTTPException(400, "Loop or task not found, or task is a loop")
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"ok": True}


@app.post("/api/queue/{loop_id}/remove-child")
async def remove_child(loop_id: str, req: LoopChildRequest):
    """Remove a child from a loop and place it back in the pending queue."""
    if not task_queue.remove_child_from_loop(loop_id, req.task_id):
        raise HTTPException(404, "Loop or child not found")
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"ok": True}


@app.post("/api/control/start")
async def control_start():
    task_queue.start()
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"ok": True}


@app.post("/api/control/cancel")
async def control_cancel():
    task_queue.cancel()
    return {"ok": True}


@app.post("/api/queue/reorder")
async def reorder_queue(req: ReorderRequest):
    if req.items is not None:
        ok = task_queue.set_order(req.items)
    elif req.ids is not None:
        ok = task_queue.reorder(req.ids)
    else:
        raise HTTPException(400, "Provide 'ids' or 'items'")
    if not ok:
        raise HTTPException(400, "Invalid order payload")
    state = task_queue.get_state()
    ws_manager.enqueue({"event": "state_updated", "state": state})
    return {"ok": True}


@app.post("/api/control/auto-battle")
async def auto_battle(req: AutoBattleRequest | None = None):
    if task_queue.is_busy():
        raise HTTPException(409, "A task is currently running")
    if is_auto_battle_active():
        raise HTTPException(409, "Auto battle already running")

    def _broadcast(event):
        loop = _loop
        if loop and loop.is_running():
            loop.call_soon_threadsafe(ws_manager.enqueue, event)

    auto_select_support = True if req is None else req.auto_select_support
    skip_story = True if req is None else req.skip_story
    timeout_s = 180 if req is None else req.timeout_s
    idle_action_delay_s = 0.5 if req is None else req.idle_action_delay_s
    support_name = "" if req is None else req.support_name.strip()
    if timeout_s < 1:
        raise HTTPException(400, "timeout_s must be >= 1")
    if idle_action_delay_s < 0:
        raise HTTPException(400, "idle_action_delay_s must be >= 0")
    if not run_auto_battle(
        _broadcast,
        auto_select_support=auto_select_support,
        skip_story=skip_story,
        timeout_s=timeout_s,
        idle_action_delay_s=idle_action_delay_s,
        support_name=support_name,
    ):
        raise HTTPException(409, "Cannot start auto battle")
    return {"ok": True}


@app.post("/api/control/auto-battle/cancel")
async def auto_battle_cancel():
    if not is_auto_battle_active():
        raise HTTPException(404, "No auto battle running")
    cancel_auto_battle()
    return {"ok": True}


@app.get("/api/control/auto-battle/status")
async def auto_battle_status():
    return {"active": is_auto_battle_active()}


class TapRequest(BaseModel):
    x: int
    y: int


class SwipeRequest(BaseModel):
    x1: int
    y1: int
    x2: int
    y2: int
    duration: int = 300


class HoldRequest(BaseModel):
    x: int
    y: int
    duration: int = 1000


@app.post("/api/input/tap")
async def input_tap(req: TapRequest):
    if not fgoDevice.device.available:
        raise HTTPException(503, "Device not available")
    # Run in thread — touch uses time.sleep internally
    await asyncio.to_thread(fgoDevice.device.I.touch, (req.x, req.y))
    return {"ok": True}


@app.post("/api/input/swipe")
async def input_swipe(req: SwipeRequest):
    if not fgoDevice.device.available:
        raise HTTPException(503, "Device not available")
    await asyncio.to_thread(
        fgoDevice.device.I.swipe, (req.x1, req.y1), (req.x2, req.y2), req.duration
    )
    return {"ok": True}


@app.post("/api/input/hold")
async def input_hold(req: HoldRequest):
    if not fgoDevice.device.available:
        raise HTTPException(503, "Device not available")

    def _hold():
        import ctypes, time
        user32 = ctypes.windll.user32
        dev = fgoDevice.device.I
        x = int(req.x * dev._scale_x)
        y = int(req.y * dev._scale_y)
        lparam = x | (y << 16)
        user32.PostMessageW(dev._render_hwnd, dev.WM_MOUSEMOVE, 0, lparam)
        time.sleep(0.01)
        user32.PostMessageW(dev._render_hwnd, dev.WM_LBUTTONDOWN, dev.MK_LBUTTON, lparam)
        time.sleep(req.duration / 1000.0)
        user32.PostMessageW(dev._render_hwnd, dev.WM_LBUTTONUP, 0, lparam)

    await asyncio.to_thread(_hold)
    return {"ok": True}


@app.get("/api/quests")
async def get_quests(lang: str = "zh"):
    return get_catalog(lang)


@app.post("/api/reconnect")
async def reconnect_device():
    """Try to reconnect to the device (e.g., after emulator starts)."""
    active = task_queue.current
    if active and active.status == "active" and active.type == "start_emulator":
        raise HTTPException(503, "Device reconnect in progress")
    pending = getattr(fgoDevice, '_pending_device_name', None)
    if not pending:
        raise HTTPException(400, "No device name configured")
    try:
        def _reconnect():
            with fgoDevice.reconnect_lock:
                fgoDevice.device = fgoDevice.Device(pending)
                return fgoDevice.device.name
        device_name = await asyncio.to_thread(_reconnect)
        return {"ok": True, "device": device_name}
    except Exception as e:
        raise HTTPException(503, f"Device not available: {e}")


@app.post("/api/screenshot")
async def screenshot():
    if not fgoDevice.device.available:
        active = task_queue.current
        if active and active.status == "active" and active.type == "start_emulator":
            raise HTTPException(503, "Device reconnect in progress")
        # Try to reconnect automatically if we know the device name
        pending = getattr(fgoDevice, '_pending_device_name', None)
        if pending:
            try:
                def _reconnect():
                    if not fgoDevice.reconnect_lock.acquire(blocking=False):
                        return False
                    try:
                        fgoDevice.device = fgoDevice.Device(pending)
                        return True
                    finally:
                        fgoDevice.reconnect_lock.release()
                await asyncio.to_thread(_reconnect)
            except Exception:
                pass
        if not fgoDevice.device.available:
            raise HTTPException(503, "Device not available")

    def _capture():
        device = fgoDevice.device
        capture = getattr(device.O, "screenshot_native", device.screenshot)
        img = capture()
        if img is None:
            raise HTTPException(503, "Screenshot unavailable")
        _, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return base64.b64encode(buf.tobytes()).decode()

    data = await asyncio.to_thread(_capture)
    return {"image": data}


# --- WebSocket ---

@app.websocket("/ws/status")
async def ws_status(websocket: WebSocket):
    queue = await ws_manager.connect(websocket)
    try:
        # Send current state on connect
        await websocket.send_json({
            "event": "state_updated",
            "state": task_queue.get_state(),
        })

        # Two concurrent tasks: read from queue (push to client) + keep-alive (read from client)
        async def _sender():
            while True:
                msg = await queue.get()
                await websocket.send_text(json.dumps(msg, ensure_ascii=False))

        async def _receiver():
            while True:
                await websocket.receive_text()

        await asyncio.gather(_sender(), _receiver())
    except (WebSocketDisconnect, Exception):
        ws_manager.disconnect(websocket)


@app.get("/api/device-status")
async def device_status():
    """Check if the emulator device is currently available."""
    return {"available": fgoDevice.device.available}


# --- Entry point ---

def main(config=None, port: int = 15000):
    import uvicorn
    # Configure progress reporting to emu manager
    instance_index = fgoDevice.configuredLDPlayerIndex(0)
    configure_progress('http://127.0.0.1:15100', instance_index)
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
