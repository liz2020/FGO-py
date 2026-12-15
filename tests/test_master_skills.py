"""Mystic Code recognition, conservative decisions and battle input regressions."""

import ast
import asyncio
import importlib.util
import re
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call
from typing import Callable

import cv2
import numpy
import pytest
from pydantic import BaseModel

from tests.test_formation import load_definitions


ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("fgoMasterSkill", ROOT / "FGO-py" / "fgoMasterSkill.py")
master_skills = importlib.util.module_from_spec(spec)
spec.loader.exec_module(master_skills)


def image(name):
    return cv2.imread(str(ROOT / "tests" / "fixtures" / f"{name}.jpg"))


def code(code_id):
    return next(c for c in master_skills.MASTER_CODES if c["id"] == code_id)


def test_real_royal_brand_panel_matches_all_three_icons():
    screenshot = image("master-panel")
    assert master_skills.panel_open(screenshot)
    icons = master_skills.recognize_icons(screenshot)
    assert master_skills.identify_code(icons)["id"] == 60
    assert all(master_skills.icon_score(screenshot, i, skill["icon"]) < .04
               for i, skill in enumerate(code(60)["skills"]))


@pytest.mark.parametrize("name", ["master-before", "master-description-1",
                                 "master-description-2", "master-description-3"])
def test_closed_panel_and_description_overlays_are_not_ready_skills(name):
    screenshot = image(name)
    assert not master_skills.panel_open(screenshot)
    assert master_skills.identify_code(master_skills.recognize_icons(screenshot)) is None


def test_dimmed_skill_is_not_ready():
    screenshot = image("master-panel")
    screenshot[280:347, 873:941] //= 2
    assert master_skills.icon_score(screenshot, 0, code(60)["skills"][0]["icon"]) > .04
    assert master_skills.identify_code(master_skills.recognize_icons(screenshot)) is None


def test_real_cooldown_label_does_not_hide_open_panel_or_make_skill_ready():
    screenshot = image("master-panel-cooldown")
    assert master_skills.panel_open(screenshot)
    assert master_skills.icon_score(screenshot, 0, code(60)["skills"][0]["icon"]) > .04
    assert master_skills.recognize_icons(screenshot) == (
        None, "skill_00311.png", "skill_00310.png",
    )


def test_shared_chaldea_icons_require_exact_skill_names():
    icons = tuple(s["icon"] for s in code(1)["skills"])
    assert icons == tuple(s["icon"] for s in code(110)["skills"])
    assert master_skills.identify_code(icons) is None
    assert master_skills.identify_code(icons, [s["name"] for s in code(1)["skills"]])["id"] == 1
    assert master_skills.identify_code(icons, [s["name"] for s in code(110)["skills"]])["id"] == 110
    assert master_skills.identify_code(icons, ["unknown"] * 3) is None


@pytest.mark.parametrize("np,expected", [([0, 80, 95], 2), ([0, 79, 100], None),
                                       ([0, 100, 95], 3), ([0, 0, 0], None)])
def test_charge_completes_np_instead_of_charging_lowest_gauge(np, expected):
    assert master_skills.choose_target(980008, [10000] * 3, np, [], [0] * 3, False) == expected


def test_dead_and_unknown_slots_are_not_charge_or_heal_targets():
    assert master_skills.choose_target(980008, [0, 10000, 0], [80, 40, 90], [], [0] * 3, False) is None
    assert master_skills.choose_target(980001, [0, 3000, 0], [0] * 3, [], [0] * 3, False) == 2


def test_healing_uses_existing_absolute_hp_threshold():
    assert master_skills.choose_target(980007, [8000, 6599, 9000], [0] * 3, [], [0] * 3, False) == 0
    assert master_skills.choose_target(980001, [8000, 6600, 9000], [0] * 3, [], [0] * 3, False) is None


