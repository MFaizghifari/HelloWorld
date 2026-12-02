import os

import pytest

from sop_vision import Detection as D, Engine

CFG = os.path.join(os.path.dirname(__file__), "..", "configs", "filling_spray_dryer.yaml")
PERSON = D("person", (0.4, 0.2, 0.6, 0.9), track_id=1)
FULL_PPE = [D("mask", (0.48, 0.25, 0.52, 0.3)), D("hairnet", (0.47, 0.2, 0.53, 0.25)),
            D("overcoat", (0.42, 0.35, 0.58, 0.8))]


@pytest.fixture
def engine():
    return Engine.from_yaml(CFG)


def run(engine, frames, fps=10):
    """frames: list of (detections, events) or detections."""
    out = []
    for i, f in enumerate(frames):
        dets, events = f if isinstance(f, tuple) else (f, [])
        out += engine.update(i / fps, dets, events)
    return out


def ids(violations):
    return [v.rule_id for v in violations]


def test_compliant_scene_is_silent(engine):
    glove = D("glove_hand", (0.48, 0.5, 0.52, 0.55))  # in filling zone
    assert run(engine, [[PERSON, glove] + FULL_PPE] * 100) == []


def test_missing_mask_fires_once_after_debounce(engine):
    no_mask = [PERSON] + FULL_PPE[1:]
    assert run(engine, [no_mask] * 20) == []  # 2 s < 3 s threshold
    v = run(Engine.from_yaml(CFG), [no_mask] * 100)
    assert ids(v) == ["PPE"] and "mask" in v[0].message


def test_detector_flicker_does_not_fire(engine):
    no_mask = [PERSON] + FULL_PPE[1:]
    ok = [PERSON] + FULL_PPE
    assert run(engine, ([no_mask] * 5 + [ok] * 15) * 10) == []


def test_violation_rearms_after_clearing(engine):
    no_mask = [PERSON] + FULL_PPE[1:]
    ok = [PERSON] + FULL_PPE
    assert ids(run(engine, [no_mask] * 40 + [ok] * 20 + [no_mask] * 40)) == ["PPE", "PPE"]


def test_bare_hand_at_filling(engine):
    assert ids(run(engine, [[D("bare_hand", (0.48, 0.5, 0.52, 0.55))]] * 30)) == ["GLOVES_REQUIRED"]


def test_gloves_on_while_moving_pallet(engine):
    glove_at_pallet = D("glove_hand", (0.8, 0.7, 0.84, 0.75))
    assert ids(run(engine, [[glove_at_pallet]] * 30)) == ["GLOVES_MUST_BE_OFF"]


def test_bare_hand_at_pallet_is_fine(engine):
    assert run(engine, [[D("bare_hand", (0.8, 0.7, 0.84, 0.75))]] * 30) == []


def test_door_open(engine):
    door = D("door_open", (0.0, 0.0, 0.1, 0.5))
    assert run(engine, [[door]] * 40) == []  # 4 s
    assert ids(run(Engine.from_yaml(CFG), [[door]] * 60)) == ["DOOR_OPEN"]


def test_hand_in_box(engine):
    box = D("open_carton", (0.1, 0.3, 0.3, 0.7))  # carton-forming zone
    inside = D("bare_hand", (0.19, 0.48, 0.21, 0.52))
    on_rim = D("bare_hand", (0.10, 0.48, 0.12, 0.52))
    assert ids(run(engine, [[box, inside]] * 10)) == ["HAND_IN_BOX"]
    assert run(Engine.from_yaml(CFG), [[box, on_rim]] * 10) == []


def test_reject_quarantined_in_time(engine):
    carton_q = D("carton", (0.8, 0.1, 0.9, 0.3))
    frames = [([], ["metal_detect"])] + [[]] * 300 + [[carton_q]] + [[]] * 1500
    assert run(engine, frames) == []


def test_reject_not_quarantined(engine):
    carton_fg = D("carton", (0.8, 0.7, 0.9, 0.9))  # went to the FG pallet instead
    frames = [([], ["metal_detect"])] + [[carton_fg]] * 1300
    v = run(engine, frames)
    assert ids(v) == ["REJECT_NOT_QUARANTINED"] and "metal_detect" in v[0].message


def test_two_rejects_need_two_cartons(engine):
    carton_q = D("carton", (0.8, 0.1, 0.9, 0.3))
    frames = [([], ["metal_detect"]), ([], ["overweight"]), [carton_q]] + [[]] * 1300
    assert ids(run(engine, frames)) == ["REJECT_NOT_QUARANTINED"]


def test_config_typo_is_rejected():
    with pytest.raises(ValueError):
        Engine({"classes": ["person"], "zones": {}, "rules": [
            {"id": "X", "type": "forbidden_class", "classes": ["bear_hand"]}]})


def test_carton_already_in_quarantine_does_not_settle_new_reject(engine):
    old = D("carton", (0.8, 0.1, 0.9, 0.3))
    frames = [[old]] * 50 + [([old], ["metal_detect"])] + [[old]] * 1300
    assert ids(run(engine, frames)) == ["REJECT_NOT_QUARANTINED"]


def test_second_carton_in_quarantine_settles_reject(engine):
    old, new = D("carton", (0.8, 0.1, 0.9, 0.3)), D("carton", (0.72, 0.1, 0.79, 0.3))
    frames = [[old]] * 50 + [([old], ["metal_detect"])] + [[old]] * 100 + [[old, new]] * 1300
    assert run(engine, frames) == []
