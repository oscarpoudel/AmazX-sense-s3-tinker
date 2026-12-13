#!/usr/bin/env python3
"""Headless receiver for the Seeed XIAO ESP32S3 Sense camera stream.

The CameraWebServer firmware the board is running serves:

    http://<ip>:80/          control page (what you see in a browser)
    http://<ip>:81/stream    the MJPEG stream (multipart/x-mixed-replace)
    http://<ip>/capture      a single JPEG snapshot

For the live picture with camera controls use viewer.py. This script is for
logging: it saves frames, prints fps, and exits on its own.

    python stream_receiver.py --duration 10 --save frames
    python stream_receiver.py --snapshot
    python stream_receiver.py --save frames --every 10
"""

from __future__ import annotations

import argparse
import http.client
import re
import sys
import time
from pathlib import Path

DEFAULT_HOST = "192.168.8.114"
DEFAULT_STREAM_PORT = 81
DEFAULT_WEB_PORT = 80


# --------------------------------------------------------------------------- #
# Reading the multipart stream
# --------------------------------------------------------------------------- #
class BufferedResponse:
    """Small buffered reader on top of an http.client response."""

    def __init__(self, resp: http.client.HTTPResponse, chunk: int = 64 * 1024):
        self.resp = resp
        self.chunk = chunk
        self.buf = bytearray()

    def _fill(self) -> None:
        data = self.resp.read(self.chunk)
        if not data:
            raise ConnectionError("stream closed by the board")
        self.buf += data

    def read_until(self, marker: bytes) -> bytes:
        """Return bytes up to `marker`, consuming it."""
        while True:
            i = self.buf.find(marker)
            if i != -1:
                out = bytes(self.buf[:i])
                del self.buf[: i + len(marker)]
                return out
            self._fill()

    def read_exact(self, n: int) -> bytes:
        while len(self.buf) < n:
            self._fill()
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out


def part_headers(raw: bytes) -> dict[str, str]:
    """Parse the key/value block that precedes each JPEG in the stream."""
    headers: dict[str, str] = {}
    for line in raw.decode("latin-1").replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line or line.startswith("--") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    return headers


def iter_frames(host: str, port: int, path: str = "/stream", timeout: float = 10.0):
    """Yield (jpeg_bytes, headers) for every frame of the MJPEG stream."""
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    conn.request(
        "GET",
        path,
        headers={"User-Agent": "xiaosense-receiver/1.0", "Accept": "*/*"},
    )
    resp = conn.getresponse()
    if resp.status != 200:
        conn.close()
        raise ConnectionError(f"{host}:{port}{path} returned HTTP {resp.status}")

    ctype = resp.getheader("Content-Type", "")
    reader = BufferedResponse(resp)
    try:
        while True:
            # Each part looks like:
            #   \r\n--<boundary>\r\nContent-Type: image/jpeg\r\n
            #   Content-Length: <n>\r\n\r\n<jpeg bytes>
            headers = part_headers(reader.read_until(b"\r\n\r\n"))
            if "content-length" in headers:
                data = reader.read_exact(int(headers["content-length"]))
            else:
                # Fallback for servers that omit Content-Length: scan for the
                # next boundary instead.
                boundary = re.search(r"boundary=(.+)$", ctype)
                marker = b"--" + (boundary.group(1).strip() if boundary else "").encode()
                data = reader.read_until(marker)
                data = data.rsplit(b"\r\n--", 1)[0]
            if data.startswith(b"\xff\xd8"):
                yield data, headers
    finally:
        conn.close()


def jpeg_size(jpeg: bytes) -> tuple[int, int] | None:
    """Read width/height out of the JPEG's start-of-frame marker."""
    i = 2
    while i + 9 < len(jpeg):
        if jpeg[i] != 0xFF:
            i += 1
            continue
        marker = jpeg[i + 1]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCB, 0xCD):
            height = int.from_bytes(jpeg[i + 5 : i + 7], "big")
            width = int.from_bytes(jpeg[i + 7 : i + 9], "big")
            return width, height
        i += 2 + int.from_bytes(jpeg[i + 2 : i + 4], "big")
    return None