def test_defense_requires_full_enemy_charge():
    assert master_skills.choose_target(980010, [4000, 9000, 8000], [0] * 3, [], [0] * 3, False) is None
    assert master_skills.choose_target(980010, [4000, 9000, 8000], [0] * 3, [], [0] * 3, True) == 1


def test_buffs_require_a_planned_damaging_np_of_the_correct_color():
    assert master_skills.choose_target(980016, [10000] * 3, [100] * 3, [], [0, 1, 2], False) is None
    assert master_skills.choose_target(980016, [10000] * 3, [100] * 3, [0, 2], [0, 1, 2], False) is None
    assert master_skills.choose_target(980016, [10000] * 3, [100] * 3, [1], [0, 1, 2], False) == 2
    assert master_skills.choose_target(980004, [10000] * 3, [100] * 3, [1], [0, 1, 2], False) == 0


@pytest.mark.parametrize("skill", [980006, 980075, 980102, 980009, 980011, 980012, 980017, 980018])
def test_order_change_shuffle_and_unverifiable_status_skills_are_never_cast(skill):
    assert master_skills.choose_target(skill, [100] * 3, [95] * 3, [0, 1, 2], [0, 1, 2], True) is None


def test_np_planning_retains_existing_wave_and_hp_policy():
    servants = [(1, 0, 0, 0, 0, (kind, 1)) for kind in (0, 1, 2)]
    assert master_skills.planned_hougu(servants, [True] * 3, [10000, 0, 0, 0, 0, 0], False) == ([], [], [2])
    assert master_skills.planned_hougu(servants, [True] * 3, [10000, 0, 0, 0, 0, 0], True) == ([0], [1], [2])
    assert master_skills.planned_hougu(servants, [False] * 3, [100000] * 6, True) == ([], [], [])


def test_description_requires_skill_dialog_heading_and_extracts_name_and_cooldown():
    ns = load_definitions("fgoDetect.py", {"getMasterSkillDialog"}, {"re": re})
    detector = MagicMock()
    detector.ocr.ocrArea.return_value = ["技 能 使 用"]
    detector._ocrText.return_value = "反应强化 等级4"
    detector._ocrInt.return_value = 15
    assert ns["getMasterSkillDialog"](detector) == {"name": "反应强化", "cooldown": 15}
    detector.ocr.ocrArea.return_value = ["技能目标"]
    assert ns["getMasterSkillDialog"](detector) is None


def frame():
    detector = MagicMock()
    detector.im = image("master-panel")
    detector.getMasterSkillDialog.return_value = None
    detector.isTurnBegin.return_value = True
    detector.isSkillNone.return_value = False
    detector.isSkillCastFailed.return_value = False
    detector.getSkillTargetCount.return_value = 0
    detector.getFieldServantHp.return_value = 10000
    detector.getFieldServantNp.return_value = 0
    detector.getEnemyNp.return_value = (0, 0)
    return detector


@pytest.fixture
def turn():
    source = ROOT / "FGO-py" / "fgoKernel.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Turn")
    names = {"__init__", "_waitMasterTurn", "_openMasterPanel", "_closeMasterPanel",
             "_recognizeMasterCode", "_masterNpPlan", "dispatchMasterSkills", "castMasterSkill"}
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {
        "fgoMasterSkill": master_skills, "fgoDevice": MagicMock(), "logger": MagicMock(),
        "Detect": MagicMock(return_value=frame()), "schedule": MagicMock(),
        "XDetect": SimpleNamespace(region="CN"),
    }
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(source), "exec"), ns)
    state = type("Turn", (), {"normalAttackOnly": False, **{n: ns[n] for n in names}})()
    state.servant = [(1, 0, 0, 0, 0, (0, 1))] * 3
    state.stage, state.stageTotal = 1, 1
    state.enemy = [50000, 0, 0, 0, 0, 0]
    state._masterLiving = [0, 1, 2]
    return state, ns


