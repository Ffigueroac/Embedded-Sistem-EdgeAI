import cv2
import csv
import os
import time
import socket
import queue
import threading
import urllib.request
import numpy as np
from collections import deque
from datetime import datetime
from flask import Flask, Response, jsonify, request

# ====== CONFIGURACION ======
IP = "192.168.4.1"
STREAM = f"http://{IP}:81/stream"
AREA_MIN = 800
TIEMPO_ESPERA = 1.0                # segundos sin ver color antes de volver a EN ESPERA
W, H = 640, 480
PUERTO = 5000

NOMBRES = {0: "ESPERA", 1: "AMARILLO", 2: "ROJO"}
ANGULOS = {0: 90, 1: 20, 2: 160}
BGR = {1: (0, 215, 255), 2: (0, 0, 255)}

app = Flask(__name__)
lock = threading.Lock()

cfg = {
    "ymin": 20, "ymax": 35, "ys": 50, "yv": 100,     # amarillo (tus valores calibrados)
    "rmax": 10, "rmin": 170, "rs": 100, "rv": 70,    # rojo (dos rangos: 0-rmax y rmin-179)
    "auto": True,
}
datos = {
    "id": 0, "jpg": None, "mask": None, "conectado": False,
    "dir": 0, "contador": 0, "x": 0, "y": 0, "area": 0, "fps": 0.0,
}
hist = deque(maxlen=150)
eventos = deque(maxlen=8)

# ====== CSV ======
nuevo_csv = not os.path.exists("detecciones.csv")
archivo_csv = open("detecciones.csv", "a", newline="")
escritor = csv.writer(archivo_csv)
if nuevo_csv:
    escritor.writerow(["fecha_hora", "x", "y", "area_px", "color"])

# ====== Comando al ESP32 (cola + reintentos, no bloquea el video) ======
cola_cmd = queue.Queue()

def _worker_cmd():
    while True:
        d = cola_cmd.get()
        while not cola_cmd.empty():      # quedarse solo con la ultima orden
            d = cola_cmd.get_nowait()
        for intento in range(1, 4):
            try:
                r = urllib.request.urlopen(f"http://{IP}/servo?d={d}", timeout=3.0)
                print(f"Servo -> {NOMBRES[d]}: ESP32 respondio {r.read().decode()}")
                break
            except Exception as e:
                print(f"Servo intento {intento}/3 fallo: {e}")
                time.sleep(0.3)

threading.Thread(target=_worker_cmd, daemon=True).start()

def set_dir(d):
    with lock:
        datos["dir"] = d
    cola_cmd.put(d)

# ====== Deteccion ======
def mejor_contorno(mascara):
    cs, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cs:
        return 0, None
    c = max(cs, key=cv2.contourArea)
    return int(cv2.contourArea(c)), c

def limpiar(m):
    m = cv2.erode(m, None, iterations=2)
    return cv2.dilate(m, None, iterations=2)

