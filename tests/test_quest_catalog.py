"""Free-quest catalog and navigation regressions without loading devices or OCR."""

import ast
import logging
import os
import re
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import cv2
import numpy
import pytest


ROOT = Path(__file__).parent.parent / "FGO-py"


@pytest.fixture(scope="module")
def map_not_found_error():
    tree = ast.parse((ROOT / "fgoDetect.py").read_text(encoding="utf-8"))
    error = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MapNotFoundError")
    namespace = {}
    exec(compile(ast.Module(body=[error], type_ignores=[]), "fgoDetect.py", "exec"), namespace)
    return namespace["MapNotFoundError"]


@pytest.fixture(scope="module")
def quest_tuples():
    tree = ast.parse((ROOT / "fgoMetadata.py").read_text(encoding="utf-8"))
    selected = [
        node for node in tree.body
        if (isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id in {"missionQuest", "quest"}
                    for t in node.targets))
        or (isinstance(node, ast.AugAssign)
            and isinstance(node.target, ast.Name) and node.target.id == "quest")
    ]
    namespace = {}
    exec(compile(ast.Module(body=selected, type_ignores=[]), "fgoMetadata.py", "exec"),
         namespace)
    return namespace["quest"]


@pytest.fixture
def catalog(monkeypatch, quest_tuples):
    monkeypatch.setitem(sys.modules, "fgoMetadata", SimpleNamespace(quest=quest_tuples))
    monkeypatch.setitem(sys.modules, "fgoLogging", SimpleNamespace(getLogger=logging.getLogger))
    return runpy.run_path(str(ROOT / "fgoQuestCatalog.py"))["build_catalog"]


@pytest.fixture
def ordeal_metadata(monkeypatch):
    tree = ast.parse((ROOT / "fgoMetadata.py").read_text(encoding="utf-8"))
    selected = [
        node for node in tree.body
        if (isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id in {"ordealMapNodes", "mapLandmarkImg"}
                    for t in node.targets))
        or (isinstance(node, ast.FunctionDef) and node.name == "_readMapLandmark")
    ]
    namespace = {"cv2": cv2, "numpy": numpy, "os": os}
    monkeypatch.chdir(ROOT)
    exec(compile(ast.Module(body=selected, type_ignores=[]), "fgoMetadata.py", "exec"),
         namespace)
    return namespace


@pytest.fixture
def navigation(ordeal_metadata, map_not_found_error):
    tree = ast.parse((ROOT / "fgoReishift.py").read_text(encoding="utf-8"))
    namespace = {
        "cv2": cv2, "numpy": numpy, "getLogger": logging.getLogger,
        "fgoDevice": SimpleNamespace(device=Mock()),
        "schedule": SimpleNamespace(sleep=Mock(), checkStop=Mock()),
        "Detect": Mock(),
        "XDetect": SimpleNamespace(region="CN"),
        "_parse_i18n": Mock(return_value={"5-4-0-0": "大法庭 / 惩戒邪恶之辈"}),
        "ordealMapNodes": ordeal_metadata["ordealMapNodes"],
        "MapNotFoundError": map_not_found_error,
    }
    selected = [node for node in tree.body
                if not isinstance(node, (ast.Import, ast.ImportFrom))]
    exec(compile(ast.Module(body=selected, type_ignores=[]), "fgoReishift.py", "exec"),
         namespace)
    return namespace


@pytest.fixture
def detector(ordeal_metadata, map_not_found_error):
    tree = ast.parse((ROOT / "fgoDetect.py").read_text(encoding="utf-8"))
    base = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "XDetectBase")
    names = {"_crop", "_loc", "findMapCamera", "isOrdealEarth"}
    selected = [n for n in base.body if isinstance(n, ast.FunctionDef) and n.name in names]
    namespace = {
        "cv2": cv2, "numpy": numpy,
        "ordealMapNodes": ordeal_metadata["ordealMapNodes"],
        "mapLandmarkImg": ordeal_metadata["mapLandmarkImg"],
        "MapNotFoundError": map_not_found_error,
        "re": re, "OCR": SimpleNamespace(EN=SimpleNamespace(ocrText=Mock(return_value=""))),
        "mapImg": {(5, c): cv2.imread(str(ROOT / "fgoImage" / "map" / "atlas" / f"5-{c}.png"))
                   for c in (2, 3, 4)},
    }
    exec(compile(ast.Module(body=selected, type_ignores=[]), "fgoDetect.py", "exec"),
         namespace)
    return type("Detector", (), {name: namespace[name] for name in names})()


