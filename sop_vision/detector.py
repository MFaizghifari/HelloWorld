"""Video sources and the detector wrapper shared by run_video and stream."""
import time

import cv2
import numpy as np
from ultralytics import YOLO

from .types import Detection


def is_live(source):
    return str(source).isdigit() or "://" in str(source)


def frames(source, fps=10.0):
    """Yield (t_seconds, frame) at roughly `fps`. Files use the video clock;
    live streams use the wall clock and reconnect when the stream drops."""
    live = is_live(source)
    start = time.time()
    while True:
        cap = cv2.VideoCapture(int(source) if str(source).isdigit() else source)
        if not cap.isOpened():
            if not live:
                raise SystemExit(f"cannot open {source}")
            print(f"cannot open {source}, retrying in 5 s")
            time.sleep(5)
            continue
        last = -1e9
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            t = time.time() - start if live else cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if t - last >= 1.0 / fps:
                last = t
                yield t, frame
        cap.release()
        if not live:
            return
        print("stream dropped, reconnecting")
        time.sleep(2)


def blue_gloves(frame, people):
    """PoC STAND-IN, not a trained model: finds blue-nitrile-coloured blobs on
    or next to a detected person and reports them as `glove_hand`."""
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (98, 110, 90), (118, 255, 255))
    out = []
    for p in people:
        x1, y1, x2, y2 = p.box
        mx = (x2 - x1) * 0.15
        px1, px2 = int(max(0, x1 - mx) * w), int(min(1, x2 + mx) * w)
        py1, py2 = int(y1 * h), int(y2 * h)
        roi = mask[py1:py2, px1:px2]
        person_area = max(1, (py2 - py1) * (px2 - px1))
        contours, _ = cv2.findContours(roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            area = cv2.contourArea(c)
            if 12 <= area <= 0.04 * person_area:  # hand-sized relative to the person
                bx, by, bw, bh = cv2.boundingRect(c)
                out.append(Detection("glove_hand", ((px1 + bx) / w, (py1 + by) / h,
                                                    (px1 + bx + bw) / w, (py1 + by + bh) / h), 0.5))
    return out


class Detector:
    def __init__(self, weights, conf=0.4, glove_heuristic=False):
        self.model = YOLO(weights)
        self.conf = conf
        self.glove_heuristic = glove_heuristic

    def __call__(self, frame):
        res = self.model.track(frame, persist=True, conf=self.conf, verbose=False)[0]
        dets = [Detection(cls=res.names[int(b.cls)], box=tuple(b.xyxyn[0].tolist()),
                          conf=float(b.conf), track_id=int(b.id) if b.id is not None else None)
                for b in res.boxes]
        if self.glove_heuristic:
            dets += blue_gloves(frame, [d for d in dets if d.cls == "person"])
        return dets