def trabajador():
    cap = None
    t_prev = time.time()
    fps = 0.0
    ultimo_visto = 0.0
    estela = deque(maxlen=40)

    while True:
        if cap is None:
            cap = cv2.VideoCapture(STREAM)
            if not cap.isOpened():
                datos["conectado"] = False
                cap.release()
                cap = None
                time.sleep(2)
                continue
        ret, f = cap.read()
        if not ret:
            datos["conectado"] = False
            cap.release()
            cap = None
            time.sleep(1)
            continue
        datos["conectado"] = True

        frame = cv2.resize(f, (W, H))
        hsv = cv2.cvtColor(cv2.GaussianBlur(frame, (7, 7), 0), cv2.COLOR_BGR2HSV)

        # Amarillo
        m_am = cv2.inRange(hsv, np.array([cfg["ymin"], cfg["ys"], cfg["yv"]]),
                                np.array([cfg["ymax"], 255, 255]))
        # Rojo: dos rangos (inicio y final del circulo de matiz)
        m_r1 = cv2.inRange(hsv, np.array([0, cfg["rs"], cfg["rv"]]),
                                np.array([cfg["rmax"], 255, 255]))
        m_r2 = cv2.inRange(hsv, np.array([cfg["rmin"], cfg["rs"], cfg["rv"]]),
                                np.array([179, 255, 255]))
        m_ro = cv2.bitwise_or(m_r1, m_r2)

        m_am, m_ro = limpiar(m_am), limpiar(m_ro)
        a_am, c_am = mejor_contorno(m_am)
        a_ro, c_ro = mejor_contorno(m_ro)

        # Gana el color con mayor area (si supera el minimo)
        objetivo, area, cont = 0, 0, None
        if a_am > AREA_MIN and a_am >= a_ro:
            objetivo, area, cont = 1, a_am, c_am
        elif a_ro > AREA_MIN:
            objetivo, area, cont = 2, a_ro, c_ro

        cx = cy = 0
        if objetivo:
            x, y, w, h = cv2.boundingRect(cont)
            cx, cy = x + w // 2, y + h // 2
            col = BGR[objetivo]
            cv2.rectangle(frame, (x, y), (x + w, y + h), col, 2)
            cv2.drawMarker(frame, (cx, cy), col, cv2.MARKER_CROSS, 20, 2)
            cv2.putText(frame, NOMBRES[objetivo], (x, max(y - 8, 15)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2, cv2.LINE_AA)
        estela.append((cx, cy) if objetivo else None)
        pts = list(estela)
        for i in range(1, len(pts)):
            if pts[i] is not None and pts[i - 1] is not None:
                cv2.line(frame, pts[i - 1], pts[i], (255, 255, 255),
                         max(1, int(i / len(pts) * 4)), cv2.LINE_AA)

        ahora = time.time()
        actual = datos["dir"]
        if cfg["auto"]:
            if objetivo:
                ultimo_visto = ahora
                if objetivo != actual:
                    set_dir(objetivo)
                    datos["contador"] += 1
                    hora = datetime.now()
                    escritor.writerow([hora.strftime("%Y-%m-%d %H:%M:%S"), cx, cy, area,
                                       NOMBRES[objetivo]])
                    archivo_csv.flush()
                    eventos.appendleft(f'{hora.strftime("%H:%M:%S")}  {NOMBRES[objetivo]}  ({cx},{cy})  {area}px')
            elif actual != 0 and ahora - ultimo_visto > TIEMPO_ESPERA:
                set_dir(0)

        dt = ahora - t_prev
        t_prev = ahora
        if dt > 0:
            fps = 0.9 * fps + 0.1 * (1.0 / dt)

        mascara = cv2.bitwise_or(m_am, m_ro)
        ok1, b1 = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        ok2, b2 = cv2.imencode(".jpg", mascara, [cv2.IMWRITE_JPEG_QUALITY, 70])
        with lock:
            if ok1: datos["jpg"] = b1.tobytes()
            if ok2: datos["mask"] = b2.tobytes()
            datos["id"] += 1
            datos["x"], datos["y"] = cx * 100 // W, cy * 100 // H
            datos["area"] = area
            datos["fps"] = fps
            hist.append(area)

threading.Thread(target=trabajador, daemon=True).start()

# ====== Rutas ======
def generar(clave):
    ultimo = -1
    while True:
        with lock:
            fid, jpg = datos["id"], datos[clave]
        if jpg is None or fid == ultimo:
            time.sleep(0.02)
            continue
        ultimo = fid
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"

@app.route("/video")
def video():
    return Response(generar("jpg"), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/mascara")
def mascara_feed():
    return Response(generar("mask"), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/api/estado")
def api_estado():
    with lock:
        d = {k: v for k, v in datos.items() if k not in ("jpg", "mask", "id")}
        d["hist"] = list(hist)
        d["eventos"] = list(eventos)
    d["nombre"] = NOMBRES[d["dir"]]
    d["angulo"] = ANGULOS[d["dir"]]
    d["cfg"] = dict(cfg)
    d["area_min"] = AREA_MIN
    d["hora"] = datetime.now().strftime("%H:%M:%S")
    return jsonify(d)

@app.route("/api/hsv")
def api_hsv():
    k, v = request.args.get("k"), request.args.get("v", type=int)
    if k in cfg and k != "auto" and v is not None:
        cfg[k] = v
    return "OK"

@app.route("/api/dir")
def api_dir():
    cfg["auto"] = False            # al forzar manualmente se pasa a modo manual
    d = request.args.get("d", 0, type=int)
    set_dir(d if d in (0, 1, 2) else 0)
    return "OK"

@app.route("/api/modo")
def api_modo():
    cfg["auto"] = request.args.get("auto", "1") == "1"
    return "OK"

@app.route("/api/reiniciar")
def api_reiniciar():
    with lock:
        datos["contador"] = 0
    eventos.clear()
    return "OK"

PAGINA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>ESP32-CAM Panel</title>
<style>
:root{--bg:#121212;--card:#1e1e1e;--tx:#ececec;--mut:#8a8a8a;--ok:#78c85a;--bad:#f05050;--y:#ffd700}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font-family:system-ui,Segoe UI,sans-serif;padding:16px}
header{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}
h1{margin:0;font-size:20px;color:var(--y)} h1 small{color:var(--mut);font-weight:400;font-size:13px;margin-left:8px}
.pill{padding:4px 12px;border-radius:99px;font-size:13px;background:#2a2a2a}
.main{display:grid;grid-template-columns:2fr 1fr;gap:14px}
@media(max-width:820px){.main{grid-template-columns:1fr}}
.card{background:var(--card);border-radius:12px;padding:14px}
.card h3{margin:0 0 8px;font-size:12px;color:var(--mut);font-weight:500;letter-spacing:.05em;text-transform:uppercase}
.video{width:100%;border-radius:8px;display:block;border:3px solid var(--ok)}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.stat{background:#262626;border-radius:10px;padding:10px 12px}
.stat span{display:block;font-size:11px;color:var(--mut)} .stat b{font-size:20px}
.full{grid-column:1/3}
.ok{color:var(--ok)} .bad{color:var(--bad)} .y{color:var(--y)}
button{background:#2d2d2d;color:var(--tx);border:0;border-radius:8px;padding:9px 14px;font-size:14px;cursor:pointer;margin:3px 3px 0 0}
button:hover{background:#3a3a3a} button.on{background:var(--y);color:#000}
label{display:flex;justify-content:space-between;font-size:13px;color:var(--mut);margin-top:8px}
input[type=range]{width:100%;accent-color:var(--y)}
canvas{width:100%;height:150px;background:#181818;border-radius:8px;display:block}
ul{list-style:none;margin:0;padding:0;font-family:Consolas,monospace;font-size:13px;color:#bbb}
li{padding:4px 0;border-bottom:1px solid #2a2a2a}
img.mask{width:100%;border-radius:8px;display:block}
.col{display:flex;flex-direction:column;gap:14px}
h4{margin:12px 0 0;font-size:13px}
#servo{width:100%;height:110px;background:#181818;border-radius:8px;display:block}
</style></head><body>
<header><h1>ESP32-CAM<small>Amarillo &larr; | &rarr; Rojo</small></h1>
<span class="pill" id="conn">Conectando...</span></header>
<div class="main">
 <div class="col">
  <div class="card"><h3>Video en vivo</h3><img id="vid" class="video" src="/video"></div>
  <div class="card"><h3>Area del objeto (ultimos segundos)</h3><canvas id="graf" width="800" height="300"></canvas></div>
 </div>
 <div class="col">
  <div class="card"><h3>Servo simulado (igual que la OLED)</h3>
   <canvas id="servo" width="400" height="220"></canvas></div>
  <div class="card"><div class="stats">
   <div class="stat full"><span>ESTADO</span><b id="estado">--</b></div>
   <div class="stat"><span>ANGULO</span><b id="ang">--</b></div>
   <div class="stat"><span>CAMBIOS</span><b id="cont">0</b></div>
   <div class="stat"><span>POSICION (%)</span><b id="pos">--</b></div>
   <div class="stat"><span>AREA (px)</span><b id="area">--</b></div>
   <div class="stat"><span>FPS</span><b id="fps">0</b></div>
   <div class="stat"><span>HORA</span><b id="hora">--</b></div>
  </div></div>
  <div class="card"><h3>Control</h3>
   <button id="bauto" onclick="modo()">Modo auto</button>
   <button onclick="dir(1)">&larr; Amarillo</button>
   <button onclick="dir(2)">Rojo &rarr;</button>
   <button onclick="dir(0)">Espera</button>
   <button onclick="fetch('/api/reiniciar')">Reiniciar contador</button>
  </div>
  <div class="card"><h3>Calibracion HSV</h3><div id="sliders"></div></div>
  <div class="card"><h3>Mascara (amarillo + rojo)</h3><img class="mask" src="/mascara"></div>
  <div class="card"><h3>Ultimas detecciones</h3><ul id="ev"></ul></div>
 </div>
</div>
<script>
const $=id=>document.getElementById(id);
let slidersListos=false, auto=true;
function dir(d){fetch('/api/dir?d='+d)}
function modo(){fetch('/api/modo?auto='+(auto?0:1))}
function crearSliders(cfg){
  const grupos=[['Amarillo',[['ymin','H min',179],['ymax','H max',179],['ys','S min',255],['yv','V min',255]]],
                ['Rojo (0-H max y H min-179)',[['rmax','H max (bajo)',60],['rmin','H min (alto)',179],['rs','S min',255],['rv','V min',255]]]];
  $('sliders').innerHTML=grupos.map(([t,defs])=>'<h4>'+t+'</h4>'+defs.map(([k,n,m])=>
   `<label>${n}<span id="v_${k}">${cfg[k]}</span></label>
    <input type="range" min="0" max="${m}" value="${cfg[k]}"
     oninput="$('v_${k}').textContent=this.value;fetch('/api/hsv?k=${k}&v='+this.value)">`).join('')).join('');
  slidersListos=true;
}
function dibujarServo(d,ang){
  const c=$('servo'),g=c.getContext('2d'),W=c.width,H=c.height;
  g.clearRect(0,0,W,H);
  const col=d==1?'#ffd700':d==2?'#f05050':'#8a8a8a';
  g.fillStyle=col;g.strokeStyle=col;g.lineWidth=3;
  g.font='bold 22px system-ui';g.textAlign='center';
  if(d==1){g.beginPath();g.moveTo(40,90);g.lineTo(100,45);g.lineTo(100,135);g.closePath();g.fill();g.fillRect(100,72,110,36);g.fillText('AMARILLO',300,95)}
  else if(d==2){g.fillText('ROJO',100,95);g.fillRect(190,72,110,36);g.beginPath();g.moveTo(300,45);g.lineTo(300,135);g.lineTo(360,90);g.closePath();g.fill()}
  else{g.font='bold 34px system-ui';g.fillText('EN ESPERA',W/2,100)}
  g.strokeStyle='#555';g.lineWidth=2;g.strokeRect(10,170,W-20,30);
  const x=10+(ang/180)*(W-20);g.fillStyle=col;g.fillRect(x-6,174,12,22);
}
function dibujar(h,umbral){
  const c=$('graf'),g=c.getContext('2d'),W=c.width,H=c.height;
  g.clearRect(0,0,W,H);
  const max=Math.max(5000,...h,umbral*2);
  g.strokeStyle='#ff5050';g.setLineDash([6,6]);g.beginPath();
  const yu=H-(umbral/max)*H;g.moveTo(0,yu);g.lineTo(W,yu);g.stroke();g.setLineDash([]);
  if(h.length<2)return;
  g.beginPath();
  h.forEach((v,i)=>{const x=i/(h.length-1)*W,y=H-(v/max)*(H-6)-3;i?g.lineTo(x,y):g.moveTo(x,y)});
  g.strokeStyle='#ffd700';g.lineWidth=2;g.stroke();
  g.lineTo(W,H);g.lineTo(0,H);g.closePath();g.fillStyle='rgba(255,215,0,.15)';g.fill();
}
async function tick(){
  try{
    const d=await (await fetch('/api/estado')).json();
    if(!slidersListos)crearSliders(d.cfg);
    auto=d.cfg.auto;
    $('conn').textContent=d.conectado?'ESP32 conectada':'Sin video';
    $('conn').style.color=d.conectado?'#78c85a':'#f05050';
    const txt=d.dir==1?'AMARILLO  \\u2190 izquierda':d.dir==2?'ROJO  derecha \\u2192':'EN ESPERA';
    $('estado').textContent=txt;
    $('estado').className=d.dir==1?'y':d.dir==2?'bad':'';
    $('vid').style.borderColor=d.dir==1?'#ffd700':d.dir==2?'#f05050':'#78c85a';
    $('ang').textContent=d.angulo+'\\u00b0';
    $('cont').textContent=d.contador;
    $('pos').textContent=d.area?d.x+', '+d.y:'--';
    $('area').textContent=d.area||'--';
    $('fps').textContent=d.fps.toFixed(0);
    $('hora').textContent=d.hora;
    $('bauto').textContent='Modo '+(auto?'AUTO':'MANUAL');
    $('bauto').className=auto?'on':'';
    $('ev').innerHTML=d.eventos.map(e=>'<li>'+e+'</li>').join('')||'<li>Sin detecciones</li>';
    dibujar(d.hist,d.area_min);
    dibujarServo(d.dir,d.angulo);
  }catch(e){$('conn').textContent='Servidor caido';$('conn').style.color='#f05050'}
}
setInterval(tick,300);tick();
</script></body></html>"""

@app.route("/")
def index():
    return PAGINA

def ip_local():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((IP, 80))
        return s.getsockname()[0]
    except Exception:
        return "IP_DE_TU_PC"

if __name__ == "__main__":
    print(f"\nPanel en este PC:    http://localhost:{PUERTO}")
    print(f"Panel en el celular: http://{ip_local()}:{PUERTO}\n")
    try:
        app.run(host="0.0.0.0", port=PUERTO, threaded=True, debug=False)
    finally:
        try:
            urllib.request.urlopen(f"http://{IP}/servo?d=0", timeout=1.0)
        except Exception:
            pass
        archivo_csv.close()