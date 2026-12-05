"""PoC visual stream: video with zones, detections and live rule status.

    # watch in a browser at http://localhost:8080
    python -m sop_vision.stream --weights yolo11s.pt --source rtsp://camera/stream

    # or render an annotated file
    python -m sop_vision.stream --weights yolo11s.pt --source clip.mp4 --save out.mp4

--glove-heuristic adds a colour-based stand-in for glove detection so the PoC
can show a rule firing before a detector has been trained on site footage.
"""
import argparse
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

from .detector import Detector, frames, is_live
from .engine import Engine

VIEW_W, PANEL_W = 1272, 400
GREEN, AMBER, RED, GREY, WHITE = (90, 200, 90), (40, 180, 255), (60, 60, 235), (150, 150, 150), (240, 240, 240)
ZONE_COLOURS = [(255, 200, 0), (0, 200, 255), (200, 100, 255), (120, 255, 120)]
BOX_COLOURS = {"person": (255, 255, 255), "glove_hand": (255, 140, 0), "bare_hand": RED}
FONT = cv2.FONT_HERSHEY_SIMPLEX


def text(img, s, org, scale=0.5, colour=WHITE, thick=1, outline=False):
    if outline:  # keeps labels readable on top of video
        cv2.putText(img, s, org, FONT, scale, (0, 0, 0), thick + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, FONT, scale, colour, thick, cv2.LINE_AA)


def render(frame, engine, dets, t, flashes, log, known):
    h = int(frame.shape[0] * VIEW_W / frame.shape[1])
    view = cv2.resize(frame, (VIEW_W, h), interpolation=cv2.INTER_CUBIC)

    overlay = view.copy()
    zones = [(n, p) for n, p in engine.zones.items() if len(p) != 4 or p != [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]]
    for i, (name, poly) in enumerate(zones):
        pts = np.array([[x * VIEW_W, y * h] for x, y in poly], np.int32)
        cv2.fillPoly(overlay, [pts], ZONE_COLOURS[i % 4])
    view = cv2.addWeighted(overlay, 0.18, view, 0.82, 0)
    for i, (name, poly) in enumerate(zones):
        pts = np.array([[x * VIEW_W, y * h] for x, y in poly], np.int32)
        cv2.polylines(view, [pts], True, ZONE_COLOURS[i % 4], 2, cv2.LINE_AA)
        text(view, name, (pts[:, 0].min() + 6, pts[:, 1].max() - 8), 0.5, ZONE_COLOURS[i % 4], outline=True)

    for d in dets:
        if d.cls not in known:
            continue  # classes the rules don't use (pretrained detector noise)
        x1, y1, x2, y2 = (int(d.box[0] * VIEW_W), int(d.box[1] * h), int(d.box[2] * VIEW_W), int(d.box[3] * h))
        colour = BOX_COLOURS.get(d.cls, AMBER)
        cv2.rectangle(view, (x1, y1), (x2, y2), colour, 2)
        label = d.cls + (f" #{d.track_id}" if d.track_id is not None else "")
        if d.cls == "person":
            text(view, label, (x1, max(14, y1 - 6)), 0.5, colour, outline=True)

    panel = np.full((h, PANEL_W, 3), 28, np.uint8)
    text(panel, "SOP MONITOR  (PoC)", (16, 32), 0.7, WHITE, 2)
    text(panel, f"{engine.sop}   t = {t:6.1f} s", (16, 58), 0.5, GREY)
    text(panel, "RULES", (16, 96), 0.5, GREY)
    pending = engine.pending()
    y = 124
    for rule in engine.rules:
        rid = rule["id"]
        needs = [rule.get("classes", []) + rule.get("hands", [])]
        needs += [[rule[k]] for k in ("class", "container") if k in rule]
        usable = all(any(c in known for c in group) for group in needs)
        if t - flashes.get(rid, -1e9) < 4:
            colour, state = RED, "VIOLATION"
        elif rid in pending:
            colour, state = AMBER, "checking"
        elif usable:
            colour, state = GREEN, "ok"
        else:
            colour, state = GREY, "no detector yet"
        cv2.circle(panel, (26, y - 5), 7, colour, -1, cv2.LINE_AA)
        text(panel, rid, (44, y), 0.45, WHITE)
        text(panel, state, (PANEL_W - 130, y), 0.45, colour)
        y += 26
    y += 18
    text(panel, "VIOLATION LOG", (16, y), 0.5, GREY)
    for v in log[-6:][::-1]:
        y += 26
        text(panel, f"{v.t:6.1f}s  {v.rule_id}", (16, y), 0.45, RED)
        y += 18
        text(panel, v.message[:46], (28, y), 0.4, GREY)
    return np.hstack([view, panel])


class Latest:
    jpeg = None
    lock = threading.Condition()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path != "/stream":
            body = (b"<html><body style='margin:0;background:#111'>"
                    b"<img src='/stream' style='width:100%'></body></html>")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        try:
            while True:
                with Latest.lock:
                    Latest.lock.wait(timeout=5)
                    jpeg = Latest.jpeg
                if jpeg is None:
                    continue
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--weights", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--config", default="configs/filling_spray_dryer.yaml")
    p.add_argument("--conf", type=float, default=0.4)
    p.add_argument("--fps", type=float, default=10, help="frames analysed per second")
    p.add_argument("--phase", help="SOP stage, for configs that use phases")
    p.add_argument("--glove-heuristic", action="store_true")
    p.add_argument("--save", help="write the annotated video to this file instead of serving it")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--loop", action="store_true", help="replay a file source forever (demo)")
    args = p.parse_args()

    engine = Engine.from_yaml(args.config)
    detect = Detector(args.weights, args.conf, args.glove_heuristic)
    known = set(detect.model.names.values()) | ({"glove_hand"} if args.glove_heuristic else set())

    if not args.save:
        server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"open http://localhost:{args.port}")

    writer, n = None, 0
    while True:
        flashes, log, t0 = {}, [], time.time()
        for t, frame in frames(args.source, args.fps):
            dets = detect(frame)
            for v in engine.update(t, dets, phase=args.phase):
                flashes[v.rule_id] = t
                log.append(v)
                print(f"[{v.t:8.1f}s] {v.rule_id}: {v.message}")
            img = render(frame, engine, dets, t, flashes, log, known)
            n += 1
            if args.save:
                if writer is None:
                    writer = cv2.VideoWriter(args.save, cv2.VideoWriter_fourcc(*"mp4v"), args.fps,
                                             (img.shape[1], img.shape[0]))
                writer.write(img)
            else:
                with Latest.lock:
                    Latest.jpeg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
                    Latest.lock.notify_all()
                if not is_live(args.source):  # play files at their own speed
                    time.sleep(max(0, t - (time.time() - t0)))
        if not (args.loop and not args.save):
            break
        engine = Engine.from_yaml(args.config)
    if writer is not None:
        writer.release()
        print(f"{n} frames -> {args.save}")


if __name__ == "__main__":
    main()