@pytest.fixture
def selection(monkeypatch, catalog):
    parse_i18n = runpy.run_path(str(ROOT / "fgoQuestCatalog.py"))["_parse_i18n"]
    monkeypatch.setitem(sys.modules, "fgoQuestCatalog", SimpleNamespace(_parse_i18n=parse_i18n))
    tree = ast.parse((ROOT / "fgoKernel.py").read_text(encoding="utf-8"))
    helper = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_selectQuest")
    namespace = {
        "fgoDevice": SimpleNamespace(device=Mock()), "Detect": Mock(),
        "XDetect": SimpleNamespace(region="CN"),
        "ScriptStop": RuntimeError, "logger": logging.getLogger("selection"),
    }
    exec(compile(ast.Module(body=[helper], type_ignores=[]), "fgoKernel.py", "exec"), namespace)
    return namespace


@pytest.mark.parametrize("language", ["zh", "ja"])
def test_all_three_chapters_have_complete_named_free_quests(catalog, navigation, language):
    part = next(p for p in catalog(language)["parts"] if p["id"] == "5")
    chapters = {c["id"]: c for c in part["chapters"]}
    for chapter, count in ((2, 12), (3, 15), (4, 13)):
        entries = chapters[f"5-{chapter}"]["quests"]
        assert len(entries) == count
        assert len({e["id"] for e in entries}) == count
        assert len({e["name"] for e in entries}) == count
        for entry in entries:
            assert len(entry["tuple"]) == 4
            assert not entry["name"].startswith("Quest ")
            node = navigation["place"][tuple(entry["tuple"][:3])]
            assert isinstance(node, navigation["Map"])
            assert numpy.isfinite(node.coord).all()


def test_multi_quest_school_and_shinjuku_keep_distinct_subquest_indices(quest_tuples, catalog):
    school = [q for q in quest_tuples if q[:3] == (5, 2, 2)]
    shinjuku = [q for q in quest_tuples if q[:3] == (5, 2, 5)]
    assert [q[-1] for q in school] == [0, 1, 2, 3]
    assert [q[-1] for q in shinjuku] == [0, 1]
    chapter = next(c for p in catalog()["parts"] for c in p["chapters"] if c["id"] == "5-2")
    names = [e["name"] for e in chapter["quests"] if e["tuple"][:3] == [5, 2, 2]]
    assert names == [
        "学校 / 宁静的放学后", "学校 / 调查七大不可思议",
        "学校 / 突然叫出", "学校 / 留校特训",
    ]


@pytest.mark.parametrize("quest", [(5, 2, 2, 3), (5, 3, 14, 0), (5, 4, 12, 0)])
def test_new_chapter_route_starts_at_terminal_banner_not_world_group(navigation, quest):
    visits = []
    navigation["place"] = {quest[:i]: lambda key=quest[:i]: visits.append(key)
                           for i in range(1, 4)}
    navigation["reishift"](quest)
    assert visits == [quest[:2], quest[:3]]


def test_existing_paper_moon_navigation_is_preserved(navigation):
    quest = (5, 1, 0, 0)
    visits = []
    navigation["place"] = {quest[:i]: lambda key=quest[:i]: visits.append(key)
                           for i in range(1, 4)}
    navigation["reishift"](quest)
    assert visits == [(5,), (5, 1), (5, 1, 0)]


def test_chapter_scrolls_then_clicks_matching_banner_again_on_world(navigation):
    locations = iter([None, None, (730, 200), (730, 160), None])
    earth = iter([False, True, False])
    frames = iter([numpy.zeros((10, 10, 3), numpy.uint8), numpy.full((10, 10, 3), 10, numpy.uint8)])
    detect = SimpleNamespace(
        isMainInterface=lambda: True, isQuestListBegin=lambda: True,
        isOrdealEarth=lambda: next(earth),
        findChapter=lambda name: next(locations),
        _crop=lambda rect: next(frames),
    )
    navigation["Detect"].return_value = detect
    navigation["OrdealChapter"]((5, 2))()
    device = navigation["fgoDevice"].device
    assert device.swipe.call_count == 2
    assert [call.args for call in device.touch.call_args_list] == [
        ((730, 200),), ((730, 160),),
    ]


def test_new_chapter_search_reverses_when_the_top_of_the_list_is_reached(navigation):
    locations = iter([None, None, None, (730, 200), (730, 160), None])
    earth = iter([False, True, False])
    navigation["Detect"].return_value = SimpleNamespace(
        isMainInterface=lambda: True,
        isOrdealEarth=lambda: next(earth),
        findChapter=lambda name: next(locations),
        _crop=lambda rect: numpy.zeros((10, 10, 3), numpy.uint8),
    )
    navigation["OrdealChapter"]((5, 2))()
    assert [call.args[:2] for call in navigation["fgoDevice"].device.swipe.call_args_list] == [
        ((1000, 200), (1000, 600)), ((1000, 600), (1000, 200)),
    ]