@pytest.mark.parametrize("enabled,normal_only", [(False, False), (True, True)])
def test_disabled_and_normal_attack_only_never_open_master_panel(turn, enabled, normal_only):
    state, ns = turn
    state.useMasterSkills, state.normalAttackOnly = enabled, normal_only
    state.dispatchMasterSkills()
    ns["Detect"].assert_not_called()
    assert not ns["fgoDevice"].device.mock_calls


def test_known_code_is_cached_once_per_battle_without_long_pressing(turn):
    state, ns = turn
    state._openMasterPanel = MagicMock(return_value=frame())
    state._closeMasterPanel = MagicMock()
    state.castMasterSkill = MagicMock()
    state.dispatchMasterSkills()
    assert state.masterCode["id"] == 60
    state.dispatchMasterSkills()
    ns["logger"].info.assert_called_once()
    ns["fgoDevice"].device.hold.assert_not_called()
    state.castMasterSkill.assert_not_called()


def test_already_open_panel_with_first_skill_cooling_is_not_toggled_closed(turn):
    state, ns = turn
    ns["Detect"].return_value.im = image("master-panel-cooldown")
    assert state._openMasterPanel() is ns["Detect"].return_value
    ns["fgoDevice"].device.perform.assert_not_called()


def test_open_and_close_panel_with_cooling_skill_follow_actual_screen_changes(turn):
    state, ns = turn
    opened, closed = frame(), frame()
    opened.im, closed.im = image("master-panel-cooldown"), image("master-before")
    game = {"open": False}

    def perform(keys, waits):
        if keys == "Q":
            game["open"] = not game["open"]

    ns["fgoDevice"].device.perform.side_effect = perform
    ns["Detect"].side_effect = lambda *args: opened if game["open"] else closed
    assert state._openMasterPanel() is opened
    state._closeMasterPanel()
    assert not game["open"]
    assert ns["fgoDevice"].device.perform.call_count == 2


def test_unknown_code_is_logged_and_not_guessed_or_retried(turn, monkeypatch):
    state, ns = turn
    monkeypatch.setattr(master_skills, "recognize_icons", lambda im: (None, None, None))
    ns["Detect"].return_value.getMasterSkillDialog.return_value = {"name": "unknown", "cooldown": 12}
    state._recognizeMasterCode(frame())
    assert state.masterCodeChecked and state.masterCode is None
    assert ns["fgoDevice"].device.hold.call_count == 3
    ns["logger"].warning.assert_called_once()
    ns["fgoDevice"].reset_mock()
    state.dispatchMasterSkills()
    assert not ns["fgoDevice"].device.mock_calls


def test_missing_description_has_bounded_reads_and_no_confirmation(turn, monkeypatch):
    state, ns = turn
    monkeypatch.setattr(master_skills, "recognize_icons", lambda im: (None, None, None))
    state._recognizeMasterCode(frame())
    assert ns["Detect"].call_count == 4
    assert state.masterCode is None
    ns["fgoDevice"].device.touch.assert_not_called()


def test_cancellation_during_recognition_is_not_swallowed(turn, monkeypatch):
    state, ns = turn
    monkeypatch.setattr(master_skills, "recognize_icons", lambda im: (None, None, None))
    ns["schedule"].checkStop.side_effect = RuntimeError("cancelled")
    with pytest.raises(RuntimeError, match="cancelled"):
        state._recognizeMasterCode(frame())
    ns["fgoDevice"].device.hold.assert_not_called()


def test_turn_wait_times_out_and_propagates_cancellation(turn):
    state, ns = turn
    ns["Detect"].return_value.isTurnBegin.return_value = False
    with pytest.raises(TimeoutError):
        state._waitMasterTurn()
    assert ns["Detect"].call_count == 40
    ns["Detect"].side_effect = RuntimeError("cancelled")
    with pytest.raises(RuntimeError, match="cancelled"):
        state._waitMasterTurn()


