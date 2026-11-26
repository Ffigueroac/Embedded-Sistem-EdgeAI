#include <Arduino.h>
#include "esp_camera.h"
#include <WiFi.h>
#include "esp_http_server.h"
#include <U8g2lib.h>

#define USE_AP 1
const char* ap_ssid = "ESP32CAM";
const char* ap_pass = "12345678";
const char* ssid = "TU_WIFI";
const char* password = "TU_PASSWORD";

// ====== OLED (I2C por software, no usa puertos de hardware) ======
#define OLED_SDA  15
#define OLED_SCL  14
// 0 = controlador SSD1306 (0.96")   1 = SH1106 (muchas de 1.3")
#define OLED_SH1106 0

#if OLED_SH1106
U8G2_SH1106_128X64_NONAME_F_SW_I2C oled(U8G2_R0, /*clock=*/OLED_SCL, /*data=*/OLED_SDA, U8X8_PIN_NONE);
#else
U8G2_SSD1306_128X64_NONAME_F_SW_I2C oled(U8G2_R0, /*clock=*/OLED_SCL, /*data=*/OLED_SDA, U8X8_PIN_NONE);
#endif
bool oledOk = false;

// ====== Servo simulado ======
#define ANG_AMARILLO 20
#define ANG_ROJO     160
#define ANG_ESPERA   90

volatile int dirObj = 0;        // 0 espera, 1 amarillo (izq), 2 rojo (der)
volatile int contador = 0;
int angActual = ANG_ESPERA;
int dirMostrada = -1;
String ipTexto = "";

// ====== Exposicion ======
// 0 = automatica (recomendada para lugares con luz cambiante)
// 1 = fija
#define EXPOSICION_FIJA 0
#define EXPO_VALOR 40      // solo si EXPOSICION_FIJA 1 (0-1200)
#define GANANCIA   0       // solo si EXPOSICION_FIJA 1 (0-30)
#define AE_NIVEL  -2       // solo automatica: -2 a 2 (negativo = imagen mas oscura)
#define BRILLO    -1       // -2 a 2

#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

httpd_handle_t camera_httpd = NULL;
httpd_handle_t stream_httpd = NULL;

int angObjetivo() {
  if (dirObj == 1) return ANG_AMARILLO;
  if (dirObj == 2) return ANG_ROJO;
  return ANG_ESPERA;
}

// ---------- Dibujo ----------
void dibujarOled() {
  if (!oledOk) return;
  int d = dirObj;
  oled.clearBuffer();
  oled.setDrawColor(1);
  oled.setFont(u8g2_font_6x10_tr);

  oled.drawStr(0, 9, "SERVO SIMULADO");
  char ang[12];
  snprintf(ang, sizeof(ang), "%3d deg", angActual);
  oled.drawStr(86, 9, ang);
  oled.drawHLine(0, 12, 128);

  if (d == 1) {            // amarillo -> izquierda
    oled.drawTriangle(6, 32, 34, 17, 34, 47);
    oled.drawBox(34, 25, 40, 14);
    oled.drawStr(80, 30, "AMARILLO");
    oled.drawStr(80, 41, "<-IZQ");
  } else if (d == 2) {     // rojo -> derecha
    oled.drawStr(4, 30, "ROJO");
    oled.drawStr(4, 41, "DER->");
    oled.drawBox(54, 25, 40, 14);
    oled.drawTriangle(94, 17, 94, 47, 122, 32);
  } else {                 // espera
    oled.setFont(u8g2_font_10x20_tr);
    oled.drawStr(14, 38, "EN ESPERA");
  }

  // Barra del "servo"
  oled.drawFrame(0, 50, 128, 12);
  int x = map(angActual, 0, 180, 3, 122);
  oled.drawBox(x - 1, 52, 5, 8);
  oled.sendBuffer();
}