def test_missing_world_banner_fails_without_blind_second_tap(navigation):
    locations = iter([(730, 200), None])
    earth = iter([False] + [True] * 20)
    navigation["Detect"].return_value = SimpleNamespace(
        isMainInterface=lambda: True, isQuestListBegin=lambda: True,
        isOrdealEarth=lambda: next(earth),
        findChapter=lambda name: next(locations, None),
    )
    with pytest.raises(RuntimeError, match="not found on white Earth"):
        navigation["OrdealChapter"]((5, 2))()
    navigation["fgoDevice"].device.touch.assert_called_once_with((730, 200))


def test_chapter_waits_for_slow_earth_and_map_transitions(navigation):
    locations = iter([(730, 200), (730, 160), None])
    earth = iter([False, False, False, True, True, False])
    navigation["Detect"].return_value = SimpleNamespace(
        isMainInterface=lambda: True, isOrdealEarth=lambda: next(earth),
        findChapter=lambda name: next(locations),
    )
    navigation["OrdealChapter"]((5, 2))()
    assert navigation["fgoDevice"].device.touch.call_args_list == [
        call((730, 200)), call((730, 160)),
    ]
    navigation["fgoDevice"].device.swipe.assert_not_called()


def test_chapter_can_resume_on_earth_without_repeating_terminal_click(navigation):
    locations = iter([(730, 160), None])
    earth = iter([True, True, False])
    navigation["Detect"].return_value = SimpleNamespace(
        isMainInterface=lambda: True, isOrdealEarth=lambda: next(earth),
        findChapter=lambda name: next(locations),
    )
    navigation["OrdealChapter"]((5, 2))()
    navigation["fgoDevice"].device.touch.assert_called_once_with((730, 160))


@pytest.mark.parametrize("earth,locations,expected", [
    (
        [False] + [False] * 4 + [True, False],
        [(730, 200), (735, 205), (730, 160), None],
        [call((730, 200)), call((735, 205)), call((730, 160))],
    ),
    (
        [False, True] + [True] * 4 + [False],
        [(730, 200), (730, 160), (735, 165), None],
        [call((730, 200)), call((730, 160)), call((735, 165))],
    ),
])
def test_chapter_retries_not_yet_clickable_banner_on_its_source_page(
    navigation, earth, locations, expected,
):
    earth_states = iter(earth)
    positions = iter(locations)
    frames = []

    def detect(delay):
        frames.append(delay)
        return SimpleNamespace(
            isMainInterface=lambda: True,
            isOrdealEarth=lambda: next(earth_states),
            findChapter=lambda name: next(positions),
        )

    navigation["Detect"].side_effect = detect
    navigation["OrdealChapter"]((5, 2))()
    assert navigation["fgoDevice"].device.touch.call_args_list == expected
    assert frames.count(.5) == 6
    navigation["fgoDevice"].device.swipe.assert_not_called()


def test_chapter_stops_after_bounded_retries_of_unresponsive_terminal(navigation):
    navigation["Detect"].return_value = SimpleNamespace(
        isMainInterface=lambda: True,
        isOrdealEarth=lambda: False,
        findChapter=lambda name: (730, 200),
    )
    with pytest.raises(RuntimeError, match="not found on white Earth"):
        navigation["OrdealChapter"]((5, 2))()
    assert navigation["fgoDevice"].device.touch.call_args_list == [call((730, 200))] * 5
    navigation["fgoDevice"].device.swipe.assert_not_called()


def test_chapter_stops_when_second_click_does_not_open_map(navigation):
    locations = iter([(730, 200), (730, 160)])
    earth = iter([False] + [True] * 21)
    navigation["Detect"].return_value = SimpleNamespace(
        isMainInterface=lambda: True, isOrdealEarth=lambda: next(earth),
        findChapter=lambda name: next(locations, (730, 160)),
    )
    with pytest.raises(RuntimeError, match="map did not open"):
        navigation["OrdealChapter"]((5, 2))()
    assert navigation["fgoDevice"].device.touch.call_count == 6
    navigation["fgoDevice"].device.swipe.assert_not_called()


@pytest.mark.parametrize("title,expected", [
    ("-Ordeal Call", True), ("Ordeal Call II", False), ("交换道具", False),
])
def test_earth_title_is_distinct_from_chapter_and_terminal_titles(detector, title, expected):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    namespace = detector.isOrdealEarth.__func__.__globals__
    namespace["OCR"].EN.ocrText.return_value = title
    assert detector.isOrdealEarth() is expected


