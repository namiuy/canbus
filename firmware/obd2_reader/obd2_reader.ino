/*
 * CAN Bus Sniffer + OBD-II + J1939 Reader
 * Seeed Studio XIAO RA4M1 + CAN Bus Breakout Board (MCP2515 + SN65HVD230)
 *
 * Modos:
 *   SNIFFER (default) - Captura todo el trafico CAN y lo envia por serial
 *   OBD    - Captura + requests OBD-II activos (11-bit, standard frames)
 *   J1939  - Captura + decodifica PGN de frames extended (29-bit, 250kbps)
 *
 * Comandos serial (desde Python):
 *   MODE:SNIFFER\n   - Solo captura pasiva
 *   MODE:OBD\n       - Captura + requests OBD-II activos
 *   MODE:J1939\n     - Captura + extrae PGN/SA de frames extended
 *   SEND:ID:LEN:HH HH HH...\n  - Enviar mensaje CAN custom
 *   SPEED:125\n      - Cambiar velocidad CAN (125, 250, 500)
 *
 * Protocolo serial (hacia Python):
 *   CAN:ID_HEX:LEN:HH HH HH HH HH HH HH HH\n  - Mensaje CAN raw
 *   OBD:PID_HEX:VALOR\n                           - PID OBD-II decodificado
 *   J19:PGN_DEC:SA_DEC:LEN:HH HH HH...\n         - Frame J1939 con PGN y Source Address
 *   STS:mensaje\n                                  - Estado
 *   ERR:mensaje\n                                  - Error
 *
 * Libreria: Arduino_CAN_BUS_MCP2515 (Seeed/limengdu)
 * https://github.com/limengdu/Arduino_CAN_BUS_MCP2515
 */

#include <SPI.h>
#include <mcp_can.h>

// --- Configuracion Hardware ---
const int SPI_CS_PIN = D7;

MCP_CAN CAN(SPI_CS_PIN);

// --- Configuracion CAN ---
byte canSpeedSetting = CAN_250KBPS;  // J1939 default: 250kbps
#define CAN_CLOCK MCP_16MHZ

// --- OBD-II ---
#define OBD_REQUEST_ID    0x7DF
#define OBD_RESPONSE_MIN  0x7E8
#define OBD_RESPONSE_MAX  0x7EF
#define PID_REQUEST_INTERVAL  150
#define OBD_TIMEOUT           100

const byte pidList[] = {
  0x05, 0x0C, 0x0D, 0x0F, 0x10, 0x11, 0x2F
};
const int NUM_PIDS = sizeof(pidList) / sizeof(pidList[0]);

// --- Estado ---
enum Mode { MODE_SNIFFER, MODE_OBD, MODE_J1939 };
Mode currentMode = MODE_SNIFFER;

int currentPidIndex = 0;
unsigned long lastRequestTime = 0;
bool waitingResponse = false;
byte currentRequestPid = 0;

char serialBuf[64];
int serialBufPos = 0;

void initCAN() {
  byte retries = 0;
  while (CAN.begin(MCP_ANY, canSpeedSetting, CAN_CLOCK) != CAN_OK) {
    retries++;
    if (retries > 10) {
      Serial.println("STS:INIT_FAIL");
      return;
    }
    delay(200);
  }
  CAN.setMode(MCP_NORMAL);
  Serial.println("STS:INIT_OK");
}

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000);
  initCAN();
  Serial.println("STS:MODE:SNIFFER");
  delay(100);
}

void loop() {
  unsigned long now = millis();

  processSerialCommands();

  // En modo OBD, ciclar requests de PIDs
  if (currentMode == MODE_OBD) {
    if (now - lastRequestTime >= PID_REQUEST_INTERVAL) {
      sendOBDRequest(pidList[currentPidIndex]);
      currentRequestPid = pidList[currentPidIndex];
      waitingResponse = true;
      lastRequestTime = now;
      currentPidIndex = (currentPidIndex + 1) % NUM_PIDS;
    }
    if (waitingResponse && (now - lastRequestTime >= OBD_TIMEOUT)) {
      waitingResponse = false;
    }
  }

  // Leer TODOS los mensajes CAN
  while (CAN_MSGAVAIL == CAN.checkReceive()) {
    long unsigned int rxId;
    byte len = 0;
    byte buf[8];

    CAN.readMsgBuf(&rxId, &len, buf);

    bool isExtended = (rxId & 0x80000000) != 0;
    rxId &= 0x1FFFFFFF;

    // Siempre enviar raw
    sendRawCAN(rxId, isExtended, len, buf);

    // Modo OBD: decodificar respuestas OBD-II
    if (currentMode == MODE_OBD && !isExtended &&
        rxId >= OBD_RESPONSE_MIN && rxId <= OBD_RESPONSE_MAX) {
      if (len >= 4 && buf[1] == 0x41) {
        decodeOBD(buf[2], buf);
        waitingResponse = false;
      }
    }

    // Modo J1939: extraer PGN y Source Address de frames extended
    if ((currentMode == MODE_J1939) && isExtended) {
      sendJ1939(rxId, len, buf);
    }
  }
}

// --- CAN raw ---
void sendRawCAN(unsigned long id, bool ext, byte len, byte* data) {
  Serial.print("CAN:");
  if (ext) Serial.print("X");
  Serial.print(id, HEX);
  Serial.print(":");
  Serial.print(len);
  Serial.print(":");
  for (int i = 0; i < len; i++) {
    if (data[i] < 0x10) Serial.print("0");
    Serial.print(data[i], HEX);
    if (i < len - 1) Serial.print(" ");
  }
  Serial.println();
}

