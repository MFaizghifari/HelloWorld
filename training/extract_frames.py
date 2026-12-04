"""Pull sharp, non-duplicate stills out of CCTV clips for labelling.

    python training/extract_frames.py clip1.mp4 clip2.mp4 --out datasets/filling/images/raw

Needs ffmpeg on PATH. Blurry frames (fast-forward smear, motion blur) are
dropped: lower --max-blur is stricter.
"""
import argparse
import pathlib
import subprocess

p = argparse.ArgumentParser()
p.add_argument("videos", nargs="+")
p.add_argument("--out", default="datasets/filling/images/raw")
p.add_argument("--fps", type=float, default=2, help="frames sampled per second of video")
p.add_argument("--max-blur", type=float, default=5.0, help="ffmpeg blurdetect score cut-off")
args = p.parse_args()

out = pathlib.Path(args.out)
out.mkdir(parents=True, exist_ok=True)
for video in args.videos:
    stem = pathlib.Path(video).stem
    vf = (f"fps={args.fps},blurdetect,"
          f"metadata=select:key=lavfi.blur:value={args.max_blur}:function=less,"
          "mpdecimate")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", vf, "-vsync", "vfr",
                    str(out / f"{stem}_%04d.jpg")], check=True)
    print(f"{video}: {len(list(out.glob(stem + '_*.jpg')))} frames kept")
