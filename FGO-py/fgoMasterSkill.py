"""Conservative battle-time Mystic Code recognition and skill policy."""

import json
import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy


ASSETS = Path(__file__).with_name("fgoImage") / "master"
MASTER_CODES = json.loads((ASSETS / "catalog.json").read_text(encoding="utf-8"))
ICON_NAMES = sorted({skill["icon"] for code in MASTER_CODES for skill in code["skills"]})
READY_THRESHOLD = .04

# These are explicit supported effects, not inferences from a shared icon.
HEAL = {980001, 980007, 980031, 980074, 980086, 980100}
DEFENSE = {980003, 980010, 980033, 980063, 980071}
CHARGE = {
    980008: 20, 980021: 10, 980039: 10, 980041: 10, 980066: 10,
    980069: 10, 980072: 10, 980078: 10, 980080: 10, 980083: 10,
    980084: 10, 980087: 5, 980090: 10, 980096: 10, 980101: 10,
}
BUFF = {
    980002: None, 980004: None, 980013: 2, 980016: 1, 980019: 1,
    980022: 0, 980025: 0, 980028: None, 980032: None, 980037: 0,
    980040: None, 980061: None, 980064: 2, 980067: 1, 980070: 2,
    980073: None, 980076: 2, 980079: None, 980082: 0, 980085: None,
}
PARTY = {980004, 980007, 980019, 980025, 980040, 980064, 980073, 980079, 980087, 980096}
SUPPORTED = HEAL | DEFENSE | CHARGE.keys() | BUFF.keys()


@lru_cache(maxsize=None)
def template(name):
    image = cv2.imread(str(ASSETS / name), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise FileNotFoundError(ASSETS / name)
    if name == "panel_frame.png":
        # Cooldown labels overlap the lower frame, even though the panel is open.
        image[40:, :, 3] = 0
    else:
        image = cv2.resize(image, (63, 63), interpolation=cv2.INTER_AREA)
    return image[:, :, :3], image[:, :, 3]


def icon_score(image, slot, name):
    crop = image[274:350, 868 + 88 * slot:948 + 88 * slot]
    rgb, mask = template(name)
    score = float(cv2.minMaxLoc(cv2.matchTemplate(
        crop, rgb, cv2.TM_SQDIFF_NORMED, mask=mask,
    ))[0])
    return score if numpy.isfinite(score) else float("inf")


def panel_open(image):
    return icon_score(image, 0, "panel_frame.png") < .035


def recognize_icons(image):
    result = []
    for slot in range(3):
        scores = sorted((icon_score(image, slot, name), name) for name in ICON_NAMES)
        result.append(scores[0][1] if scores[0][0] < READY_THRESHOLD
                      and scores[1][0] - scores[0][0] > .02 else None)
    return tuple(result)


def normalize_name(text):
    return re.sub(r"[\s·・:：.．]", "", text).casefold()


def identify_code(icons, names=None):
    if names is None and any(icon is None for icon in icons):
        return None
    candidates = [
        code for code in MASTER_CODES
        if all((icon is None or icon == skill["icon"])
               and (names is None or normalize_name(names[i]) == normalize_name(skill["name"]))
               for i, (icon, skill) in enumerate(zip(icons, code["skills"])))
    ]
    return candidates[0] if len(candidates) == 1 else None


def planned_hougu(servants, ready, enemy, final_stage):
    targeted, area, support = [
        [i for i in range(3) if ready[i] and servants[i][0] and servants[i][5][0] == kind]
        for kind in range(3)
    ]
    if not (final_stage or sum(hp > 0 for hp in enemy) > 1 and sum(enemy) > 12000):
        area = []
    if not (final_stage or max(enemy) > 23000 + 8000 * len(area)):
        targeted = []
    return targeted, area, support


def choose_target(skill_id, hp, np, planned, colors, enemy_charged):
    living = [i for i in range(3) if hp[i] > 0]
    if not living:
        return None
    party = skill_id in PARTY
    if skill_id in CHARGE:
        candidates = [i for i in living if 100 - CHARGE[skill_id] <= np[i] < 100]
        target = min(candidates, key=lambda i: np[i]) if candidates else None
    elif skill_id in HEAL:
        target = min(living, key=lambda i: hp[i])
        if hp[target] >= 6600:
            target = None
    elif skill_id in DEFENSE:
        target = min(living, key=lambda i: hp[i]) if enemy_charged else None
    elif skill_id in BUFF:
        candidates = [i for i in planned if i in living
                      and (BUFF[skill_id] is None or colors[i] == BUFF[skill_id])]
        target = candidates[0] if candidates else None
    else:
        target = None
    return (0 if party else target + 1) if target is not None else None