// ---------- Handlers ----------
static esp_err_t capture_handler(httpd_req_t *req) {
  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) { httpd_resp_send_500(req); return ESP_FAIL; }
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  esp_err_t res = httpd_resp_send(req, (const char *)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

// /servo?d=0|1|2
static esp_err_t servo_handler(httpd_req_t *req) {
  char query[32];
  char val[4];
  const char *resp = "ERROR: falta ?d=";
  if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK &&
      httpd_query_key_value(query, "d", val, sizeof(val)) == ESP_OK) {
    int d = atoi(val);
    if (d < 0 || d > 2) d = 0;
    if (d != 0 && d != dirObj) contador = contador + 1;
    dirObj = d;
    Serial.printf("Servo -> %s\n", d == 1 ? "IZQ (amarillo)" : d == 2 ? "DER (rojo)" : "ESPERA");
    resp = d == 1 ? "IZQ" : d == 2 ? "DER" : "ESPERA";
  }
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, resp, HTTPD_RESP_USE_STRLEN);
}

// /expo?ae=-2&br=-1          -> automatica: sesgo y brillo
// /expo?auto=0&v=40&g=0      -> fija: exposicion (0-1200) y ganancia (0-30)
// /expo?auto=1               -> vuelve a automatica
static esp_err_t expo_handler(httpd_req_t *req) {
  char query[64];
  char val[8];
  sensor_t *s = esp_camera_sensor_get();
  if (!s) { httpd_resp_send_500(req); return ESP_FAIL; }

  if (httpd_req_get_url_query_str(req, query, sizeof(query)) == ESP_OK) {
    if (httpd_query_key_value(query, "auto", val, sizeof(val)) == ESP_OK) {
      bool a = (val[0] == '1');
      s->set_exposure_ctrl(s, a ? 1 : 0);
      s->set_gain_ctrl(s, a ? 1 : 0);
    }
    if (httpd_query_key_value(query, "ae", val, sizeof(val)) == ESP_OK)
      s->set_ae_level(s, constrain(atoi(val), -2, 2));
    if (httpd_query_key_value(query, "br", val, sizeof(val)) == ESP_OK)
      s->set_brightness(s, constrain(atoi(val), -2, 2));
    if (httpd_query_key_value(query, "v", val, sizeof(val)) == ESP_OK)
      s->set_aec_value(s, constrain(atoi(val), 0, 1200));
    if (httpd_query_key_value(query, "g", val, sizeof(val)) == ESP_OK)
      s->set_agc_gain(s, constrain(atoi(val), 0, 30));
  }
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_send(req, "OK", HTTPD_RESP_USE_STRLEN);
}

static esp_err_t stream_handler(httpd_req_t *req) {
  esp_err_t res = httpd_resp_set_type(req, "multipart/x-mixed-replace;boundary=frame");
  if (res != ESP_OK) return res;
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  char part_buf[64];
  httpd_resp_send_chunk(req, "--frame\r\n", 9);
  while (true) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (!fb) { res = ESP_FAIL; break; }
    size_t hlen = snprintf(part_buf, sizeof(part_buf),
      "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n", (unsigned)fb->len);
    res = httpd_resp_send_chunk(req, part_buf, hlen);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char *)fb->buf, fb->len);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, "\r\n--frame\r\n", 11);
    esp_camera_fb_return(fb);
    if (res != ESP_OK) break;
  }
  Serial.println("Cliente desconectado del stream");
  return res;
}

static esp_err_t index_handler(httpd_req_t *req) {
  const char *html =
    "<html><head><title>ESP32-CAM</title></head>"
    "<body style='background:#111;color:#eee;text-align:center;font-family:sans-serif'>"
    "<h2>ESP32-CAM</h2><img id='v' style='max-width:95%'>"
    "<script>document.getElementById('v').src="
    "window.location.protocol+'//'+window.location.hostname+':81/stream';</script>"
    "</body></html>";
  httpd_resp_set_type(req, "text/html");
  return httpd_resp_send(req, html, HTTPD_RESP_USE_STRLEN);
}