def test_white_earth_is_rejected_before_map_matching(detector):
    namespace = detector.findMapCamera.__func__.__globals__
    namespace["OCR"].EN.ocrText.return_value = "Ordeal Call"
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    with pytest.raises(RuntimeError, match="still on white Earth"):
        detector.findMapCamera((5, 2))


def test_live_map_crop_localizes_school_and_market_at_clickable_positions(detector, navigation):
    crop = cv2.imread(str(Path(__file__).parent / "fixtures" / "ordeal-ii-map.png"))
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    detector.im[200:520, 200:1080] = crop
    camera = detector.findMapCamera((5, 2))
    assert numpy.linalg.norm(camera - (910, 827)) < 6
    market = (640, 360) + navigation["place"][(5, 2, 0)].coord - camera
    school = (640, 360) + navigation["place"][(5, 2, 2)].coord - camera
    assert 550 < market[0] < 630 and 375 < market[1] < 440
    assert 780 < school[0] < 850 and 445 < school[1] < 510


@pytest.mark.parametrize("chapter", [2, 3, 4])
def test_unrecognized_new_map_fails_before_navigating(detector, chapter):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    with pytest.raises(RuntimeError, match="Cannot locate chapter"):
        detector.findMapCamera((5, chapter))


@pytest.mark.parametrize("chapter, filename, expected", [
    (3, "ordeal-iii-map.png", (1282.5, 2122)),
    (3, "ordeal-iii-marked-map.png", (1282.5, 2122)),
    (4, "ordeal-iv-lower-map.png", (1295.75, 3324.5)),
    (4, "ordeal-iv-mid-map.png", (1284.75, 2355.25)),
    (4, "ordeal-iv-horizontal-map.png", (1240.5, 3830)),
    (4, "ordeal-iv-city-marked-map.png", (1478.75, 2416.25)),
])
def test_live_scenery_overlays_use_unique_landmarks(detector, chapter, filename, expected):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    crop = cv2.imread(str(Path(__file__).parent / "fixtures" / filename))
    detector.im[100:100 + crop.shape[0], 200:1080] = crop
    camera = detector.findMapCamera((5, chapter))
    assert numpy.linalg.norm(camera - expected) < 4


def test_court_landmarks_override_plausible_but_displaced_background(detector, navigation):
    detector.im = cv2.imread(str(Path(__file__).parent / "fixtures" / "ordeal-iv-court-map.png"))
    camera = detector.findMapCamera((5, 4))
    assert numpy.linalg.norm(camera - (1277, 813.75)) < 4
    target = (640, 360) + navigation["place"][(5, 4, 0)].coord - camera
    assert 625 < target[0] < 660 and 345 < target[1] < 380


def test_hidden_overlays_recover_real_blue_marker_failure(detector):
    fixtures = Path(__file__).parent / "fixtures"
    detector.im = cv2.imread(str(fixtures / "ordeal-iv-overlay-visible.png"))
    with pytest.raises(RuntimeError, match="Cannot locate chapter"):
        detector.findMapCamera((5, 4))
    detector.im = cv2.imread(str(fixtures / "ordeal-iv-overlay-hidden.png"))
    assert numpy.linalg.norm(detector.findMapCamera((5, 4)) - (1195, 2635)) < 4


def test_map_retry_restores_display_before_returning_camera(navigation, map_not_found_error):
    camera = numpy.asarray((1195, 2635))
    navigation["Detect"].return_value.findMapCamera.side_effect = [
        map_not_found_error("blue marker"), camera,
    ]
    node = navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))
    actions = Mock()
    actions.attach_mock(navigation["Detect"], "detect")
    actions.attach_mock(navigation["fgoDevice"].device.press, "press")
    assert numpy.array_equal(node._camera(), camera)
    assert actions.mock_calls[:7] == [
        call.detect(1), call.detect().findMapCamera((5, 4)),
        call.press("\xBF"),
        call.detect(1), call.detect().findMapCamera((5, 4)),
        call.press("\xBF"),
        call.press("\xBF"),
    ]
    assert navigation["Detect"].return_value.isMapQuestLabelVisible.call_count == 2
    navigation["fgoDevice"].device.swipe.assert_not_called()
    navigation["fgoDevice"].device.touch.assert_not_called()


