#!/usr/bin/env python3
"""Live viewer for the XIAO ESP32S3 Sense camera, with on-screen controls.

OpenCV only: the MJPEG stream opens directly in cv2.VideoCapture and the
trackbars talk to the firmware's /control endpoint, so brightness, exposure,
white balance tint, quality and the built-in LED can be changed while the
picture keeps running.

    python viewer.py
    python viewer.py --host 192.168.8.114

Keys: q or Esc quits, s saves a snapshot.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import cv2

WINDOW = "XIAO Sense S3"
PANEL = "camera controls"

# label on the trackbar, firmware variable, trackbar min, trackbar max, offset
SLIDERS = [
    ("brightness", "brightness", 0, 4, -2),
    ("contrast", "contrast", 0, 4, -2),
    ("saturation", "saturation", 0, 4, -2),
    ("exposure", "ae_level", 0, 4, -2),
    ("quality", "quality", 4, 63, 0),
    ("led light", "led_intensity", 0, 255, 0),
]

# framesize index as named in the firmware's sensor table
FRAMESIZES = {
    "96x96": 0, "qqvga": 1, "128x128": 2, "qcif": 3, "hqvga": 4, "240x240": 5,
    "qvga": 6, "320x320": 7, "cif": 8, "hvga": 9, "vga": 10, "svga": 11,
    "xga": 12, "720p": 13, "hd": 13, "sxga": 14, "uxga": 15,
}


def get_status(host: str, port: int) -> dict:
    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}/status", timeout=2
        ) as resp:
            return json.loads(resp.read())
    except Exception:  # noqa: BLE001 - status is optional, defaults are fine
        return {}


def set_control(host: str, port: int, var: str, value: int) -> None:
    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}/control?var={var}&val={value}", timeout=1
        ) as resp:
            resp.read()
    except Exception as exc:  # noqa: BLE001 - never break the viewer over it
        print(f"  {var}={value} failed: {exc}", file=sys.stderr)


def camera_ready(host: str, port: int, timeout: float = 5.0) -> bool:
    """True if the board can actually produce a JPEG at its current settings."""
    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}/capture", timeout=timeout
        ) as resp:
            return resp.status == 200 and resp.read(2) == b"\xff\xd8"
    except Exception:  # noqa: BLE001 - a failed capture is just "not ready"
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="XIAO Sense S3 camera viewer")
    ap.add_argument("--host", default="192.168.8.114")
    ap.add_argument("--stream-port", type=int, default=81)
    ap.add_argument("--web-port", type=int, default=80)
    ap.add_argument("--width", type=int, default=640, help="window width")
    ap.add_argument("--framesize", default="720p",
                    help="startup resolution: 720p, vga, svga, xga, qvga, cif, "
                         "hvga, sxga, uxga, hd, or 0-15 (default 720p)")
    args = ap.parse_args()

    key = str(args.framesize).lower()
    if key in FRAMESIZES:
        framesize = FRAMESIZES[key]
    elif key.isdigit() and 0 <= int(key) <= 15:
        framesize = int(key)
    else:
        ap.error(f"unknown --framesize '{args.framesize}'")

    url = f"http://{args.host}:{args.stream_port}/stream"
    print(f"setting {framesize} ({args.framesize}) on {args.host} and opening {url}")
    set_control(args.host, args.web_port, "framesize", framesize)
    time.sleep(0.3)
    if framesize != FRAMESIZES["qvga"] and not camera_ready(args.host, args.web_port):
        print(
            f"{args.framesize} is not deliverable on this board right now "
            "(the camera errors above QVGA); falling back to qvga. "
            "Try a stronger USB power supply or --framesize qvga.",
            file=sys.stderr,
        )
        set_control(args.host, args.web_port, "framesize", FRAMESIZES["qvga"])
        time.sleep(0.3)


    cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW, args.width, int(args.width * 3 / 4))
    cv2.moveWindow(WINDOW, 80, 60)
    cv2.namedWindow(PANEL, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(PANEL, 480, 300)
    cv2.moveWindow(PANEL, 80 + args.width + 20, 60)
    print("viewer window open - q quit, s snapshot")

    status = get_status(args.host, args.web_port)
    values: dict[str, int] = {}

    def make_callback(var: str, offset: int):
        def on_change(pos: int) -> None:
            values[var] = int(pos) + offset
        return on_change

    for label, var, lo, hi, offset in SLIDERS:
        current = status.get(var)
        if not isinstance(current, int) or not lo + offset <= current <= hi + offset:
            current = lo + offset
        cv2.createTrackbar(label, PANEL, current - offset, hi,
                           make_callback(var, offset))
        values[var] = cv2.getTrackbarPos(label, PANEL) + offset

    sent = dict(values)  # assume the board already matches /status
    cap = None
    frames = 0
    fps = 0.0
    fps_start = time.monotonic()
    snapshot_error = ""
    window_size: tuple[int, int] | None = None
    got_frame = False
    started = time.monotonic()
    fell_back = False

    while True:
        if cap is None:
            cap = cv2.VideoCapture(url)
            if not cap.isOpened():
                cap = None
                print("stream not available, retrying…", file=sys.stderr)
                cv2.waitKey(1000)
                if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
                continue

        ok, frame = cap.read()
        if not ok or frame is None:
            cap.release()
            cap = None
            # If the board cannot deliver the requested resolution (it can
            # brown out above QVGA), drop back to QVGA instead of showing
            # an empty window.
            if not got_frame and not fell_back and time.monotonic() - started > 8:
                print(f"no frames at {args.framesize}; falling back to qvga",
                      file=sys.stderr)
                set_control(args.host, args.web_port, "framesize", FRAMESIZES["qvga"])
                fell_back = True
            time.sleep(0.5)
            continue
        got_frame = True

        frames += 1
        now = time.monotonic()
        if now - fps_start >= 1.0:
            fps = frames / (now - fps_start)
            frames, fps_start = 0, now

        for _label, var, _lo, _hi, _offset in SLIDERS:
            if values[var] != sent[var]:
                set_control(args.host, args.web_port, var, values[var])
                sent[var] = values[var]

        # Upscale small frames so the window stays readable.
        h, w = frame.shape[:2]
        if h < 480:
            scale = 480 / h
            frame = cv2.resize(frame, (int(w * scale), int(h * scale)),
                               interpolation=cv2.INTER_LINEAR)

        # Match the window's aspect to the frame once per resolution change.
        dh, dw = frame.shape[:2]
        if (dw, dh) != window_size:
            window_size = (dw, dh)
            width = min(args.width, dw)
            cv2.resizeWindow(WINDOW, width, int(width * dh / dw))

        cv2.putText(frame, f"{w}x{h}  {fps:4.1f} fps", (8, 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        cv2.putText(frame, "q quit   s snapshot", (8, 48),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
        if snapshot_error:
            cv2.putText(frame, snapshot_error, (8, 72),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)

        cv2.imshow(WINDOW, frame)
        key = cv2.waitKey(1) & 0xFF

        if key in (ord("q"), 27):
            break
        if key == ord("s"):
            Path("snapshots").mkdir(exist_ok=True)
            path = Path("snapshots") / f"snapshot_{datetime.now():%Y%m%d-%H%M%S}.jpg"
            saved = cv2.imwrite(str(path), frame)
            snapshot_error = "" if saved else f"could not save {path}"
            print(f"saved {path}")

        try:
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
        except cv2.error:
            break

    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