def prepare_cast(state, ns, living=(0, 1, 2), count=3):
    state.masterCode = code(60)
    state._masterLiving = list(living)
    ready = frame()
    cooled = frame()
    cooled.im[280:347, 873:941] //= 2
    state._openMasterPanel = MagicMock(side_effect=[ready, cooled])
    state._closeMasterPanel = MagicMock()
    state._waitMasterTurn = MagicMock()
    description, targeting = frame(), frame()
    description.getMasterSkillDialog.return_value = {"name": "反应强化", "cooldown": 15}
    targeting.getSkillTargetCount.return_value = count
    ns["Detect"].side_effect = [description, targeting]
    return description, targeting


def test_cast_confirms_expected_skill_then_selects_exact_target(turn):
    state, ns = turn
    prepare_cast(state, ns)
    assert state.castMasterSkill(0, 2)
    ns["fgoDevice"].device.touch.assert_called_once_with((850, 425))
    assert ns["fgoDevice"].device.perform.call_args_list == [call("W", (400,)), call("3", (700,))]


def test_two_servants_with_first_slot_empty_map_targets_by_living_slots(turn):
    state, ns = turn
    prepare_cast(state, ns, living=(1, 2), count=2)
    assert state.castMasterSkill(0, 2)
    ns["fgoDevice"].device.perform.assert_called_with("2", (700,))


def test_wrong_confirmation_name_is_cancelled_without_casting(turn):
    state, ns = turn
    description, _ = prepare_cast(state, ns)
    description.getMasterSkillDialog.return_value["name"] = "Order Change"
    with pytest.raises(RuntimeError, match="does not match"):
        state.castMasterSkill(0, 1)
    ns["fgoDevice"].device.touch.assert_not_called()
    state._closeMasterPanel.assert_called_once()


def test_unexpected_target_count_never_selects_a_servant(turn):
    state, ns = turn
    prepare_cast(state, ns, count=2)
    with pytest.raises(RuntimeError, match="target layout"):
        state.castMasterSkill(0, 1)
    ns["fgoDevice"].device.perform.assert_called_once_with("W", (400,))


def test_cooldown_is_verified_from_screen_instead_of_assuming_fifteen_turns(turn):
    state, ns = turn
    prepare_cast(state, ns)
    state._openMasterPanel.side_effect = [frame(), frame()]
    with pytest.raises(RuntimeError, match="did not enter cooldown"):
        state.castMasterSkill(0, 1)
    assert state.countDown[1] == [0, 0, 0]


def test_mid_battle_cooling_skill_is_not_cast_even_when_policy_would_use_it(turn):
    state, ns = turn
    state.masterCodeChecked, state.masterCode = True, code(1)
    panel = frame()
    for slot, skill in enumerate(code(1)["skills"]):
        panel.im[281:344, 875+88*slot:938+88*slot] = master_skills.template(skill["icon"])[0]
    assert master_skills.icon_score(panel.im, 0, code(1)["skills"][0]["icon"]) < .04
    panel.im[280:347, 873:941] //= 2
    state._openMasterPanel = MagicMock(return_value=panel)
    state._closeMasterPanel = MagicMock()
    state.castMasterSkill = MagicMock()
    ns["Detect"].return_value.getFieldServantHp.return_value = 1000
    state.dispatchMasterSkills()
    assert all(c.args[0] != 0 for c in state.castMasterSkill.call_args_list)


def test_np_buff_uses_actual_card_screen_plan_and_returns_without_selecting_cards(turn):
    state, ns = turn
    cards, command = frame(), frame()
    cards.isTurnBegin.return_value = False
    cards.isHouguReady.return_value = [False, True, False]
    ns["Detect"].return_value = cards
    state._waitMasterTurn = MagicMock(return_value=command)
    assert state._masterNpPlan() == [1]
    ns["fgoDevice"].device.perform.assert_called_once_with(" ", (900,))
    ns["fgoDevice"].device.touch.assert_called_once_with((1200, 684), 500)