@pytest.mark.parametrize("error", [RuntimeError("wrong map"), KeyboardInterrupt()])
def test_hidden_camera_error_restores_display_without_tapping(navigation, map_not_found_error, error):
    navigation["Detect"].return_value.findMapCamera.side_effect = [
        map_not_found_error("blue marker"), error,
    ]
    node = navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))
    with pytest.raises(type(error)):
        node._camera()
    assert navigation["fgoDevice"].device.press.call_args_list == [call("\xBF")] * 3
    navigation["fgoDevice"].device.swipe.assert_not_called()
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_restored_menu_without_quest_labels_does_not_allow_node_click(navigation, map_not_found_error):
    detect = navigation["Detect"].return_value
    detect.isMainInterface.return_value = True
    detect.findMapCamera.side_effect = [
        map_not_found_error("blue marker"), numpy.asarray((1195, 2635)),
    ]
    detect.isMapQuestLabelVisible.side_effect = [False, False, True, False, True, True]
    detect.isQuestFreeContains.return_value = True
    node = navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))
    actions = Mock()
    actions.attach_mock(detect.isMapQuestLabelVisible, "labels")
    actions.attach_mock(navigation["fgoDevice"].device.touch, "touch")
    node()
    assert [action[0] for action in actions.mock_calls] == ["labels"] * 6 + ["touch"]
    detect.isMapQuestLabelVisible.assert_called_with({"大法庭"})


def test_three_display_modes_restore_normal_before_selecting_quest(navigation, map_not_found_error):
    detect = navigation["Detect"].return_value
    mode = [0]
    device = navigation["fgoDevice"].device
    events = []

    def toggle(key):
        assert key == "\xBF"
        mode[0] = (mode[0] + 1) % 3
        events.append(("mode", mode[0]))

    def camera(chapter):
        if mode[0] == 0:
            raise map_not_found_error("blue marker")
        assert mode[0] == 1
        return numpy.asarray((1195, 2635))

    def select(pos):
        assert mode[0] == 0
        events.append(("select",))

    device.press.side_effect = toggle
    device.touch.side_effect = select
    navigation["schedule"].sleep.side_effect = lambda delay: events.append(("wait", delay))
    detect.isMainInterface.side_effect = lambda: mode[0] == 0
    detect.isMapQuestLabelVisible.side_effect = lambda names: mode[0] == 0
    detect.findMapCamera.side_effect = camera
    detect.isQuestFreeContains.return_value = True
    navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))()
    assert events == [
        ("wait", 1), ("mode", 1), ("mode", 2), ("wait", .8),
        ("mode", 0), ("wait", .8), ("select",),
    ]
    assert detect.isMapQuestLabelVisible.call_count == 2
    device.perform.assert_not_called()


def test_missing_restored_labels_times_out_without_tap_or_drag(navigation, map_not_found_error):
    detect = navigation["Detect"].return_value
    detect.isMainInterface.return_value = True
    detect.isMapQuestLabelVisible.return_value = False
    detect.findMapCamera.side_effect = [
        map_not_found_error("blue marker"), numpy.asarray((1195, 2635)),
    ]
    node = navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))
    with pytest.raises(TimeoutError, match="Quest labels did not reappear"):
        node()
    assert detect.isMapQuestLabelVisible.call_count == 20
    navigation["fgoDevice"].device.touch.assert_not_called()
    navigation["fgoDevice"].device.swipe.assert_not_called()


def test_map_display_wait_obeys_cancellation(navigation):
    navigation["schedule"].checkStop.side_effect = RuntimeError("cancelled")
    node = navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))
    with pytest.raises(RuntimeError, match="cancelled"):
        node._waitDisplay()
    navigation["Detect"].assert_not_called()
    navigation["fgoDevice"].device.touch.assert_not_called()


@pytest.mark.parametrize("color", [(0, 0, 0), (255, 170, 80), (255, 255, 255)])
def test_city_landmark_ignores_animated_blue_column(detector, color):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    crop = cv2.imread(str(Path(__file__).parent / "fixtures" / "ordeal-iv-city-marked-map.png"))
    detector.im[100:600, 200:1080] = crop
    namespace = detector.findMapCamera.__func__.__globals__
    landmark = namespace["mapLandmarkImg"][(5, 4, 5, 1)]
    score, _, pos, _ = detector._loc(landmark, (200, 100, 1080, 600))
    assert score < .22
    x, y = numpy.asarray(pos) + (200, 100)
    detector.im[y:y + 160, x + 65:x + 95] = color
    changed_score, _, changed_pos, _ = detector._loc(landmark, (200, 100, 1080, 600))
    assert changed_pos == pos
    assert abs(changed_score - score) < 1e-5
    assert numpy.linalg.norm(detector.findMapCamera((5, 4)) - (1478.75, 2416.25)) < 4


