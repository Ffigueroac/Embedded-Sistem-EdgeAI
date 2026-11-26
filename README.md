# Nodo de Visión Artificial Embebido (Edge AI) con ESP32-S3 y OV2640

Nodo autónomo para inspección visual y clasificación en línea industrial.
Captura imágenes con un sensor OV2640, ejecuta inferencia TinyML (INT8) en el
ESP32-S3 y acciona un servomotor de descarte en ≤ 200 ms, sin depender de
servidores ni de la nube.

> **Estado del proyecto:** diseño de hardware completo (esquemático y PCB).
> PCB en fabricación. Firmware y modelo de IA pendientes de la llegada de la placa.

| Componente | Estado |
|---|---|
| Esquemático (Altium) | Completo |
| Layout PCB | Completo, enviado a fabricar (Rev 1.0) |
| Firmware | Pendiente |
| Modelo TinyML | Pendiente |

## Diagrama de bloques

```mermaid
flowchart LR
    IN["Entrada 12 V DC<br/>bornera + fusible"] --> U1["U1 Buck<br/>12 V → 5 V"]
    U1 -->|5 V| U2["U2 Buck<br/>5 V → 3,3 V"]
    U1 -->|5 V| SERVO["J4 Servomotor<br/>MG996R / MG90S"]
    U2 -->|3,3 V| MCU
    U2 -->|3,3 V| CAM
    U2 -->|3,3 V| IMU

    USB["USB-C nativo<br/>programación y consola"] <-->|D+ / D-| MCU
    CAM["Cámara OV2640<br/>FPC 24 pines"] -->|"BUS_DVP 8 bits<br/>PCLK, VSYNC, HREF"| MCU
    MCU -->|"XCLK + SCCB"| CAM
    IMU["IMU LSM6DS3TR-C"] <-->|"I2C 0x6A + INT1"| MCU
    MCU["ESP32-S3-WROOM-1-N8R2<br/>2×LX7, 8 MB Flash, 2 MB PSRAM"] -->|"PWM 50 Hz (IO21) + R16"| SERVO
```

## Características

- MCU: ESP32-S3-WROOM-1-N8R2 (dual-core 240 MHz, instrucciones vectoriales para INT8)
- Cámara: OV2640 2 MP por FPC de 24 pines (paso 0,5 mm), bus paralelo DVP
- IMU: LSM6DS3TR-C de 6 ejes por I2C
- Actuador: servomotor de 5 V con banco de reserva de 400 µF
- Alimentación: 12 V DC, topología Dual-Buck en cascada (12→5→3,3 V)
- Programación y depuración por USB nativo, sin puente USB-UART externo

## Presupuesto de potencia

| Carga | Riel | Inom | Imax |
|---|---|---|---|
| ESP32-S3 | 3,3 V | 150 mA | 500 mA |
| Cámara OV2640 | 3,3 V | 80 mA | 150 mA |
| IMU + LED | 3,3 V | 15 mA | 30 mA |
| Servo MG996R | 5,0 V | 300 mA | 1500 mA |

## Esquemáticos y PCB

![Potencia](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/esquematico_potencia.png)
![Control y visión](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/esquematico_control.png)
![Layout 2D](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/pcb_layout_2d.png)
![Render 3D](https://github.com/Ffigueroac/Embedded-Sistem-EdgeAI/blob/main/Docs/pcb_modelo_3d.png)

## Estructura del repositorio

| Carpeta | Contenido |
|---|---|
| `hardware/altium/` | Proyecto de Altium Designer (esquemáticos y PCB) |
| `hardware/manufacturing/` | Gerbers, BOM y pick and place |
| `hardware/outputs/` | Esquemáticos y layout en PDF |
| `firmware/` | Firmware del ESP32-S3 (pendiente) |
| `ml/` | Entrenamiento y cuantización del modelo (pendiente) |
| `docs/` | Nota de aplicación e imágenes |

## Flujo de software previsto

1. **Entrenamiento (PC / nube):** captura de imágenes, data augmentation y transfer
   learning tipo MobileNet en Edge Impulse o Colab; reescalado a 96×96 y
   cuantización INT8; exportación a `model.h`.
2. **En la placa:** configuración del OV2640 por SCCB, captura por DMA (LCD_CAM),
   inferencia con TensorFlow Lite Micro y PWM de 50 Hz al servo si la probabilidad
   de defecto supera el umbral.

## Documentación

La nota de aplicación completa (diseño, PDN, reglas de layout, firmware y
diagnóstico de fallos) está en [`docs/Nota_De_Aplicacion.pdf`](docs/Nota_De_Aplicacion.pdf).

## Licencias

- Hardware: CERN-OHL-P
- Firmware: MIT
- Documentación: CC BY-SA 4.0

## Autor

Francisco Figueroa Cervera, ffigueroac@unal.edu.co , Universidad Nacional De Colombia.
