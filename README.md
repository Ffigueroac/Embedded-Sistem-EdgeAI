# Embedded Computer Vision Node (Edge AI) with ESP32-S3 and OV2640

Autonomous node for visual inspection and classification on industrial assembly lines.
It captures images using an OV2640 sensor, runs TinyML (INT8) inference on the
ESP32-S3, and actuates a sorting servomotor in ≤ 200 ms, without relying on
external servers or the cloud.

> **Project Status:** Hardware design complete (schematic and PCB).
> PCB currently in fabrication. Firmware and AI model pending board arrival.

| Component | Status |
|---|---|
| Schematic (Altium) | Complete |
| PCB Layout | Complete, sent for fabrication (Rev 1.0) |
| Firmware | Pending |
| TinyML Model | Pending |

## Block Diagram

```mermaid
flowchart LR
    IN["12 V DC Input<br/>terminal block + fuse"] --> U1["U1 Buck<br/>12 V → 5 V"]
    U1 -->|5 V| U2["U2 Buck<br/>5 V → 3.3 V"]
    U1 -->|5 V| SERVO["J4 Servomotor<br/>MG996R / MG90S"]
    U2 -->|3.3 V| MCU
    U2 -->|3.3 V| CAM
    U2 -->|3.3 V| IMU

    USB["Native USB-C<br/>flashing & console"] <-->|D+ / D-| MCU
    CAM["OV2640 Camera<br/>24-pin FPC"] -->|"8-bit BUS_DVP<br/>PCLK, VSYNC, HREF"| MCU
    MCU -->|"XCLK + SCCB"| CAM
    IMU["IMU LSM6DS3TR-C"] <-->|"I2C 0x6A + INT1"| MCU
    MCU["ESP32-S3-WROOM-1-N8R2<br/>2×LX7, 8 MB Flash, 2 MB PSRAM"] -->|"50 Hz PWM (IO21) + R16"| SERVO
```

## Features

- MCU: ESP32-S3-WROOM-1-N8R2 (dual-core 240 MHz, vector instructions for INT8)
- Camera: 2 MP OV2640 via 24-pin FPC (0.5 mm pitch), parallel DVP bus
- IMU: 6-axis LSM6DS3TR-C over I2C
- Actuator: 5 V servomotor with a 400 µF reservoir capacitor bank
- Power Supply: 12 V DC, cascaded Dual-Buck topology (12→5→3.3 V)
- Programming and debugging via native USB, no external USB-UART bridge required

## Power Budget

| Load | Rail | Inom | Imax |
|---|---|---|---|
| ESP32-S3 | 3.3 V | 150 mA | 500 mA |
| OV2640 Camera | 3.3 V | 80 mA | 150 mA |
| IMU + LED | 3.3 V | 15 mA | 30 mA |
| MG996R Servo | 5.0 V | 300 mA | 1500 mA |

## Schematics and PCB

![Power](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/esquematico_potencia.png)
![Control and Vision](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/esquematico_control.png)
![2D Layout](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/pcb_layout_2d.png)
![3D Render](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/pcb_modelo_3d.png)

## Repository Structure

| Folder | Contents |
|---|---|
| `hardware/altium/` | Altium Designer project (schematics and PCB) |
| `hardware/manufacturing/` | Gerbers, BOM, and Pick & Place files |
| `hardware/outputs/` | Schematics and PCB layout in PDF |
| `firmware/` | ESP32-S3 firmware (pending) |
| `ml/` | Model training and quantization (pending) |
| `docs/` | Application note and images |

## Planned Software Workflow

1. **Training (PC / cloud):** Image capture, data augmentation, and MobileNet-style
   transfer learning in Edge Impulse or Google Colab; rescaling to 96×96 and
   INT8 quantization; export to `model.h`.
2. **On-board:** OV2640 configuration via SCCB, DMA frame capture (`LCD_CAM`),
   inference with TensorFlow Lite Micro, and 50 Hz PWM actuation of the servo if
   the defect probability exceeds the threshold.

## Documentation

The complete application note (design, PDN, layout guidelines, firmware, and
troubleshooting) is available at [`docs/Nota_De_Aplicacion.pdf`](Docs/Nota_De_Aplicacion.pdf).

## Licenses

- Hardware: CERN-OHL-P
- Firmware: MIT
- Documentation: CC BY-SA 4.0

## Author

Francisco Figueroa Cervera, ffigueroac@unal.edu.co, Universidad Nacional de Colombia.