# --------------------------------------------------------------------------- #
# Snapshot
# --------------------------------------------------------------------------- #
def snapshot(host: str, port: int, out: Path, timeout: float) -> None:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    conn.request("GET", "/capture", headers={"User-Agent": "xiaosense-receiver/1.0"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    if resp.status != 200 or not data.startswith(b"\xff\xd8"):
        sys.exit(f"snapshot failed: HTTP {resp.status}, {len(data)} bytes")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    size = jpeg_size(data)
    dims = f"{size[0]}x{size[1]}" if size else "unknown size"
    print(f"saved {out}  ({dims}, {len(data) / 1024:.1f} KiB)")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="Receive the camera's MJPEG stream.")
    ap.add_argument("--host", default=DEFAULT_HOST, help=f"board IP (default {DEFAULT_HOST})")
    ap.add_argument("--stream-port", type=int, default=DEFAULT_STREAM_PORT)
    ap.add_argument("--web-port", type=int, default=DEFAULT_WEB_PORT, help="for --snapshot")
    ap.add_argument("--path", default="/stream", help="stream path (default /stream)")
    ap.add_argument("--save", metavar="DIR", help="write frames into DIR")
    ap.add_argument("--every", type=int, default=1, help="save every Nth frame (default 1)")
    ap.add_argument("--duration", type=float, default=0.0, help="stop after N seconds (0 = forever)")
    ap.add_argument("--max-frames", type=int, default=0, help="stop after N frames (0 = no limit)")
    ap.add_argument("--timeout", type=float, default=10.0, help="socket timeout in seconds")
    ap.add_argument("--no-reconnect", action="store_true", help="exit if the stream drops")
    ap.add_argument("--snapshot", nargs="?", const="", metavar="FILE",
                    help="grab one JPEG from /capture and exit (default snapshot.jpg)")
    args = ap.parse_args()

    if args.snapshot is not None:
        snapshot(args.host, args.web_port, Path(args.snapshot or "snapshot.jpg"), args.timeout)
        return

    save_dir = Path(args.save).expanduser() if args.save else None
    if save_dir is not None:
        save_dir.mkdir(parents=True, exist_ok=True)

    started = time.monotonic()
    total = 0
    saved = 0
    window_count = 0
    window_start = time.monotonic()
    last_ts = None
    stream_fps = None

    try:
        while True:
            try:
                for jpeg, headers in iter_frames(args.host, args.stream_port, args.path, args.timeout):
                    total += 1
                    window_count += 1
                    last_ts = headers.get("x-timestamp", last_ts)

                    if save_dir is not None and total % max(1, args.every) == 0:
                        (save_dir / f"frame_{total:06d}.jpg").write_bytes(jpeg)
                        saved += 1

                    now = time.monotonic()
                    if now - window_start >= 1.0:
                        stream_fps = window_count / (now - window_start)
                        size = jpeg_size(jpeg)
                        dims = f"{size[0]}x{size[1]}" if size else "?"
                        ts = f"  board ts {last_ts}" if last_ts else ""
                        print(
                            f"[{now - started:7.1f}s] frame {total:6d}  "
                            f"{stream_fps:5.1f} fps  {dims}  "
                            f"{len(jpeg) / 1024:6.1f} KiB{ts}",
                            flush=True,
                        )
                        window_count = 0
                        window_start = now

                    if args.max_frames and total >= args.max_frames:
                        return
                    if args.duration and now - started >= args.duration:
                        return
            except KeyboardInterrupt:
                return
            except (ConnectionError, OSError, http.client.HTTPException) as exc:
                if args.no_reconnect:
                    raise
                print(f"stream dropped ({exc}); retrying in 2 s", file=sys.stderr)
                time.sleep(2.0)
    finally:
        print(
            f"received {total} frames"
            + (f", saved {saved}" if save_dir is not None else "")
            + (f", last fps {stream_fps:.1f}" if stream_fps else ""),
            file=sys.stderr,
        )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