// --- J1939: extraer PGN y SA del CAN ID de 29 bits ---
// ID format: PPP RRDP PPPP PPPP SSSS SSSS (Priority 3bit, R 1bit, DP 1bit, PF 8bit, PS 8bit, SA 8bit)
void sendJ1939(unsigned long id, byte len, byte* data) {
  byte sa = id & 0xFF;                       // Source Address (bits 0-7)
  byte ps = (id >> 8) & 0xFF;               // PDU Specific (bits 8-15)
  byte pf = (id >> 16) & 0xFF;              // PDU Format (bits 16-23)
  byte dp = (id >> 24) & 0x01;              // Data Page (bit 24)
  byte priority = (id >> 26) & 0x07;        // Priority (bits 26-28)

  unsigned long pgn;
  if (pf < 240) {
    // PDU1 (peer-to-peer): PGN = DP + PF + 0x00 (PS es destination address)
    pgn = ((unsigned long)dp << 16) | ((unsigned long)pf << 8);
  } else {
    // PDU2 (broadcast): PGN = DP + PF + PS
    pgn = ((unsigned long)dp << 16) | ((unsigned long)pf << 8) | ps;
  }

  // J19:PGN:SA:PRI:LEN:DATA
  Serial.print("J19:");
  Serial.print(pgn);
  Serial.print(":");
  Serial.print(sa);
  Serial.print(":");
  Serial.print(priority);
  Serial.print(":");
  Serial.print(len);
  Serial.print(":");
  for (int i = 0; i < len; i++) {
    if (data[i] < 0x10) Serial.print("0");
    Serial.print(data[i], HEX);
    if (i < len - 1) Serial.print(" ");
  }
  Serial.println();
}

// --- OBD-II ---
void sendOBDRequest(byte pid) {
  byte data[8] = {0x02, 0x01, pid, 0x00, 0x00, 0x00, 0x00, 0x00};
  CAN.sendMsgBuf(OBD_REQUEST_ID, 0, 8, data);
}

void decodeOBD(byte pid, byte* data) {
  float value = 0;
  bool isFloat = false;

  switch (pid) {
    case 0x05: value = data[3] - 40; break;
    case 0x0C: value = ((unsigned int)data[3] * 256 + data[4]) / 4.0; break;
    case 0x0D: value = data[3]; break;
    case 0x0F: value = data[3] - 40; break;
    case 0x10: value = ((unsigned int)data[3] * 256 + data[4]) / 100.0; isFloat = true; break;
    case 0x11: value = data[3] * 100.0 / 255.0; break;
    case 0x2F: value = data[3] * 100.0 / 255.0; break;
    default: return;
  }

  Serial.print("OBD:");
  if (pid < 0x10) Serial.print("0");
  Serial.print(pid, HEX);
  Serial.print(":");
  if (isFloat) Serial.println(value, 2);
  else Serial.println((int)value);
}

// --- Comandos serial ---
void processSerialCommands() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (serialBufPos > 0) {
        serialBuf[serialBufPos] = '\0';
        handleCommand(serialBuf);
        serialBufPos = 0;
      }
    } else if (serialBufPos < 63) {
      serialBuf[serialBufPos++] = c;
    }
  }
}

void handleCommand(const char* cmd) {
  String s = String(cmd);
  s.trim();

  if (s == "MODE:SNIFFER") {
    currentMode = MODE_SNIFFER;
    Serial.println("STS:MODE:SNIFFER");
  }
  else if (s == "MODE:OBD") {
    currentMode = MODE_OBD;
    currentPidIndex = 0;
    lastRequestTime = 0;
    Serial.println("STS:MODE:OBD");
  }
  else if (s == "MODE:J1939") {
    currentMode = MODE_J1939;
    Serial.println("STS:MODE:J1939");
  }
  else if (s.startsWith("SPEED:")) {
    int speed = s.substring(6).toInt();
    switch (speed) {
      case 125: canSpeedSetting = CAN_125KBPS; break;
      case 250: canSpeedSetting = CAN_250KBPS; break;
      case 500: canSpeedSetting = CAN_500KBPS; break;
      default:
        Serial.println("ERR:BAD_SPEED");
        return;
    }
    initCAN();
    Serial.print("STS:SPEED:");
    Serial.println(speed);
  }
  else if (s.startsWith("SEND:")) {
    parseSendCommand(s.substring(5));
  }
}

void parseSendCommand(String params) {
  int sep1 = params.indexOf(':');
  int sep2 = params.indexOf(':', sep1 + 1);
  if (sep1 < 0 || sep2 < 0) {
    Serial.println("ERR:BAD_SEND_FORMAT");
    return;
  }

  String idStr = params.substring(0, sep1);
  byte ext = 0;
  if (idStr.startsWith("X") || idStr.startsWith("x")) {
    ext = 1;
    idStr = idStr.substring(1);
  }
  unsigned long id = strtoul(idStr.c_str(), NULL, 16);
  int len = params.substring(sep1 + 1, sep2).toInt();
  if (len < 0 || len > 8) {
    Serial.println("ERR:BAD_LEN");
    return;
  }

  byte data[8] = {0};
  String dataStr = params.substring(sep2 + 1);
  dataStr.trim();
  int dataIdx = 0;
  int pos = 0;
  while (pos < (int)dataStr.length() && dataIdx < len) {
    while (pos < (int)dataStr.length() && dataStr[pos] == ' ') pos++;
    if (pos + 1 < (int)dataStr.length()) {
      String byteStr = dataStr.substring(pos, pos + 2);
      data[dataIdx++] = strtoul(byteStr.c_str(), NULL, 16);
      pos += 2;
    } else {
      break;
    }
  }

  byte result = CAN.sendMsgBuf(id, ext, len, data);
  if (result == CAN_OK) Serial.println("STS:SENT_OK");
  else Serial.println("ERR:SEND_FAIL");
}