@pytest.mark.parametrize("chapter,filename,expected", [
    (3, "ordeal-iii-marked-map.png", (1282.5, 2122)),
    (4, "ordeal-iv-horizontal-map.png", (1240.5, 3830)),
])
@pytest.mark.parametrize("counter", [2, 4, None])
def test_landmark_match_ignores_changed_or_removed_progress_badge(detector, chapter, filename, expected, counter):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    crop = cv2.imread(str(Path(__file__).parent / "fixtures" / filename))
    detector.im[100:100 + crop.shape[0], 200:1080] = crop
    namespace = detector.findMapCamera.__func__.__globals__
    image = namespace["mapLandmarkImg"][(5, chapter, 11, 1)]
    before, _, pos, _ = detector._loc(image, (200, 100, 1080, 600))
    x, y = pos[0] + 200, pos[1] + 100
    native = namespace["mapLandmarkImg"][(5, chapter, 11)][0]
    detector.im[y + 20:y + 110, x + 95:x + 160] = native[20:110, 95:160]
    if counter is not None:
        cv2.circle(detector.im, (x + 126, y + 60), 22, (255, 255, 255), -1)
        cv2.circle(detector.im, (x + 126, y + 60), 20, (20, 80, 190), -1)
        cv2.putText(detector.im, str(counter), (x + 118, y + 68), cv2.FONT_HERSHEY_SIMPLEX,
                    .65, (255, 255, 255), 2)
    after, _, new_pos, _ = detector._loc(image, (200, 100, 1080, 600))
    assert new_pos == pos
    assert abs(after - before) < 1e-5
    assert numpy.linalg.norm(detector.findMapCamera((5, chapter)) - expected) < 4


def test_conflicting_landmark_matches_reject_the_map(detector, monkeypatch):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    namespace = detector.findMapCamera.__func__.__globals__
    image = next(iter(namespace["mapLandmarkImg"].values()))
    detector.im[200:200 + image[0].shape[0], 400:400 + image[0].shape[1]] = image[0]
    monkeypatch.setitem(namespace, "mapLandmarkImg", {(5, 3, 0): image, (5, 3, 1): image})
    detector._loc = lambda *args: (.01, 0, (200, 100), (0, 0))
    with pytest.raises(RuntimeError, match="Ambiguous free-quest landmarks"):
        detector.findMapCamera((5, 3))


@pytest.mark.parametrize("filename, top, chapter", [
    ("ordeal-ii-map.png", 200, 3), ("ordeal-ii-map.png", 200, 4),
    ("ordeal-iii-map.png", 100, 2), ("ordeal-iii-map.png", 100, 4),
    ("ordeal-iv-lower-map.png", 100, 2), ("ordeal-iv-lower-map.png", 100, 3),
    ("ordeal-iv-city-marked-map.png", 100, 2), ("ordeal-iv-city-marked-map.png", 100, 3),
])
def test_other_chapter_maps_do_not_produce_a_tappable_camera(detector, filename, top, chapter):
    detector.im = numpy.zeros((720, 1280, 3), dtype=numpy.uint8)
    crop = cv2.imread(str(Path(__file__).parent / "fixtures" / filename))
    detector.im[top:top + crop.shape[0], 200:1080] = crop
    with pytest.raises(RuntimeError):
        detector.findMapCamera((5, chapter))


@pytest.mark.parametrize("vector", [(0, 1500), (0, -1500), (1500, 0), (-1500, 0)])
def test_new_map_drag_moves_toward_target_without_fast_fling(navigation, vector):
    navigation["OrdealMap"]((5, 4, 11), (0, 0))._pan(numpy.asarray(vector))
    start, end, duration = navigation["fgoDevice"].device.swipe.call_args.args
    displacement = start - end
    assert numpy.dot(displacement, vector) > 0
    assert abs(displacement[0]) <= 480
    assert abs(displacement[1]) <= 240
    assert duration >= 1000
    assert cv2.pointPolygonTest(navigation["Map"].poly, tuple(start), False) > 0
    assert cv2.pointPolygonTest(navigation["Map"].poly, tuple(end), False) > 0
    navigation["schedule"].sleep.assert_called_once()


