# SOP vision monitor: Filling Spray Dryer (SOP-PRD-SD-002)

Camera-based compliance checks for the spray dryer filling room. It has two parts:

1. **Detector**: a YOLO object detector fine-tuned on frames from the filling room
   (`training/`). **No trained weights are included: this needs labelled footage
   from the real line.**
2. **Rule engine**: turns detections into SOP violations (`sop_vision/engine.py`,
   rules in `configs/filling_spray_dryer.yaml`). Pure Python, tested with
   synthetic detections.

## What the camera checks

| Rule id | SOP item | How it is detected |
|---|---|---|
| `PPE` | 1, A: mask, hairnet, overcoat | person in hygiene zone without each item for 3 s |
| `DOOR_OPEN` | 1, A: door closed | `door_open` visible for 5 s |
| `GLOVES_REQUIRED` | 1, A: gloves on at filling | `bare_hand` in filling zone for 2 s |
| `GLOVES_MUST_BE_OFF` | 1, E: gloves off for pallets / carton making | `glove_hand` in pallet or carton-forming zone for 2 s |
| `HAND_IN_BOX` | B: no hands inside the box | hand centre inside an `open_carton` (rim excluded) for 0.5 s |
| `REJECT_NOT_QUARANTINED` | C, E: rejects go to quarantine pallet | after a reject signal, no new carton appears in the quarantine zone within 120 s |

`REJECT_NOT_QUARANTINED` needs the reject signal (metal detector, checkweigher,
operator FM report) fed in as events; the camera only confirms where the box went.

## What the camera does not check

| SOP item | Why | Better source |
|---|---|---|
| Weight 20.05 / 20.5 kg, 1% tolerance | not visible | scale / MES |
| Scale and inline-metal calibration, test weight and test ball secured | small objects, not reliably visible | MES checklist, supervisor sign-off |
| MES login, label scan | screen/scanner state | MES |
| Hand sanitising | no reliable visual cue | dispenser sensor |
| Filling shoes | hard to tell from ordinary shoes | entry check |
| Liner intact / inflated, hot seal tight, air removed, FM in product | fine detail, needs a dedicated close-up camera | phase 2, separate model |
| Sample box not taped, FG box taped | needs per-box identity (label scan) | phase 2, MES + close-up camera |
| Overcoat cleanliness | subjective | supervisor |

## Use

```bash
pip install -r requirements.txt
python -m pytest tests                      # rule engine tests

python training/train.py --epochs 100       # after adding labelled data
python -m sop_vision.run_video --weights runs/detect/train/weights/best.pt \
    --source rtsp://camera/stream --events events.jsonl
```

Before the first run:

- Label frames with the 10 classes in `training/dataset.yaml`.
- Redraw the zone polygons in `configs/filling_spray_dryer.yaml` on a still from
  the installed camera. The shipped polygons are placeholders.
- Tune `min_duration_s` per rule against real footage.

## Notes

- Ultralytics YOLO is AGPL-3.0; commercial use inside a closed system needs their
  enterprise licence or a different detector. Only `run_video.py` and
  `training/train.py` depend on it.
- PPE is detected by presence (mask/hairnet/overcoat boxes on a person), so a
  worker facing away from the camera can be flagged for a missing mask. Mount the
  camera to see faces at the filling station, or add a second view.
