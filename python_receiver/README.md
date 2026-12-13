# python_receiver

Python tools for the camera on the Seeed XIAO ESP32S3 Sense board. The
firmware they talk to is in [`../CameraWebServer_for_esp-arduino_3.0.x`](../CameraWebServer_for_esp-arduino_3.0.x).

The board runs the CameraWebServer firmware and exposes:

| URL                              | What it is                                   |
| -------------------------------- | -------------------------------------------- |
| `http://192.168.8.114/`          | control page (open in a browser)             |
| `http://192.168.8.114:81/stream` | MJPEG stream (`multipart/x-mixed-replace`)   |
| `http://192.168.8.114/capture`   | single JPEG snapshot                         |

The port 81 detail is the important one — the stream is not on the page URL.

## Viewer with controls

```powershell
python -m pip install -r requirements.txt
python viewer.py
```

One OpenCV window with the live picture and a `camera controls` panel:
brightness, contrast, saturation, exposure, quality and the built-in LED.
Keys: `q` or Esc quits, `s` saves a still to `snapshots/`.

```powershell
python viewer.py --framesize 720p   # default
python viewer.py --framesize qvga
python viewer.py --framesize uxga   # 1600x1200
python viewer.py --host 192.168.8.114 --width 960
```

The camera is asked for 720p at startup. If the board fails to deliver that
size it says so and drops back to QVGA by itself, because on this unit
anything above QVGA currently makes `/capture` return HTTP 500 and kills the
stream (suspected power/heap limit — try another USB port or a powered hub if
you need the larger sizes).

## Headless receiver

```powershell
python stream_receiver.py --duration 10 --save frames   # log frames + fps
python stream_receiver.py --snapshot                    # one JPEG
python stream_receiver.py --save frames --every 10
```

No third-party packages needed for this one. Dropped streams reconnect
automatically unless you pass `--no-reconnect`.
