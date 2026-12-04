"""Run the detector + SOP rules over a video file or camera stream.

    python -m sop_vision.run_video --weights best.pt --source line.mp4 \
        --events events.jsonl --out violations.jsonl

--events is optional: JSONL coming from the metal detector / checkweigher / MES:
    {"t": 12.0, "type": "metal_detect"}   reject signal
    {"t": 0.0, "phase": "C"}              SOP stage change
"""
import argparse
import json
from dataclasses import asdict

import cv2
from ultralytics import YOLO

from .engine import Engine
from .types import Detection


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--weights", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--config", default="configs/filling_spray_dryer.yaml")
    p.add_argument("--events")
    p.add_argument("--out", default="violations.jsonl")
    p.add_argument("--conf", type=float, default=0.4)
    args = p.parse_args()

    engine = Engine.from_yaml(args.config)
    model = YOLO(args.weights)
    events = []
    if args.events:
        with open(args.events) as f:
            events = sorted((json.loads(line) for line in f if line.strip()), key=lambda e: e["t"])

    cap = cv2.VideoCapture(args.source)
    if not cap.isOpened():
        raise SystemExit(f"cannot open {args.source}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    frame_idx, n, phase = 0, 0, None
    with open(args.out, "w") as out:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = frame_idx / fps
            frame_idx += 1
            res = model.track(frame, persist=True, conf=args.conf, verbose=False)[0]
            dets = []
            for b in res.boxes:
                dets.append(Detection(
                    cls=res.names[int(b.cls)],
                    box=tuple(b.xyxyn[0].tolist()),
                    conf=float(b.conf),
                    track_id=int(b.id) if b.id is not None else None,
                ))
            due = []
            while events and events[0]["t"] <= t:
                e = events.pop(0)
                phase = e.get("phase", phase)
                if "type" in e:
                    due.append(e["type"])
            for v in engine.update(t, dets, due, phase):
                out.write(json.dumps(asdict(v)) + "\n")
                out.flush()
                n += 1
                print(f"[{v.t:8.1f}s] {v.rule_id}: {v.message}  (SOP {v.sop_ref})")
    print(f"{frame_idx} frames, {n} violations -> {args.out}")


if __name__ == "__main__":
    main()