void startCameraServer() {
  httpd_config_t config = HTTPD_DEFAULT_CONFIG();
  config.server_port = 80;
  config.max_open_sockets = 4;
  config.lru_purge_enable = true;

  httpd_uri_t index_uri   = { .uri = "/",        .method = HTTP_GET, .handler = index_handler,   .user_ctx = NULL };
  httpd_uri_t capture_uri = { .uri = "/capture", .method = HTTP_GET, .handler = capture_handler, .user_ctx = NULL };
  httpd_uri_t servo_uri   = { .uri = "/servo",   .method = HTTP_GET, .handler = servo_handler,   .user_ctx = NULL };
  httpd_uri_t expo_uri    = { .uri = "/expo",    .method = HTTP_GET, .handler = expo_handler,    .user_ctx = NULL };

  if (httpd_start(&camera_httpd, &config) == ESP_OK) {
    httpd_register_uri_handler(camera_httpd, &index_uri);
    httpd_register_uri_handler(camera_httpd, &capture_uri);
    httpd_register_uri_handler(camera_httpd, &servo_uri);
    httpd_register_uri_handler(camera_httpd, &expo_uri);
  }

  config.server_port = 81;
  config.ctrl_port += 1;
  config.max_open_sockets = 3;
  httpd_uri_t stream_uri = { .uri = "/stream", .method = HTTP_GET, .handler = stream_handler, .user_ctx = NULL };
  if (httpd_start(&stream_httpd, &config) == ESP_OK) {
    httpd_register_uri_handler(stream_httpd, &stream_uri);
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setDebugOutput(false);
  delay(1000);

  Serial.printf("PSRAM: %s\n", psramFound() ? "SI" : "NO");

  // ===== 1) CAMARA =====
  camera_config_t config = {};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_QVGA;
  config.jpeg_quality = 12;
  config.fb_count = 2;
  config.fb_location = CAMERA_FB_IN_PSRAM;
  config.grab_mode = CAMERA_GRAB_LATEST;
  if (!psramFound()) {
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
    config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Fallo al iniciar camara: 0x%x\n", err);
    return;
  }

  sensor_t *s = esp_camera_sensor_get();
  if (s) {
    s->set_whitebal(s, 1);
    s->set_awb_gain(s, 1);
#if EXPOSICION_FIJA
    s->set_exposure_ctrl(s, 0);
    s->set_aec_value(s, EXPO_VALOR);
    s->set_gain_ctrl(s, 0);
    s->set_agc_gain(s, GANANCIA);
#else
    s->set_exposure_ctrl(s, 1);               // exposicion automatica
    s->set_aec2(s, 1);                        // algoritmo AEC mejorado
    s->set_ae_level(s, AE_NIVEL);             // sesgo hacia imagen mas oscura
    s->set_gain_ctrl(s, 1);
    s->set_gainceiling(s, GAINCEILING_2X);    // limita la ganancia (menos quemado)
    s->set_brightness(s, BRILLO);
#endif
  }

  // ===== 2) OLED (I2C por software) =====
  oled.begin();
  oledOk = true;      // el modo software no informa si la pantalla responde
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x10_tr);
  oled.drawStr(0, 10, "Iniciando WiFi...");
  oled.sendBuffer();
  Serial.println("OLED iniciada (I2C por software)");

  // ===== 3) WiFi =====
#if USE_AP
  WiFi.mode(WIFI_AP);
  WiFi.softAP(ap_ssid, ap_pass, 1, 0, 4);
  WiFi.setSleep(false);
  delay(500);
  ipTexto = WiFi.softAPIP().toString();
  Serial.printf("Conecta el PC a la red: %s (clave: %s)\n", ap_ssid, ap_pass);
#else
  WiFi.mode(WIFI_STA);
  WiFi.begin(ssid, password);
  WiFi.setSleep(false);
  Serial.print("Conectando al Wi-Fi");
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
    if (millis() - t0 > 20000) { Serial.println("\nNo conecta en 20 s."); return; }
  }
  ipTexto = WiFi.localIP().toString();
#endif

  Serial.println("Pagina: http://" + ipTexto);
  Serial.println("Stream: http://" + ipTexto + ":81/stream");
  Serial.println("Servo:  http://" + ipTexto + "/servo?d=1  (0 espera, 1 amarillo, 2 rojo)");
  Serial.println("Expo:   http://" + ipTexto + "/expo?ae=-2&br=-1");

  startCameraServer();
  Serial.println("Servidor listo.");
  dibujarOled();
}

void loop() {
  // Mueve el "servo" suavemente hacia el angulo objetivo
  int obj = angObjetivo();
  bool cambio = false;
  if (angActual != obj) {
    int paso = 10;
    if (abs(obj - angActual) <= paso) angActual = obj;
    else angActual += (obj > angActual) ? paso : -paso;
    cambio = true;
  }
  if (dirMostrada != dirObj) { dirMostrada = dirObj; cambio = true; }
  if (cambio) dibujarOled();
  delay(30);
}