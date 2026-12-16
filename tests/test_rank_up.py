"""Rank-up quest detection, navigation and reuse of the automatic battle runner."""

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call

import pytest
from fastapi import HTTPException

from tests.test_interlude import (
    detector, entry, feed_navigation, inject_fixture, navigation, ocr, screen, worker,
)


ROOT = Path(__file__).parent.parent


def test_real_rank_up_rows_exclude_locked_and_partial_entries(detector):
    inject_fixture(detector, "rank-up-list")
    entries = detector.getRankUpEntries()
    assert [row["name"] for row in entries] == ["强化关卡阿斯克勒底俄斯", "强化关卡喀耳刻"]
    assert [row["target"] for row in entries] == [(950, 169), (950, 357)]
    assert all(not row["stage"] for row in entries)
    assert detector.getInterludeEntries() == []


def test_real_locked_rank_up_rows_are_not_selectable(detector):
    assert inject_fixture(detector, "rank-up-locked").getRankUpEntries() == []


def test_interludes_are_not_rank_up_rows(detector):
    assert inject_fixture(detector, "interlude-list").getRankUpEntries() == []


@pytest.mark.parametrize("name,at_bottom", [("rank-up-list-bar", False), ("rank-up-locked-bar", True)])
def test_real_rank_up_scrollbars_only_finish_at_bottom(detector, name, at_bottom):
    inject_fixture(detector, name, (1239, 0, 1277, 720))
    assert detector.isInterludeListEnd() is at_bottom


def test_real_rank_up_heading_is_not_an_interlude_heading(detector):
    inject_fixture(detector, "rank-up-header", (960, 0, 1280, 85))
    assert detector.isRankUpList()
    assert not detector.isInterludeList()


def test_real_gate_entrance_targets_rank_up_not_advanced_quests(detector):
    inject_fixture(detector, "rank-up-gate", (650, 95, 1210, 590))
    x, y = detector.locateRankUpEntrance()
    assert 900 < x < 1110 and 200 < y < 285
    assert detector.locateInterludeEntrance() is None


def test_rank_up_navigation_uses_its_own_list_and_reuses_support_entry(navigation):
    chosen = {**entry(), "name": "强化关卡喀耳刻"}
    gate = screen(locateRankUpEntrance=(1000, 240))
    listing = screen(isRankUpList=True, isQuestListBegin=True, getRankUpEntries=[chosen])
    feed_navigation(navigation, [gate, listing, screen(isChooseFriend=True)])
    assert navigation["findNextRankUpQuest"]() == {"ready": True, "entry": chosen}
    assert navigation["fgoDevice"].device.touch.call_args_list == [
        call((1000, 240), 1200), call(chosen["target"], 1200),
    ]
    listing.getInterludeEntries.assert_not_called()
    listing.locateInterludeReturn.assert_not_called()


def test_rank_up_list_is_rewound_before_reporting_exhaustion(navigation):
    bottom = screen(isRankUpList=True, isInterludeListEnd=True)
    top = screen(isRankUpList=True, isQuestListBegin=True, isInterludeListEnd=True)
    feed_navigation(navigation, [bottom, top])
    assert navigation["findNextRankUpQuest"]() == {"ready": False, "entry": None}
    navigation["fgoDevice"].device.swipe.assert_called_once_with((1000, 180), (1000, 560))
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_rank_up_scan_waits_for_bottom_before_finishing(navigation):
    top = screen(isRankUpList=True, isQuestListBegin=True)
    bottom = screen(isRankUpList=True, isInterludeListEnd=True)
    feed_navigation(navigation, [top, bottom])
    assert not navigation["findNextRankUpQuest"]()["ready"]
    navigation["fgoDevice"].device.swipe.assert_called_once_with((1000, 560), (1000, 180))


def test_rank_up_stalled_selection_is_bounded(navigation):
    listing = screen(isRankUpList=True, isMainInterface=True,
                     isQuestListBegin=True, getRankUpEntries=[entry()])
    feed_navigation(navigation, [listing])
    with pytest.raises(TimeoutError, match="Rank-up did not open after 3 attempts"):
        navigation["findNextRankUpQuest"]()
    assert navigation["fgoDevice"].device.touch.call_count == 3


def test_rank_up_ap_shortage_never_consumes_resources(navigation):
    feed_navigation(navigation, [screen(isApEmpty=True)])
    with pytest.raises(RuntimeError, match="Rank-up task stopped: not enough AP"):
        navigation["findNextRankUpQuest"]()
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_rank_up_navigation_honors_cancel_before_reading_screen(navigation):
    navigation["schedule"].checkStop.side_effect = RuntimeError("cancelled")
    with pytest.raises(RuntimeError, match="cancelled"):
        navigation["findNextRankUpQuest"]()
    navigation["Detect"].assert_not_called()


def test_rank_up_navigation_unknown_screen_times_out_without_tapping(navigation):
    feed_navigation(navigation, [screen()])
    with pytest.raises(TimeoutError, match="Rank-up navigation"):
        navigation["findNextRankUpQuest"](timeout_s=1)
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_rank_up_worker_reuses_battle_options_until_exhausted(worker):
    worker["fgoKernel"].findNextRankUpQuest.side_effect = [
        {"ready": True, "entry": entry(progress="0")},
        {"ready": True, "entry": entry(progress="8")},
        {"ready": False, "entry": None},
    ]
    result = worker["_execute"](None, SimpleNamespace(type="auto_rank_up", params={
        "support_name": "player", "use_master_skills": False,
    }))
    assert result == {"segments": 2, "exhausted": True}
    assert worker["_run_auto_battle_sync"].call_count == 2
    worker["_run_auto_battle_sync"].assert_called_with(
        auto_select_support=True, skip_story=True, timeout_s=180,
        idle_action_delay_s=.5, support_name="player", strict=True, use_master_skills=False,
    )
    worker["fgoKernel"].findNextInterlude.assert_not_called()
    worker["_report_progress"].assert_called_with(2, 2, "done", "All available rank-up quests complete")


def test_rank_up_worker_does_not_repeat_a_stalled_quest_forever(worker):
    worker["fgoKernel"].findNextRankUpQuest.return_value = {"ready": True, "entry": entry()}
    with pytest.raises(RuntimeError, match="Rank-up made no visible progress"):
        worker["_execute"](None, SimpleNamespace(type="auto_rank_up", params={}))
    assert worker["_run_auto_battle_sync"].call_count == 3


@pytest.mark.parametrize("loop", [False, True])
def test_queue_api_accepts_rank_up_as_standalone_or_loop_child(loop):
    source = ROOT / "FGO-py" / "fgoWebServerNew.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id in {"VALID_TASK_TYPES", "VALID_CHILD_TYPES"}
                for t in node.targets)
        or isinstance(node, ast.AsyncFunctionDef) and node.name == "add_task"
    ]
    for node in nodes:
        if isinstance(node, ast.AsyncFunctionDef):
            node.decorator_list = []
    task_type = MagicMock()
    task_type.return_value.id = "task-id"
    namespace = {
        "AddTaskRequest": SimpleNamespace, "Task": task_type, "HTTPException": HTTPException,
        "task_queue": MagicMock(), "ws_manager": MagicMock(),
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), namespace)
    request = SimpleNamespace(
        type="loop" if loop else "auto_rank_up", params={},
        children=[{"type": "auto_rank_up", "params": {"use_master_skills": True}}] if loop else [],
    )
    result = asyncio.run(namespace["add_task"](request))
    assert result["id"] == "task-id"
    assert task_type.call_args_list[0].kwargs["type"] == "auto_rank_up"
    namespace["task_queue"].add.assert_called_once()