def test_np_planning_waits_for_real_transition_after_bottom_right_back_tap(turn):
    state, ns = turn
    game = {"cards": False}
    cards, command = frame(), frame()
    cards.im = image("master-command-cards")
    command.im = image("master-before")
    methods = load_definitions("fgoDetect.py", {"_crop", "_loc", "_compare", "isTurnBegin"}, {"cv2": cv2})
    attack = cv2.imread(str(ROOT / "FGO-py" / "fgoImage" / "attack.png"), cv2.IMREAD_UNCHANGED)
    screen_cls = type("Screen", (), {**methods, "tmpl": SimpleNamespace(ATTACK=(attack[:, :, :3], attack[:, :, 3]))})
    card_screen, command_screen = screen_cls(), screen_cls()
    card_screen.im, command_screen.im = cards.im, command.im
    cards.isTurnBegin.side_effect = card_screen.isTurnBegin
    command.isTurnBegin.side_effect = command_screen.isTurnBegin
    cards.isHouguReady.return_value = [False, True, False]

    def perform(keys, waits):
        if keys == " ":
            game["cards"] = True

    def touch(pos, wait=0):
        if game["cards"] and 1140 <= pos[0] <= 1258 and 663 <= pos[1] <= 707:
            game["cards"] = False

    ns["fgoDevice"].device.perform.side_effect = perform
    ns["fgoDevice"].device.touch.side_effect = touch
    ns["Detect"].side_effect = lambda *args: cards if game["cards"] else command
    assert state._masterNpPlan() == [1]
    assert not game["cards"]
    assert ns["Detect"].call_count == 3


@pytest.mark.parametrize("mode", ["no_body", "default_body", "disabled", "enabled"])
def test_standalone_api_passes_master_skill_option_to_worker(mode):
    source = ROOT / "FGO-py" / "fgoWebServerNew.py"
    nodes = [n for n in ast.parse(source.read_text(encoding="utf-8")).body
             if isinstance(n, (ast.ClassDef, ast.AsyncFunctionDef))
             and n.name in {"AutoBattleRequest", "auto_battle"}]
    for node in nodes:
        node.decorator_list = []
    ns = {
        "BaseModel": BaseModel, "task_queue": MagicMock(), "_loop": None,
        "is_auto_battle_active": MagicMock(return_value=False),
        "run_auto_battle": MagicMock(return_value=True),
    }
    ns["task_queue"].is_busy.return_value = False
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec"), ns)
    req = None if mode == "no_body" else (
        ns["AutoBattleRequest"]() if mode == "default_body"
        else ns["AutoBattleRequest"](use_master_skills=mode == "enabled")
    )
    assert asyncio.run(ns["auto_battle"](req)) == {"ok": True}
    assert ns["run_auto_battle"].call_args.kwargs["use_master_skills"] is (mode != "disabled")


@pytest.mark.parametrize("enabled", [None, False])
def test_standalone_thread_preserves_setting_and_resets_schedule(enabled):
    ns = load_definitions("fgoTaskQueue.py", {"run_auto_battle"}, {
        "Callable": Callable, "_auto_battle_active": False, "_auto_battle_lock": threading.Lock(),
        "threading": SimpleNamespace(Thread=lambda target, **kw: SimpleNamespace(start=target)),
        "task_queue": MagicMock(), "schedule": MagicMock(), "logger": MagicMock(),
        "_run_auto_battle_sync": MagicMock(), "ScriptStop": type("ScriptStop", (Exception,), {}),
    })
    ns["task_queue"].is_busy.return_value = False
    kwargs = {} if enabled is None else {"use_master_skills": enabled}
    assert ns["run_auto_battle"](MagicMock(), **kwargs)
    ns["schedule"].reset.assert_called_once()
    assert ns["_run_auto_battle_sync"].call_args.kwargs["use_master_skills"] is (enabled is None)
    assert ns["_auto_battle_active"] is False
