"""Native web previews must not change automation screenshot coordinates."""

import ast
import asyncio
import base64
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import cv2
import numpy
import pytest
from fastapi import HTTPException


ROOT = Path(__file__).parent.parent / "FGO-py"


@pytest.mark.parametrize("shape", [(1280, 720, 3), (720, 1280, 3)])
def test_native_preview_preserves_orientation_and_detection_stays_normalized(shape):
    tree = ast.parse((ROOT / "fgoDevice.py").read_text(encoding="utf-8"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LDPlayerDevice")
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name in {"screenshot", "screenshot_native"}]
    ns = {}
    exec(compile(ast.Module(body=methods, type_ignores=[]), "fgoDevice.py", "exec"), ns)
    device = SimpleNamespace(_opengl=MagicMock())
    frame = numpy.zeros(shape, dtype=numpy.uint8)
    device._opengl.screenshot.return_value = frame
    device.screenshot_native = lambda: ns["screenshot_native"](device)
    assert device.screenshot_native() is frame
    assert ns["screenshot"](device).shape == (720, 1280, 3)
    device._opengl.screenshot.return_value = None
    assert ns["screenshot"](device) is None


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("missing", [False, True])
def test_web_capture_uses_output_device_native_dimensions(native, missing):
    tree = ast.parse((ROOT / "fgoWebServerNew.py").read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "screenshot")
    function.decorator_list = []
    frame = None if missing else numpy.zeros((1280, 720, 3) if native else (720, 1280, 3), dtype=numpy.uint8)
    capture = MagicMock(return_value=frame)
    fallback = MagicMock(return_value=frame)
    device = SimpleNamespace(available=True, O=SimpleNamespace(), screenshot=fallback)
    if native:
        device.O.screenshot_native = capture
    ns = {"fgoDevice": SimpleNamespace(device=device), "cv2": cv2, "base64": base64,
          "asyncio": asyncio, "HTTPException": HTTPException}
    exec(compile(ast.Module(body=[function], type_ignores=[]), "fgoWebServerNew.py", "exec"), ns)
    if missing:
        with pytest.raises(HTTPException) as error:
            asyncio.run(ns["screenshot"]())
        assert error.value.status_code == 503
    else:
        result = asyncio.run(ns["screenshot"]())
        decoded = cv2.imdecode(numpy.frombuffer(base64.b64decode(result["image"]), dtype=numpy.uint8), cv2.IMREAD_COLOR)
        assert decoded.shape == frame.shape
    (capture if native else fallback).assert_called_once_with()
    if native:
        fallback.assert_not_called()
