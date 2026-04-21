/*
 * Simulador CAN Bus - Arduino Leonardo + Seeed CAN-BUS Shield
 *
 * Envia tramas fijas y con variacion senoidal para testear el software
 * Python (tabs: CAN Sniffer, OBD-II Dashboard, J1939 Agricola).
 *
 * Hardware:
 *   - Arduino Leonardo
 *   - Seeed CAN-BUS Shield v1.1+ (CS pin 9, MCP2515 16MHz)
 *   - Conectar CAN-H y CAN-L al XIAO RA4M1 + CAN Breakout Board
 *
 * Comandos serial (debug):
 *   PAUSE   - Pausa el envio
 *   RESUME  - Reanuda el envio
 *
 * Libreria: mcp_can (Seeed / Cory Fowler)
 */

#include <SPI.h>
#include <mcp_can.h>

// --- Hardware ---
const int SPI_CS_PIN = 9;    // Seeed CAN-BUS Shield v1.1+

MCP_CAN CAN(SPI_CS_PIN);

#define CAN_SPEED   CAN_250KBPS  // J1939 standard
#define CAN_CLOCK   MCP_16MHZ

// --- Estado ---
bool paused = false;
char serialBuf[16];
int serialBufPos = 0;

// --- Timers ---
unsigned long lastOBD = 0;
unsigned long lastJ1939 = 0;
unsigned long lastCustom = 0;

int obdPidIndex = 0;
int j1939PgnIndex = 0;
unsigned long simTime = 0;  // Para generar variaciones

// ============================================================
// Helpers
// ============================================================

// Valor senoidal entre min y max
float sinWave(float minVal, float maxVal, float periodMs, float phaseMs) {
  float t = (float)(millis() + (unsigned long)phaseMs);
  float s = sin(2.0 * 3.14159 * t / periodMs);
  return minVal + (maxVal - minVal) * (s + 1.0) / 2.0;
}

// Construir CAN ID J1939 de 29 bits
unsigned long j1939Id(byte priority, byte dp, byte pf, byte ps, byte sa) {
  return ((unsigned long)(priority & 0x07) << 26) |
         ((unsigned long)(dp & 0x01) << 24) |
         ((unsigned long)pf << 16) |
         ((unsigned long)ps << 8) |
         sa;
}

// ============================================================
// OBD-II Simulation (standard 11-bit frames)
// ============================================================

void sendOBDResponse(byte pid, byte a, byte b) {
  // Formato respuesta OBD: [bytes, 0x41, PID, A, B, 0, 0, 0]
  byte numBytes = (b == 0xFF) ? 3 : 4; // 3 para 1-byte, 4 para 2-byte
  byte data[8] = {numBytes, 0x41, pid, a, b, 0x00, 0x00, 0x00};
  if (b == 0xFF) {
    data[3] = a;
    data[4] = 0x00;
  }
  CAN.sendMsgBuf(0x7E8, 0, 8, data); // Standard frame, ECU response
}