def test_unknown_initial_map_does_not_start_dragging(navigation, map_not_found_error):
    navigation["Detect"].return_value.findMapCamera.side_effect = map_not_found_error("wrong map")
    node = navigation["OrdealMap"]((5, 4, 11), (1280, 3800))
    with pytest.raises(map_not_found_error):
        node._camera()
    navigation["fgoDevice"].device.swipe.assert_not_called()
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_brief_map_occlusion_requires_relocalization_before_any_tap(navigation, map_not_found_error):
    before = numpy.asarray((1280, 2000))
    after = numpy.asarray((1280, 2400))
    navigation["Detect"].return_value.findMapCamera.side_effect = [
        before, map_not_found_error("scenery overlay"),
        map_not_found_error("hidden scenery overlay"), after,
    ]
    node = navigation["OrdealMap"]((5, 4, 11), (1280, 3800))
    assert numpy.array_equal(node._camera(), before)
    assert numpy.array_equal(node._camera(), after)
    navigation["fgoDevice"].device.swipe.assert_called_once()
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_persistent_occlusion_stops_after_two_bounded_recovery_drags(navigation, map_not_found_error):
    node = navigation["OrdealMap"]((5, 4, 11), (1280, 3800))
    node._lastCamera = numpy.asarray((1280, 2000))
    navigation["Detect"].return_value.findMapCamera.side_effect = map_not_found_error("unrecognized")
    with pytest.raises(map_not_found_error):
        node._camera()
    assert navigation["fgoDevice"].device.swipe.call_count == 2
    navigation["fgoDevice"].device.touch.assert_not_called()


def test_unreachable_node_has_a_total_drag_limit(navigation):
    node = navigation["OrdealMap"]((5, 4, 11), (1280, 3800))
    for _ in range(node.MAX_PANS):
        node._pan(numpy.asarray((0, 1500)))
    with pytest.raises(RuntimeError, match="Cannot reach free-quest node"):
        node._pan(numpy.asarray((0, 1500)))
    assert navigation["fgoDevice"].device.swipe.call_count == node.MAX_PANS


def test_unavailable_free_quest_fails_instead_of_waiting_on_an_unopened_list(navigation):
    detect = navigation["Detect"].return_value
    detect.isMainInterface.return_value = True
    detect.findMapCamera.return_value = numpy.asarray((1280, 3800))
    detect.isQuestFreeContains.return_value = False
    node = navigation["OrdealMap"]((5, 4, 11), (1280, 3800))
    with pytest.raises(RuntimeError, match="check its unlock requirements"):
        node()
    assert navigation["fgoDevice"].device.touch.call_count == 1
    assert detect.isQuestFreeContains.call_count == 5


def test_successful_new_map_keeps_names_visible(navigation):
    detect = navigation["Detect"].return_value
    detect.isMainInterface.return_value = True
    detect.findMapCamera.return_value = numpy.asarray((1280, 3800))
    detect.isQuestFreeContains.return_value = True
    navigation["OrdealMap"]((5, 4, 11), (1280, 3800))()
    navigation["fgoDevice"].device.press.assert_not_called()
    navigation["fgoDevice"].device.perform.assert_not_called()
    assert navigation["fgoDevice"].device.touch.call_count == 1


def test_hidden_overlay_retry_selects_node_without_toggling_menu(navigation, map_not_found_error):
    detect = navigation["Detect"].return_value
    detect.isMainInterface.return_value = True
    detect.findMapCamera.side_effect = [
        map_not_found_error("blue marker"), numpy.asarray((1195, 2635)),
    ]
    detect.isQuestFreeContains.return_value = True
    navigation["OrdealMap"]((5, 4, 7), (1365, 2826.25))()
    device = navigation["fgoDevice"].device
    assert device.press.call_args_list == [call("\xBF")] * 3
    device.perform.assert_not_called()
    device.touch.assert_called_once()
    numpy.testing.assert_allclose(device.touch.call_args.args[0], (810, 551.25))


@pytest.mark.parametrize("index,key", [(0, "8"), (1, "4"), (2, "L")])
def test_first_three_quests_keep_existing_selection(selection, index, key):
    selection["_selectQuest"](index)
    selection["fgoDevice"].device.press.assert_called_once_with(key)
    selection["Detect"].assert_not_called()


@pytest.mark.parametrize("region,title", [("CN", "留校特训"), ("JP", "いのこり特訓")])
def test_fourth_school_quest_scrolls_then_selects_exact_title(selection, region, title):
    selection["XDetect"].region = region
    d = selection["Detect"].return_value
    d.locateQuestName.side_effect = [None, (830, 480)]
    selection["_selectQuest"](3, (5, 2, 2, 3))
    assert d.locateQuestName.call_args_list == [call(title), call(title)]
    selection["fgoDevice"].device.swipe.assert_called_once_with((1000, 550), (1000, 300), 800)
    selection["fgoDevice"].device.touch.assert_called_once_with((830, 480))
    selection["fgoDevice"].device.press.assert_not_called()


