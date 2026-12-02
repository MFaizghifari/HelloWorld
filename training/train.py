"""Fine-tune a YOLO detector on labelled filling-room frames.

    python training/train.py --epochs 100
"""
import argparse

from ultralytics import YOLO

p = argparse.ArgumentParser()
p.add_argument("--data", default="training/dataset.yaml")
p.add_argument("--base", default="yolo11s.pt")
p.add_argument("--epochs", type=int, default=100)
p.add_argument("--imgsz", type=int, default=960)  # hands/gloves are small objects
args = p.parse_args()

YOLO(args.base).train(data=args.data, epochs=args.epochs, imgsz=args.imgsz)
