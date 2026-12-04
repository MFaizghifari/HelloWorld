import os

import pytest

from sop_vision import Detection as D, Engine

CFG = os.path.join(os.path.dirname(__file__), "..", "configs", "filling_spray_dryer.yaml")
PRE = os.path.join(os.path.dirname(__file__), "..", "configs", "prefilling_spray_dryer.yaml")
PERSON = D("person", (0.4, 0.2, 0.6, 0.9), track_id=1)
NO_MASK = D("no_mask", (0.48, 0.25, 0.52, 0.3))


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
    assert run(engine, [[PERSON, glove]] * 100) == []


def test_worker_with_back_to_camera_is_not_flagged(engine):
    # only positive evidence (a visible unmasked face) counts, not absence of a mask box
    assert run(engine, [[PERSON]] * 100) == []


def test_missing_mask_fires_once_after_debounce(engine):
    no_mask = [PERSON, NO_MASK]
    assert run(engine, [no_mask] * 20) == []  # 2 s < 3 s threshold
    v = run(Engine.from_yaml(CFG), [no_mask] * 100)
    assert ids(v) == ["PPE"] and "no_mask" in v[0].message


def test_detector_flicker_does_not_fire(engine):
    no_mask = [PERSON, NO_MASK]
    ok = [PERSON]
    assert run(engine, ([no_mask] * 5 + [ok] * 15) * 10) == []


def test_violation_rearms_after_clearing(engine):
    no_mask = [PERSON, NO_MASK]
    ok = [PERSON]
    assert ids(run(engine, [no_mask] * 40 + [ok] * 20 + [no_mask] * 40)) == ["PPE", "PPE"]


def test_bare_hand_at_filling(engine):
    assert ids(run(engine, [[D("bare_hand", (0.48, 0.5, 0.52, 0.55))]] * 30)) == ["GLOVES_REQUIRED"]


def test_gloves_on_while_moving_pallet(engine):
    glove_at_pallet = D("glove_hand", (0.3, 0.2, 0.34, 0.25))
    assert ids(run(engine, [[glove_at_pallet]] * 30)) == ["GLOVES_MUST_BE_OFF"]


def test_bare_hand_at_pallet_is_fine(engine):
    assert run(engine, [[D("bare_hand", (0.3, 0.2, 0.34, 0.25))]] * 30) == []


def test_door_open(engine):
    door = D("door_open", (0.0, 0.0, 0.1, 0.5))
    assert run(engine, [[door]] * 40) == []  # 4 s
    assert ids(run(Engine.from_yaml(CFG), [[door]] * 60)) == ["DOOR_OPEN"]


def test_hand_in_box(engine):
    box = D("open_carton", (0.42, 0.35, 0.58, 0.75))  # under the filler
    inside = D("bare_hand", (0.49, 0.53, 0.51, 0.57))
    on_rim = D("bare_hand", (0.42, 0.53, 0.44, 0.57))
    assert ids(run(engine, [[box, inside]] * 10)) == ["HAND_IN_BOX"]
    assert run(Engine.from_yaml(CFG), [[box, on_rim]] * 10) == []


def test_reject_quarantined_in_time(engine):
    carton_q = D("carton", (0.62, 0.33, 0.68, 0.4))
    frames = [([], ["metal_detect"])] + [[]] * 300 + [[carton_q]] + [[]] * 1500
    assert run(engine, frames) == []


def test_reject_not_quarantined(engine):
    carton_fg = D("carton", (0.3, 0.2, 0.4, 0.4))  # went to the FG pallet instead
    frames = [([], ["metal_detect"])] + [[carton_fg]] * 1300
    v = run(engine, frames)
    assert ids(v) == ["REJECT_NOT_QUARANTINED"] and "metal_detect" in v[0].message


def test_two_rejects_need_two_cartons(engine):
    carton_q = D("carton", (0.62, 0.33, 0.68, 0.4))
    frames = [([], ["metal_detect"]), ([], ["overweight"]), [carton_q]] + [[]] * 1300
    assert ids(run(engine, frames)) == ["REJECT_NOT_QUARANTINED"]


def test_config_typo_is_rejected():
    with pytest.raises(ValueError):
        Engine({"classes": ["person"], "zones": {}, "rules": [
            {"id": "X", "type": "forbidden_class", "classes": ["bear_hand"]}]})


def test_carton_already_in_quarantine_does_not_settle_new_reject(engine):
    old = D("carton", (0.62, 0.33, 0.68, 0.4))
    frames = [[old]] * 50 + [([old], ["metal_detect"])] + [[old]] * 1300
    assert ids(run(engine, frames)) == ["REJECT_NOT_QUARANTINED"]


def test_second_carton_in_quarantine_settles_reject(engine):
    old, new = D("carton", (0.62, 0.33, 0.68, 0.4)), D("carton", (0.6, 0.33, 0.64, 0.4))
    frames = [[old]] * 50 + [([old], ["metal_detect"])] + [[old]] * 100 + [[old, new]] * 1300
    assert run(engine, frames) == []


def test_prefilling_overcoat_only_required_in_phase_d():
    frames = [[PERSON, D("no_overcoat", (0.42, 0.35, 0.58, 0.8))]] * 60
    e = Engine.from_yaml(PRE)
    assert [v for f in frames for v in e.update(0, f, phase="B")] == []
    e = Engine.from_yaml(PRE)
    assert ids([v for i, f in enumerate(frames) for v in e.update(i / 10, f, phase="D")]) == ["PPE_HIGH"]


def test_prefilling_cartons_left_after_line_clearance():
    frames = [[D("carton", (0.3, 0.2, 0.4, 0.4))]] * 150
    e = Engine.from_yaml(PRE)
    assert ids([v for i, f in enumerate(frames) for v in e.update(i / 10, f, phase="C")]) == ["LINE_NOT_CLEARED"]
    e = Engine.from_yaml(PRE)
    assert [v for i, f in enumerate(frames) for v in e.update(i / 10, f, phase="D")] == []