def test_fourth_quest_can_already_be_visible(selection):
    selection["Detect"].return_value.locateQuestName.return_value = (830, 480)
    selection["_selectQuest"](3, (5, 2, 2, 3))
    selection["fgoDevice"].device.swipe.assert_not_called()
    selection["fgoDevice"].device.touch.assert_called_once_with((830, 480))


def test_missing_fourth_quest_stops_without_selecting_another(selection):
    selection["Detect"].return_value.locateQuestName.return_value = None
    with pytest.raises(RuntimeError, match="unlock requirements"):
        selection["_selectQuest"](3, (5, 2, 2, 3))
    assert selection["fgoDevice"].device.swipe.call_count == 6
    assert selection["Detect"].return_value.locateQuestName.call_count == 7
    selection["fgoDevice"].device.touch.assert_not_called()
    selection["fgoDevice"].device.press.assert_not_called()


def test_fourth_quest_is_checked_after_final_allowed_scroll(selection):
    selection["Detect"].return_value.locateQuestName.side_effect = [None] * 6 + [(830, 480)]
    selection["_selectQuest"](3, (5, 2, 2, 3))
    assert selection["fgoDevice"].device.swipe.call_count == 6
    selection["fgoDevice"].device.touch.assert_called_once_with((830, 480))


def test_fourth_quest_does_not_scroll_an_unopened_list(selection):
    selection["Detect"].return_value.isQuestFreeContains.return_value = False
    with pytest.raises(RuntimeError, match="list is not visible"):
        selection["_selectQuest"](3, (5, 2, 2, 3))
    selection["fgoDevice"].device.swipe.assert_not_called()
    selection["fgoDevice"].device.touch.assert_not_called()


@pytest.mark.parametrize("quest", [None, (5, 2, 2), (5, 2, 2, 2)])
def test_fourth_quest_requires_matching_tuple(selection, quest):
    with pytest.raises(ValueError, match="matching quest tuple"):
        selection["_selectQuest"](3, quest)
    selection["Detect"].assert_not_called()


def test_quest_title_locator_rejects_other_titles_and_offsets_ocr_box():
    tree = ast.parse((ROOT / "fgoDetect.py").read_text(encoding="utf-8"))
    base = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "XDetectBase")
    method = next(n for n in base.body if isinstance(n, ast.FunctionDef) and n.name == "locateQuestName")
    namespace = {"numpy": numpy, "re": re}
    exec(compile(ast.Module(body=[method], type_ignores=[]), "fgoDetect.py", "exec"), namespace)
    d = SimpleNamespace(_crop=Mock(), ocr=Mock())
    box = numpy.asarray(((20, 380), (100, 380), (100, 400), (20, 400)))
    d.ocr.detect_and_ocr.return_value = [SimpleNamespace(text="突然叫出", box=box)]
    assert namespace["locateQuestName"](d, "留校特训") is None
    d.ocr.detect_and_ocr.return_value.append(SimpleNamespace(text="留校 特训", box=box))
    assert namespace["locateQuestName"](d, "留校特训") == (820, 480)
    d._crop.assert_called_with((760, 90, 1060, 600))


def test_main_keeps_fourth_quest_identity_when_returning_to_list(selection):
    tree = ast.parse((ROOT / "fgoKernel.py").read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Main")
    method = next(n for n in main.body if isinstance(n, ast.FunctionDef) and n.name == "__call__")
    namespace = {
        **selection, "_selectQuest": Mock(), "serialize": lambda lock: lambda func: func,
        "mutex": None, "schedule": Mock(), "_dismissPreBattlePopup": Mock(return_value=False),
        "_confirmBattleStart": Mock(), "_advanceBattleResult": Mock(),
    }
    exec(compile(ast.Module(body=[method], type_ignores=[]), "fgoKernel.py", "exec"), namespace)
    d = namespace["Detect"].return_value
    namespace["Detect"].cache = d
    d.isBattleContinue.return_value = False
    d.isSkillCastFailed.return_value = False
    d.isApEmpty.return_value = False
    d.isBattleFormationRestriction.return_value = False
    battle = Mock(return_value=True)
    battle.result = {"turn": 1, "time": 1, "material": {}}
    proc = SimpleNamespace(
        prepare=Mock(), battleClass=lambda: battle,
        battleCount=0, battleTurn=0, battleTime=0, material={}, teamIndex=0, autoFormation=False,
        chooseFriend=Mock(side_effect=[None, RuntimeError("stop before another battle")]),
    )
    with pytest.raises(RuntimeError, match="stop before"):
        namespace["__call__"](proc, 3, quest=(5, 2, 2, 3))
    assert namespace["_selectQuest"].call_args_list == [
        call(3, (5, 2, 2, 3)), call(3, (5, 2, 2, 3)),
    ]
