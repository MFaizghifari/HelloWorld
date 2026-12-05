# SOP vision monitor: Spray Dryer filling room

Camera-based compliance checks for two SOPs, using the fixed "IPC" camera in the
filling room:

- **SOP-PRD-SD-002 Filling** -> `configs/filling_spray_dryer.yaml`
- **SOP-PRD-SD-001 Prefilling** -> `configs/prefilling_spray_dryer.yaml`

It has two parts:

1. **Detector**: a YOLO object detector fine-tuned on frames from the filling room
   (`training/`). **No trained weights are included: this needs labelled footage
   from the real line.**
2. **Rule engine**: turns detections into SOP violations (`sop_vision/engine.py`).
   Pure Python, tested with synthetic detections.

## Filling SOP: what the camera checks

| Rule id | SOP item | How it is detected |
|---|---|---|
| `PPE` | 1, A: mask, hairnet, overcoat | `no_mask` / `no_hairnet` / `no_overcoat` visible for 3 s |
| `GLOVES_REQUIRED` | 1, A: gloves on at filling | `bare_hand` in filling zone for 2 s |
| `GLOVES_MUST_BE_OFF` | 1, E: gloves off for pallets / carton making | `glove_hand` in the carton/pallet zones for 2 s |
| `HAND_IN_BOX` | B: no hands inside the box | hand centre inside an `open_carton` (rim excluded) for 0.5 s |
| `REJECT_NOT_QUARANTINED` | C, E: rejects go to quarantine pallet | after a reject signal, no new carton appears in the quarantine zone within 120 s |
| `DOOR_OPEN` | 1, A: door closed | `door_open` visible for 5 s. Not usable on the current camera (door hidden behind the silo) |

PPE classes are evidence of a violation (a visible unmasked face), not "no mask
found": in the site footage the worker often has their back to the camera, and a
presence-based rule would flag that.

`REJECT_NOT_QUARANTINED` needs the reject signal (metal detector, checkweigher,
operator FM report) fed in as events; the camera only confirms where the box went.

## Prefilling SOP: what the camera checks

The camera cannot tell which stage (A-D) is running, so the stage is passed in as
`phase` from MES or the operator.

| Rule id | SOP item | How it is detected |
|---|---|---|
| `PPE_MEDIUM` | 1: hairnet, mask (all stages) | `no_mask` / `no_hairnet` visible for 3 s |
| `PPE_HIGH` | 1, D: overcoat | `no_overcoat` visible for 3 s during stage D |
| `LINE_NOT_CLEARED` | B: FG removed from the room | any carton visible for 10 s during stage C |

Everything else in the prefilling SOP (sanitising with ethanol, vibro/magnet/BFM
assembly on the upper level, drain closed, dust-free wipe-down, 5-point scale
calibration, leak-tight joints) is not visible from this camera and stays with the
supervisor checklist in section 4.

## Filling SOP: what the camera does not check

| SOP item | Why | Better source |
|---|---|---|
| Weight 20.05 / 20.5 kg, 1% tolerance | not visible | scale / MES |
| Scale and inline-metal calibration, test weight and test ball secured | small objects, not reliably visible | MES checklist, supervisor sign-off |
| MES login, label scan | screen/scanner state | MES |
| Hand sanitising | no reliable visual cue | dispenser sensor |
| Liner intact / inflated, hot seal tight, air removed, FM in product | fine detail, needs a dedicated close-up camera | phase 2, separate model |
| Sample box not taped, FG box taped | needs per-box identity (label scan) | phase 2, MES + close-up camera |
| Overcoat cleanliness | subjective | supervisor |

Filling shoes: the yellow boots are clearly visible in the footage and could be
added as a class, but they are hidden whenever the worker stands behind the
conveyor, so they are not a rule yet.

## Use

```bash
pip install -r requirements.txt
python -m pytest tests                      # rule engine tests

python training/extract_frames.py clip.mp4  # sharp stills for labelling
python training/train.py --epochs 100       # after adding labelled data
python -m sop_vision.run_video --weights runs/detect/train/weights/best.pt \
    --source rtsp://camera/stream --events events.jsonl
```

## PoC visual stream

`sop_vision/stream.py` shows the video with zones, tracked people and a live rule
panel. It works with a file, a webcam index or an RTSP address.

```bash
# live view in a browser at http://localhost:8080
python -m sop_vision.stream --weights yolo11s.pt --source rtsp://camera/stream --glove-heuristic

# annotated file instead
python -m sop_vision.stream --weights yolo11s.pt --source clip.mp4 --glove-heuristic --save out.mp4
```

Until a detector is trained on site footage, the PoC runs on the general-purpose
`yolo11s.pt` weights, which only know `person`. `--glove-heuristic` adds a
colour-based stand-in that reports blue blobs on a person as `glove_hand`. It is
there to demonstrate the pipeline, not to be relied on. Rules whose classes
no detector provides yet are shown grey as "no detector yet".

Before the first run:

- Label frames with the 10 classes in `training/dataset.yaml`.
- Confirm the zone polygons in `configs/filling_spray_dryer.yaml`. They were
  estimated from two site clips; the quarantine pallet position is an assumption.
- Record footage at real-time speed. Fast-forward exports smear most frames and
  break the per-second thresholds.
- Tune `min_duration_s` per rule against real footage.

## Notes

- Ultralytics YOLO is AGPL-3.0; commercial use inside a closed system needs their
  enterprise licence or a different detector. Only `run_video.py` and
  `training/train.py` depend on it.