void sendNextOBD() {
  switch (obdPidIndex) {
    case 0: { // 0x05 Coolant Temp: A - 40, rango 60-95 C
      int temp = (int)sinWave(60, 95, 30000, 0);
      sendOBDResponse(0x05, (byte)(temp + 40), 0xFF);
      break;
    }
    case 1: { // 0x0C RPM: (A*256+B)/4, rango 800-4000
      int rpm = (int)sinWave(800, 4000, 15000, 1000);
      unsigned int raw = rpm * 4;
      sendOBDResponse(0x0C, highByte(raw), lowByte(raw));
      break;
    }
    case 2: { // 0x0D Speed: A, rango 0-120 km/h
      int spd = (int)sinWave(0, 120, 20000, 2000);
      sendOBDResponse(0x0D, (byte)spd, 0xFF);
      break;
    }
    case 3: { // 0x0F Intake Air Temp: A - 40, ~28-32 C
      int temp = (int)sinWave(28, 32, 60000, 3000);
      sendOBDResponse(0x0F, (byte)(temp + 40), 0xFF);
      break;
    }
    case 4: { // 0x10 MAF: (A*256+B)/100 g/s, proporcional a RPM (3-30 g/s)
      float maf = sinWave(3.0, 30.0, 15000, 1000);
      unsigned int raw = (unsigned int)(maf * 100);
      sendOBDResponse(0x10, highByte(raw), lowByte(raw));
      break;
    }
    case 5: { // 0x11 Throttle: A*100/255, rango 0-80%
      float throttle = sinWave(0, 80, 10000, 500);
      byte raw = (byte)(throttle * 255.0 / 100.0);
      sendOBDResponse(0x11, raw, 0xFF);
      break;
    }
    case 6: { // 0x2F Fuel Level: A*100/255, baja lentamente 75->60%
      float fuel = 75.0 - (float)(millis() / 1000) * 0.005; // Baja 0.005%/s
      if (fuel < 60) fuel = 60;
      byte raw = (byte)(fuel * 255.0 / 100.0);
      sendOBDResponse(0x2F, raw, 0xFF);
      break;
    }
  }

  obdPidIndex = (obdPidIndex + 1) % 7;
}

// ============================================================
// J1939 Simulation (extended 29-bit frames)
// ============================================================

void sendJ1939Frame(unsigned long canId, byte* data, byte len) {
  CAN.sendMsgBuf(canId, 1, len, data); // 1 = extended frame
}

