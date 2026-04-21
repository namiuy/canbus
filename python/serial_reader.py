"""Hilo de lectura serial para datos CAN bus del XIAO RA4M1."""

import serial
import serial.tools.list_ports
from PyQt5.QtCore import QThread, pyqtSignal


class SerialReader(QThread):
    """Lee datos del puerto serial y emite signals Qt."""

    # Mensaje CAN raw: (id_hex, is_extended, length, data_hex_str)
    can_received = pyqtSignal(str, bool, int, str)
    # PID OBD-II decodificado: (pid_hex, value)
    obd_received = pyqtSignal(str, float)
    # J1939: (pgn, source_address, priority, length, data_hex_str)
    j1939_received = pyqtSignal(int, int, int, int, str)
    status_received = pyqtSignal(str)
    error_received = pyqtSignal(str)
    connection_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.port = None
        self.baudrate = 115200
        self.running = False
        self._serial = None

    @staticmethod
    def list_ports():
        """Retorna lista de puertos seriales disponibles."""
        ports = serial.tools.list_ports.comports()
        return [(p.device, p.description) for p in ports]

    def connect(self, port, baudrate=115200):
        self.port = port
        self.baudrate = baudrate
        self.running = True
        self.start()

    def disconnect(self):
        self.running = False
        self.wait(2000)

    def send_command(self, command):
        """Envia un comando al firmware."""
        if self._serial and self._serial.is_open:
            self._serial.write((command + "\n").encode('utf-8'))

    def run(self):
        try:
            self._serial = serial.Serial(self.port, self.baudrate, timeout=1)
            self.connection_changed.emit(True)
            self.status_received.emit(f"Conectado a {self.port}")

            while self.running:
                try:
                    line = self._serial.readline().decode('utf-8').strip()
                    if line:
                        self._parse_line(line)
                except (UnicodeDecodeError, serial.SerialException):
                    continue

        except serial.SerialException as e:
            self.error_received.emit(f"Error serial: {e}")
        finally:
            if self._serial and self._serial.is_open:
                self._serial.close()
            self.connection_changed.emit(False)
            self.status_received.emit("Desconectado")

    def _parse_line(self, line):
        parts = line.split(":")

        if len(parts) >= 2 and parts[0] == "STS":
            self.status_received.emit(":".join(parts[1:]))

        elif len(parts) >= 2 and parts[0] == "ERR":
            self.error_received.emit(":".join(parts[1:]))

        elif len(parts) == 3 and parts[0] == "OBD":
            try:
                pid = parts[1].upper()
                value = float(parts[2])
                self.obd_received.emit(pid, value)
            except ValueError:
                pass

        elif len(parts) == 4 and parts[0] == "CAN":
            try:
                id_str = parts[1].upper()
                is_extended = id_str.startswith("X")
                if is_extended:
                    id_str = id_str[1:]
                length = int(parts[2])
                data_hex = parts[3].upper()
                self.can_received.emit(id_str, is_extended, length, data_hex)
            except (ValueError, IndexError):
                pass

        elif len(parts) == 6 and parts[0] == "J19":
            # J19:PGN:SA:PRI:LEN:DATA
            try:
                pgn = int(parts[1])
                sa = int(parts[2])
                pri = int(parts[3])
                length = int(parts[4])
                data_hex = parts[5].upper()
                self.j1939_received.emit(pgn, sa, pri, length, data_hex)
            except (ValueError, IndexError):
                pass
