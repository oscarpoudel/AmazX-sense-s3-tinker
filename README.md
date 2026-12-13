# AmazX Sense S3 Tinker

A tinkering workspace for the [Seeed Studio XIAO ESP32S3 Sense](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/) — a camera web
server firmware for the board, a Python client that views and controls the
stream, and a 3D-printable cover.

## Contents

| Folder | What it is |
| --- | --- |
| `CameraWebServer_for_esp-arduino_3.0.x/` | Firmware: camera web server, MJPEG stream and controls |
| `python_receiver/` | Python viewer with camera controls + headless stream logger |
| `XIAO_sense_s3_frame/` | 3D-printable frame parts |
| &nbsp;&nbsp;`XIAO_ESP32S3_Sense_cover.stl` | printable cover for the board |

## Firmware — camera web server

An Arduino sketch based on Espressif's `CameraWebServer` example, adapted for
the XIAO ESP32S3 Sense. Built for **ESP32 board package 3.0.x** (3.0.7 and
newer are not supported by the original Seeed adaptation), board
**XIAO_ESP32S3** with **PSRAM enabled**.

1. Open `CameraWebServer_for_esp-arduino_3.0.x/CameraWebServer_for_esp-arduino_3.0.x.ino`
   in the Arduino IDE.
2. Set your Wi-Fi credentials at the top of the sketch (`ssid`, `password`).
3. Select the board and enable PSRAM, then flash.
4. The serial monitor prints the IP address; the camera is reachable at that
   address.

Endpoints served by the board:

| URL | What it is |
| --- | --- |
| `http://<ip>/` | control page — what you see in a browser |
| `http://<ip>:81/stream` | MJPEG stream (`multipart/x-mixed-replace`) |
| `http://<ip>/capture` | single JPEG snapshot |
| `http://<ip>/status` | current sensor settings as JSON |
| `http://<ip>/control?var=<name>&val=<n>` | change a sensor setting |

The stream lives on **port 81**, not on the page URL — that is the one detail
worth remembering. Settings accepted by `/control` include `framesize`,
`quality`, `brightness`, `contrast`, `saturation`, `ae_level`, `aec_value`,
`awb`, `hmirror`, `vflip`, `special_effect`, `wb_mode` and `led_intensity`
(the board's built-in LED illuminator, 0–255).

## Python receiver

Tools for viewing and logging the stream from a PC. The viewer needs OpenCV;
the rest is standard library only.

```powershell
cd python_receiver
python -m pip install -r requirements.txt
python viewer.py
```

`viewer.py` opens the live picture plus a `camera controls` window with
trackbars for brightness, contrast, saturation, exposure, quality and the
built-in LED. `q`/Esc quits, `s` saves a still into `snapshots/`.

```powershell
python viewer.py --framesize 720p     # default; also vga, svga, xga, qvga, uxga…
python viewer.py --host 192.168.8.114 --width 960
```

`stream_receiver.py` is the headless variant for logging:

```powershell
python stream_receiver.py --duration 10 --save frames   # save frames + print fps
python stream_receiver.py --save frames --every 10      # every 10th frame
python stream_receiver.py --snapshot                    # one JPEG from /capture
```

Note: the camera on this unit currently delivers QVGA 320×240 reliably;
requesting VGA or larger makes `/capture` return HTTP 500 and drops the
stream (looks like a power/heap limit). The viewer asks for 720p, detects
that and falls back to QVGA by itself. See `python_receiver/README.md` for
details.

## Printed cover

`XIAO_sense_s3_frame/XIAO_ESP32S3_Sense_cover.stl` is a printable cover for
the board, sized for the XIAO ESP32S3 Sense with the camera module attached.

## Adapted from

The firmware in `CameraWebServer_for_esp-arduino_3.0.x/` is not written from
scratch — it comes from these projects, in this order:

1. **[Espressif `CameraWebServer` example](https://github.com/espressif/arduino-esp32/tree/master/libraries/ESP32/examples/Camera/CameraWebServer)**
   (part of `arduino-esp32`) — the original web server, stream handler and
   control endpoint.
2. **[Seeed Studio XIAO ESP32S3 Sense camera](https://github.com/limengdu/SeeedStudio-XIAO-ESP32S3-Sense-camera)**
   — the adaptation of that example to the XIAO ESP32S3 Sense, including the
   ESP-IDF 5 / esp-arduino 3.0.x compatible `app_httpd.cpp` and the camera pin
   map for this board.
3. **[Seeed Studio wiki: XIAO ESP32S3 Sense camera usage](https://wiki.seeedstudio.com/xiao_esp32s3_camera_usage/)**
   — setup and flashing instructions for the example.

The sketch depends on the **[esp32-camera](https://github.com/espressif/esp32-camera)**
component, which provides the sensor drivers and the MJPEG/JPEG handling.

The Python client in `python_receiver/` is written for this workspace; it only
talks to the HTTP endpoints listed above.
