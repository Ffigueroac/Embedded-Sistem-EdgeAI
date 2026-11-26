# Proof of Concept (PoC) — ESP32-CAM + OLED + Flask/OpenCV Vision Panel

This folder contains the firmware, host computer vision script, and experimental validation for the initial Proof of Concept (PoC). The PoC validates optical acquisition (`OV2640`), real-time color classification (`Yellow` vs. `Red`), closed-loop actuation signaling, and local telemetry prior to the arrival of the custom `ESP32-S3` PCB (`Rev 1.0`).

---

## System Architecture

```mermaid
flowchart LR
    CAM["ESP32-CAM (OV2640)<br/>QVGA JPEG + PSRAM"] -->|":81/stream (MJPEG)"| PY["PC Host Script (Python)<br/>OpenCV HSV + Flask :5000"]
    PY -->|"HTTP GET /servo?d=0|1|2"| CAM
    CAM -->|"Software I2C<br/>SDA=15, SCL=14"| OLED["OLED 128×64 (SSD1306/SH1106)<br/>Simulated Servo Angle & Direction"]
    PY -->|"Web Dashboard :5000"| UI["Browser HMI (PC / Mobile)<br/>Live Video, HSV Sliders, CSV Log"]
    PY -->|"Append Events"| CSV["detecciones.csv"]
```

### 1. Edge Firmware (`firmware-esp32cam/`)
* **Platform & Build:** PlatformIO (`espressif32`, `board = esp32cam`, Arduino framework) with PSRAM enabled (`-DBOARD_HAS_PSRAM`, `-mfix-esp32-psram-cache-issue`).
* **Optical Acquisition:** `OV2640` configured in `PIXFORMAT_JPEG` (`FRAMESIZE_QVGA`, quality `12`, double framebuffer in PSRAM with `CAMERA_GRAB_LATEST`) and automatic exposure/gain control (`AEC2`, `AE_NIVEL = -2`, `GAINCEILING_2X`).
* **Wi-Fi & HTTP API:** Operates in Access Point mode (`SSID: ESP32CAM`, `Pass: 12345678`, IP `192.168.4.1`) with Wi-Fi sleep disabled:
  * **Port `80`:** `/` (minimal stream viewer), `/capture` (single JPEG frame), `/servo?d=0|1|2` (updates target state: `0 = IDLE/90°`, `1 = YELLOW/20°`, `2 = RED/160°`), `/expo` (runtime exposure/brightness adjustment).
  * **Port `81`:** `/stream` (`multipart/x-mixed-replace` MJPEG live stream).
* **Local Display (`OLED`):** Driven via `U8g2lib` software I2C (`OLED_SDA = GPIO 15`, `OLED_SCL = GPIO 14`), smoothly interpolating and rendering the simulated servo angle (`0°–180°`), directional arrows (`<-IZQ` / `DER->`), and a live position bar.

### 2. Host Computer Vision & Web Panel (`pc-vision-script/`)
* **Color Detection (`OpenCV`):** Captures the MJPEG stream (`http://192.168.4.1:81/stream`), resizes frames to `640×480`, applies Gaussian blur (`7×7`), converts to `HSV`, and segments two target classes (`Yellow` and dual-range `Red`) using morphological erosion/dilation (`2` iterations) and contour area filtering (`AREA_MIN = 800 px`).
* **Non-Blocking Actuation Queue:** Sends HTTP commands (`/servo?d=0|1|2`) to the ESP32-CAM via a dedicated background worker thread with automatic retries (`3×`) so network latency never blocks video processing. Automatically returns to `ESPERA (90°)` after `TIEMPO_ESPERA = 1.0 s` without detection.
* **Web HMI (`Flask` on Port `5000`):** Serves a responsive real-time dashboard (`http://localhost:5000` or via LAN IP on mobile) featuring:
  * Live annotated video feed (`/video`) with bounding boxes, centroids, and motion trails, plus the binary HSV mask (`/mascara`).
  * Synchronized HTML5 Canvas animation mirroring the OLED simulated servo graphic.
  * Real-time HSV calibration sliders (`/api/hsv`), manual/auto mode switching (`/api/modo`, `/api/dir`), area history plot, and detection logs persisted to `detecciones.csv`.

---

## Hardware Wiring (PoC)

| Peripheral / Interface | Signal | ESP32-CAM Pin | Notes |
| :--- | :--- | :--- | :--- |
| **OLED Display (0.96" / 1.3")** | `SDA` | `GPIO 15` | Software I2C (`U8g2lib`) |
| **OLED Display (0.96" / 1.3")** | `SCL` | `GPIO 14` | Software I2C (`U8g2lib`) |
| **OLED Display (0.96" / 1.3")** | `VCC / GND` | `3.3V / GND` | Common ground |
| **USB-UART Programmer** | `U0T / U0R` | `GPIO 1 (TX) / GPIO 3 (RX)` | `115200 bps` monitor, `460800 bps` upload (`IO0 -> GND` to flash) |
| **OV2640 Camera (On-board)** | `D0–D7, XCLK, PCLK, VSYNC, HREF, SIOD, SIOC` | `GPIO 5,18,19,21,36,39,34,35, 0, 22, 25, 23, 26, 27` | `PWDN = GPIO 32`, `XCLK = 20 MHz` |

---

## How to Run the PoC

1. **Flash the ESP32-CAM:**
   * Open `poc/firmware-esp32cam/` in **VS Code + PlatformIO**.
   * Bridge `IO0` to `GND`, upload the firmware (`pio run --target upload`), disconnect `IO0`, and press `RST`.
2. **Connect the PC to the ESP32-CAM Wi-Fi:**
   * Connect to the `ESP32CAM` Wi-Fi network (password: `12345678`). The ESP32-CAM takes IP `192.168.4.1`.
3. **Start the Python Vision & Web Server:**
   ```bash
   cd poc/pc-vision-script
   pip install -r requirements.txt
   python run_vision.py
   ```
4. **Open the Control Panel:**
   * Navigate to `http://localhost:5000` in your browser to view the live feed, tune HSV thresholds, and test automatic or manual sorting states.

---

## Migration from PoC to Custom PCB (`Rev 1.0`)

| Aspect | Proof of Concept (`poc/`) | Final Custom PCB (`hardware/` & `firmware/`) |
| :--- | :--- | :--- |
| **Compute & AI** | `ESP32-CAM` streams MJPEG over Wi-Fi to a PC running OpenCV HSV segmentation | Standalone `ESP32-S3-WROOM-1-N8R2` running quantized `INT8` TinyML locally (`≤ 200 ms`, no PC needed) |
| **Actuator** | Simulated servo angle on `128×64` OLED display | Physical `5 V` servomotor (`MG996R`/`MG90S`) driven by `50 Hz` PWM (`IO21` + `R16 = 100 Ω`) with `400 µF` reservoir bank |
| **Sensors** | `OV2640` camera only | `OV2640` via 24-pin FPC (`BUS_DVP`) + 6-axis `LSM6DS3TR-C` IMU over I2C (`0x6A`) |
| **Power & USB** | External 5 V supply + external USB-UART adapter | Integrated `12 V → 5 V → 3.3 V` Dual-Buck cascade + native USB-C (`IO19`/`IO20`) |