void sendNextJ1939() {
  byte data[8];

  switch (j1939PgnIndex) {
    case 0: { // PGN 61444 (EEC1) - Motor RPM, Torque
      // PF=0xF0, PS=0x04, SA=0x00, pri=3
      unsigned long id = j1939Id(3, 0, 0xF0, 0x04, 0x00);
      float rpm = sinWave(1800, 2200, 20000, 0);
      unsigned int rpmRaw = (unsigned int)(rpm / 0.125);
      byte torque = (byte)(sinWave(60, 75, 25000, 500) + 125); // val+125
      byte demand = (byte)(sinWave(55, 70, 25000, 200) + 125);
      data[0] = 0x03;               // Torque mode
      data[1] = demand;             // Driver demand
      data[2] = torque;             // Actual torque
      data[3] = lowByte(rpmRaw);   // RPM low
      data[4] = highByte(rpmRaw);  // RPM high
      data[5] = 0x00;               // SA
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 1: { // PGN 61443 (EEC2) - Acelerador, Carga motor
      // PF=0xF0, PS=0x03, SA=0x00, pri=3
      unsigned long id = j1939Id(3, 0, 0xF0, 0x03, 0x00);
      byte accel = (byte)(sinWave(30, 70, 15000, 300) / 0.4);   // val*0.4 %
      byte load = (byte)sinWave(50, 80, 20000, 400);             // val %
      data[0] = 0xFF;
      data[1] = accel;
      data[2] = load;
      data[3] = 0xFF;
      data[4] = 0xFF;
      data[5] = 0xFF;
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 2: { // PGN 65262 (ET1) - Temperaturas motor
      // PF=0xFE, PS=0xEE, SA=0x00, pri=6
      unsigned long id = j1939Id(6, 0, 0xFE, 0xEE, 0x00);
      byte coolant = (byte)(sinWave(80, 85, 60000, 0) + 40);    // A-40
      byte fuel_temp = (byte)(45 + 40);                           // 45 C fijo
      unsigned int oilRaw = (unsigned int)((sinWave(93, 97, 40000, 100) + 273) / 0.03125);
      unsigned int turboRaw = (unsigned int)((65.0 + 273) / 0.03125);
      byte intercooler = (byte)(sinWave(38, 42, 50000, 200) + 40);
      data[0] = coolant;
      data[1] = fuel_temp;
      data[2] = lowByte(oilRaw);
      data[3] = highByte(oilRaw);
      data[4] = lowByte(turboRaw);
      data[5] = highByte(turboRaw);
      data[6] = intercooler;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 3: { // PGN 65263 (EFLP) - Fluidos motor
      // PF=0xFE, PS=0xEF, SA=0x00, pri=6
      unsigned long id = j1939Id(6, 0, 0xFE, 0xEF, 0x00);
      byte fuelPress = (byte)(sinWave(200, 250, 30000, 0) / 4);     // val*4 kPa
      byte crankcasePress = (byte)(2.0 / 0.05);                      // 2 kPa
      byte oilLevel = (byte)(90.0 / 0.4);                            // 90%
      byte oilPress = (byte)(sinWave(350, 400, 25000, 100) / 4);    // val*4 kPa
      unsigned int crankRaw = (unsigned int)(50.0 / 0.0078125);
      byte coolantPress = (byte)(80.0 / 2);                          // val*2 kPa
      byte coolantLevel = (byte)(95.0 / 0.4);
      data[0] = fuelPress;
      data[1] = crankcasePress;
      data[2] = oilLevel;
      data[3] = oilPress;
      data[4] = lowByte(crankRaw);
      data[5] = highByte(crankRaw);
      data[6] = coolantPress;
      data[7] = coolantLevel;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 4: { // PGN 65266 (LFE) - Consumo combustible
      // PF=0xFE, PS=0xF2, SA=0x00, pri=6
      unsigned long id = j1939Id(6, 0, 0xFE, 0xF2, 0x00);
      float fuelRate = sinWave(12, 18, 20000, 0);  // L/h
      unsigned int rateRaw = (unsigned int)(fuelRate / 0.05);
      unsigned int econRaw = (unsigned int)(0.15 / 0.00195312);   // ~0.15 km/L
      unsigned int avgRaw = (unsigned int)(0.14 / 0.00195312);
      data[0] = lowByte(rateRaw);
      data[1] = highByte(rateRaw);
      data[2] = lowByte(econRaw);
      data[3] = highByte(econRaw);
      data[4] = lowByte(avgRaw);
      data[5] = highByte(avgRaw);
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 5: { // PGN 65253 (HOURS) - Horas motor
      // PF=0xFE, PS=0xE5, SA=0x00, pri=6
      unsigned long id = j1939Id(6, 0, 0xFE, 0xE5, 0x00);
      // 4523.5 horas + incremento real
      float hours = 4523.5 + (float)(millis()) / 3600000.0;
      unsigned long hrsRaw = (unsigned long)(hours / 0.05);
      unsigned long revRaw = 185000; // 185 million revolutions / 1000
      data[0] = (byte)(hrsRaw & 0xFF);
      data[1] = (byte)((hrsRaw >> 8) & 0xFF);
      data[2] = (byte)((hrsRaw >> 16) & 0xFF);
      data[3] = (byte)((hrsRaw >> 24) & 0xFF);
      data[4] = (byte)(revRaw & 0xFF);
      data[5] = (byte)((revRaw >> 8) & 0xFF);
      data[6] = (byte)((revRaw >> 16) & 0xFF);
      data[7] = (byte)((revRaw >> 24) & 0xFF);
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 6: { // PGN 65265 (CCVS) - Velocidad vehiculo
      // PF=0xFE, PS=0xF1, SA=0x00, pri=6
      unsigned long id = j1939Id(6, 0, 0xFE, 0xF1, 0x00);
      float speed = sinWave(8, 12, 30000, 0);  // km/h de labrado
      unsigned int spdRaw = (unsigned int)(speed * 256);
      data[0] = 0xFF;
      data[1] = lowByte(spdRaw);
      data[2] = highByte(spdRaw);
      data[3] = 0x00;  // No cruise, no brake
      data[4] = 0xFF;
      data[5] = 0xFF;
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 7: { // PGN 65267 (VP) - Posicion GPS (Uruguay: -34.9, -56.2)
      // PF=0xFE, PS=0xF3, SA=0x1C (SA=28, GPS)
      unsigned long id = j1939Id(6, 0, 0xFE, 0xF3, 0x1C);
      // Lat: (val * 1e-7) - 210 = -34.9 => val = (-34.9 + 210) / 1e-7
      unsigned long latRaw = (unsigned long)((-34.9 + 210.0) * 1e7);
      // Lon: (val * 1e-7) - 210 = -56.2 => val = (-56.2 + 210) / 1e-7
      unsigned long lonRaw = (unsigned long)((-56.2 + 210.0) * 1e7);
      data[0] = (byte)(latRaw & 0xFF);
      data[1] = (byte)((latRaw >> 8) & 0xFF);
      data[2] = (byte)((latRaw >> 16) & 0xFF);
      data[3] = (byte)((latRaw >> 24) & 0xFF);
      data[4] = (byte)(lonRaw & 0xFF);
      data[5] = (byte)((lonRaw >> 8) & 0xFF);
      data[6] = (byte)((lonRaw >> 16) & 0xFF);
      data[7] = (byte)((lonRaw >> 24) & 0xFF);
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 8: { // PGN 65256 (VD) - Direccion/Velocidad GPS
      // PF=0xFE, PS=0xE8, SA=0x1C (GPS)
      unsigned long id = j1939Id(6, 0, 0xFE, 0xE8, 0x1C);
      unsigned int bearRaw = (unsigned int)(180.0 * 128);     // 180 grados
      float navSpeed = sinWave(8, 12, 30000, 0);
      unsigned int navRaw = (unsigned int)(navSpeed * 256);
      unsigned int altRaw = (unsigned int)((35.0 + 2500) / 0.125);  // 35m
      data[0] = lowByte(bearRaw);
      data[1] = highByte(bearRaw);
      data[2] = lowByte(navRaw);
      data[3] = highByte(navRaw);
      data[4] = lowByte(altRaw);
      data[5] = highByte(altRaw);
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 9: { // PGN 65264 (PTO Speed) - RPM PTO
      // PF=0xFE, PS=0xF0, SA=0x00
      unsigned long id = j1939Id(6, 0, 0xFE, 0xF0, 0x00);
      unsigned int frontPto = 0xFFFF;  // No disponible
      unsigned int rearRaw = (unsigned int)(540.0 / 0.125);  // 540 RPM
      data[0] = lowByte(frontPto);
      data[1] = highByte(frontPto);
      data[2] = lowByte(rearRaw);
      data[3] = highByte(rearRaw);
      data[4] = 0xFF;
      data[5] = 0xFF;
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 10: { // PGN 65276 (DD) - Dash Display / Nivel combustible
      // PF=0xFE, PS=0xFC, SA=0x00
      unsigned long id = j1939Id(6, 0, 0xFE, 0xFC, 0x00);
      byte washer = (byte)(80.0 / 0.4);   // 80%
      byte fuelLevel = (byte)(65.0 / 0.4); // 65%
      data[0] = washer;
      data[1] = fuelLevel;
      data[2] = 0xFF;
      data[3] = 0xFF;
      data[4] = 0xFF;
      data[5] = 0xFF;
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 11: { // PGN 65269 (AMB) - Condiciones ambientales
      // PF=0xFE, PS=0xF5, SA=0x00
      unsigned long id = j1939Id(6, 0, 0xFE, 0xF5, 0x00);
      byte baroPress = (byte)(101.0 / 0.5);  // 101 kPa
      unsigned int tempRaw = (unsigned int)((sinWave(20, 24, 120000, 0) + 273) / 0.03125);
      data[0] = baroPress;
      data[1] = 0xFF;
      data[2] = 0xFF;
      data[3] = lowByte(tempRaw);
      data[4] = highByte(tempRaw);
      data[5] = 0xFF;
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 12: { // PGN 65270 (IC1) - Admision/Escape
      // PF=0xFE, PS=0xF6, SA=0x00
      unsigned long id = j1939Id(6, 0, 0xFE, 0xF6, 0x00);
      byte boost = (byte)(sinWave(140, 180, 20000, 0) / 2);  // kPa / 2
      byte intakeTemp = (byte)(sinWave(35, 42, 40000, 0) + 40);
      unsigned int egtRaw = (unsigned int)((sinWave(350, 450, 25000, 0) + 273) / 0.03125);
      data[0] = boost;
      data[1] = 0xFF;
      data[2] = intakeTemp;
      data[3] = 0xFF;
      data[4] = 0xFF;
      data[5] = lowByte(egtRaw);
      data[6] = highByte(egtRaw);
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
    case 13: { // PGN 65098 (ATI) - Temp hidraulico
      // PF=0xFE, PS=0x6A, SA=0x00
      unsigned long id = j1939Id(6, 0, 0xFE, 0x6A, 0x00);
      unsigned int hydRaw = (unsigned int)((sinWave(55, 65, 60000, 0) + 273) / 0.03125);
      data[0] = lowByte(hydRaw);
      data[1] = highByte(hydRaw);
      data[2] = 0xFF;
      data[3] = 0xFF;
      data[4] = 0xFF;
      data[5] = 0xFF;
      data[6] = 0xFF;
      data[7] = 0xFF;
      sendJ1939Frame(id, data, 8);
      break;
    }
  }

  j1939PgnIndex = (j1939PgnIndex + 1) % 14;
}

// ============================================================
// Custom frames (para tab Sniffer)
// ============================================================

void sendCustomFrames() {
  byte data[8];

  // 0x100: Datos pseudo-aleatorios
  for (int i = 0; i < 8; i++) data[i] = (byte)((millis() >> (i * 3)) & 0xFF);
  CAN.sendMsgBuf(0x100, 0, 8, data);

  // 0x200: Contador
  unsigned long cnt = millis() / 500;
  data[0] = (byte)(cnt & 0xFF);
  data[1] = (byte)((cnt >> 8) & 0xFF);
  data[2] = (byte)((cnt >> 16) & 0xFF);
  data[3] = (byte)((cnt >> 24) & 0xFF);
  data[4] = 0; data[5] = 0; data[6] = 0; data[7] = 0;
  CAN.sendMsgBuf(0x200, 0, 8, data);

  // 0x300: Patron fijo
  byte fixed[8] = {0xDE, 0xAD, 0xBE, 0xEF, 0xCA, 0xFE, 0xBA, 0xBE};
  CAN.sendMsgBuf(0x300, 0, 8, fixed);
}

// ============================================================
// Setup & Loop
// ============================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000);

  Serial.println("=== CAN Bus Simulator - Leonardo ===");
  Serial.println("Inicializando MCP2515...");

  byte retries = 0;
  while (CAN.begin(MCP_ANY, CAN_SPEED, CAN_CLOCK) != CAN_OK) {
    retries++;
    if (retries > 10) {
      Serial.println("ERROR: No se pudo inicializar MCP2515");
      while (1) delay(1000);
    }
    delay(200);
  }
  CAN.setMode(MCP_NORMAL);

  Serial.println("MCP2515 OK - 250 kbps");
  Serial.println("Enviando: OBD-II + J1939 + Custom");
  Serial.println("Comandos: PAUSE / RESUME");
  Serial.println("---");
}

void loop() {
  // Comandos serial
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (serialBufPos > 0) {
        serialBuf[serialBufPos] = '\0';
        String cmd = String(serialBuf);
        cmd.trim();
        cmd.toUpperCase();
        if (cmd == "PAUSE") {
          paused = true;
          Serial.println(">> PAUSADO");
        } else if (cmd == "RESUME") {
          paused = false;
          Serial.println(">> REANUDADO");
        }
        serialBufPos = 0;
      }
    } else if (serialBufPos < 15) {
      serialBuf[serialBufPos++] = c;
    }
  }

  if (paused) return;

  unsigned long now = millis();

  // OBD-II responses cada 100ms (1 PID por vez, 7 PIDs = ciclo ~700ms)
  if (now - lastOBD >= 100) {
    sendNextOBD();
    lastOBD = now;
  }

  // J1939 frames cada 100ms (1 PGN por vez, 14 PGNs = ciclo ~1.4s)
  if (now - lastJ1939 >= 100) {
    sendNextJ1939();
    lastJ1939 = now;
  }

  // Custom frames cada 500ms
  if (now - lastCustom >= 500) {
    sendCustomFrames();
    lastCustom = now;
  }
}
