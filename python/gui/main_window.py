"""Ventana principal del CAN Bus Dashboard + Sniffer + J1939."""

import time
import collections
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QComboBox, QPushButton, QLabel, QFrame, QTabWidget,
    QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit,
    QCheckBox, QSplitter, QGridLayout, QGroupBox, QScrollArea
)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QColor

import pyqtgraph as pg

from obd2_decoder import PID_CONFIG
from j1939_decoder import decode_j1939, PGN_NAMES
from serial_reader import SerialReader
from gui.gauge_widget import GaugeWidget
from gui.bar_widget import BarWidget
from gui.temp_widget import TempWidget


STYLESHEET = """
    QMainWindow { background-color: #1a1a2e; }
    QWidget { background-color: #1a1a2e; color: #e0e0e0; }
    QTabWidget::pane { border: 1px solid #0f3460; background-color: #1a1a2e; }
    QTabBar::tab {
        background-color: #16213e; color: #a0a0a0;
        padding: 8px 20px; border: 1px solid #0f3460;
        border-bottom: none; border-radius: 4px 4px 0 0;
    }
    QTabBar::tab:selected { background-color: #0f3460; color: #e0e0e0; }
    QComboBox {
        background-color: #16213e; color: #e0e0e0;
        border: 1px solid #0f3460; padding: 5px; border-radius: 4px;
    }
    QComboBox::drop-down { border: none; }
    QPushButton {
        background-color: #0f3460; color: #e0e0e0;
        border: none; padding: 8px 16px; border-radius: 4px; font-weight: bold;
    }
    QPushButton:hover { background-color: #1a5276; }
    QPushButton:checked { background-color: #e63946; }
    QLabel { color: #a0a0a0; }
    QLineEdit {
        background-color: #16213e; color: #e0e0e0;
        border: 1px solid #0f3460; padding: 5px; border-radius: 4px;
    }
    QTableWidget {
        background-color: #16213e; color: #e0e0e0;
        gridline-color: #0f3460; border: none;
    }
    QTableWidget::item { padding: 2px 6px; }
    QHeaderView::section {
        background-color: #0f3460; color: #e0e0e0;
        padding: 4px; border: 1px solid #16213e; font-weight: bold;
    }
    QCheckBox { color: #a0a0a0; }
    QGroupBox {
        border: 1px solid #0f3460; border-radius: 6px;
        margin-top: 10px; padding-top: 14px;
        color: #a0a0a0; font-weight: bold;
    }
    QGroupBox::title {
        subcontrol-origin: margin; left: 10px; padding: 0 5px;
    }
    QScrollArea { border: none; }
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CAN Bus Dashboard")
        self.setMinimumSize(1000, 800)
        self.setStyleSheet(STYLESHEET)

        self.serial_reader = SerialReader()
        self.serial_reader.can_received.connect(self._on_can_data)
        self.serial_reader.obd_received.connect(self._on_obd_data)
        self.serial_reader.j1939_received.connect(self._on_j1939_data)
        self.serial_reader.status_received.connect(self._on_status)
        self.serial_reader.error_received.connect(self._on_error)
        self.serial_reader.connection_changed.connect(self._on_connection_changed)

        # Historiales OBD
        self._history_len = 300
        self._time_history = collections.deque(maxlen=self._history_len)
        self._rpm_history = collections.deque(maxlen=self._history_len)
        self._speed_history = collections.deque(maxlen=self._history_len)
        self._start_time = time.time()

        # CAN sniffer state
        self._can_ids = {}
        self._max_log = 5000
        self._auto_scroll = True
        self._filter_id = ""

        # J1939 state
        self._j1939_spn_values = {}  # "spn_name" -> {"value": x, "unit": "u", "pgn": pgn}
        self._j1939_pgn_log = []
        self._j1939_labels = {}      # "spn_name" -> QLabel widget

        self._build_ui()
        self._refresh_ports()

        self._table_timer = QTimer()
        self._table_timer.timeout.connect(self._update_can_id_table)
        self._table_timer.start(500)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setSpacing(6)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_sniffer_tab(), "CAN Sniffer")
        self.tabs.addTab(self._build_obd_tab(), "OBD-II Dashboard")
        self.tabs.addTab(self._build_j1939_tab(), "J1939 Agricola")
        main_layout.addWidget(self.tabs, 1)

        main_layout.addWidget(self._build_connection_bar())

    # ==================== TAB: CAN SNIFFER ====================

    def _build_sniffer_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(6)

        toolbar = QHBoxLayout()
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Filtrar por ID (ej: 7E8, 1A3)")
        self.filter_input.setMaximumWidth(250)
        self.filter_input.textChanged.connect(self._on_filter_changed)
        toolbar.addWidget(QLabel("Filtro ID:"))
        toolbar.addWidget(self.filter_input)

        self.autoscroll_check = QCheckBox("Auto-scroll")
        self.autoscroll_check.setChecked(True)
        self.autoscroll_check.toggled.connect(lambda v: setattr(self, '_auto_scroll', v))
        toolbar.addWidget(self.autoscroll_check)

        self.clear_btn = QPushButton("Limpiar")
        self.clear_btn.clicked.connect(self._clear_can_data)
        toolbar.addWidget(self.clear_btn)
        toolbar.addStretch()

        toolbar.addWidget(QLabel("Enviar:"))
        self.send_input = QLineEdit()
        self.send_input.setPlaceholderText("ID:LEN:HH HH... (ej: 7DF:8:02 01 0C 00 00 00 00 00)")
        self.send_input.setMinimumWidth(350)
        toolbar.addWidget(self.send_input)
        self.send_btn = QPushButton("Enviar")
        self.send_btn.clicked.connect(self._send_can_message)
        toolbar.addWidget(self.send_btn)
        layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Vertical)

        self.can_id_table = QTableWidget(0, 5)
        self.can_id_table.setHorizontalHeaderLabels(["ID", "Ext", "Len", "Ultimo dato", "Count"])
        self.can_id_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.can_id_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.can_id_table.setSortingEnabled(True)
        self.can_id_table.setMaximumHeight(250)
        splitter.addWidget(self.can_id_table)

        self.can_log_table = QTableWidget(0, 5)
        self.can_log_table.setHorizontalHeaderLabels(["Tiempo", "ID", "Ext", "Len", "Datos"])
        self.can_log_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.can_log_table.setSelectionBehavior(QTableWidget.SelectRows)
        splitter.addWidget(self.can_log_table)

        splitter.setSizes([200, 400])
        layout.addWidget(splitter)

        self.msg_count_label = QLabel("Mensajes: 0 | IDs unicos: 0")
        layout.addWidget(self.msg_count_label)

        return widget

    # ==================== TAB: OBD-II DASHBOARD ====================

    def _build_obd_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        obd_toolbar = QHBoxLayout()
        self.obd_mode_btn = QPushButton("Activar modo OBD")
        self.obd_mode_btn.setCheckable(True)
        self.obd_mode_btn.clicked.connect(self._toggle_obd_mode)
        obd_toolbar.addWidget(self.obd_mode_btn)
        obd_toolbar.addStretch()
        self.obd_status_label = QLabel("Modo: Sniffer (solo lectura pasiva)")
        obd_toolbar.addWidget(self.obd_status_label)
        layout.addLayout(obd_toolbar)

        gauges_layout = QHBoxLayout()
        gauges_layout.setSpacing(20)
        cfg = PID_CONFIG["0C"]
        self.rpm_gauge = GaugeWidget(
            name=cfg["name"], unit=cfg["unit"],
            min_val=cfg["min"], max_val=cfg["max"],
            color=cfg["color"], warning_high=cfg.get("warning_high")
        )
        gauges_layout.addWidget(self.rpm_gauge)
        cfg = PID_CONFIG["0D"]
        self.speed_gauge = GaugeWidget(
            name=cfg["name"], unit=cfg["unit"],
            min_val=cfg["min"], max_val=cfg["max"],
            color=cfg["color"], warning_high=cfg.get("warning_high")
        )
        gauges_layout.addWidget(self.speed_gauge)
        layout.addLayout(gauges_layout, 3)

        mid_layout = QHBoxLayout()
        mid_layout.setSpacing(15)
        temps_layout = QHBoxLayout()
        cfg = PID_CONFIG["05"]
        self.coolant_temp = TempWidget(
            name=cfg["name"], unit=cfg["unit"],
            min_val=cfg["min"], max_val=cfg["max"],
            color=cfg["color"], warning_high=cfg.get("warning_high")
        )
        temps_layout.addWidget(self.coolant_temp)
        cfg = PID_CONFIG["0F"]
        self.intake_temp = TempWidget(
            name=cfg["name"], unit=cfg["unit"],
            min_val=cfg["min"], max_val=cfg["max"],
            color=cfg["color"], warning_high=cfg.get("warning_high")
        )
        temps_layout.addWidget(self.intake_temp)
        mid_layout.addLayout(temps_layout, 1)

        bars_layout = QVBoxLayout()
        bars_layout.setSpacing(5)
        for pid_key in ["11", "10", "2F"]:
            cfg = PID_CONFIG[pid_key]
            bar = BarWidget(
                name=cfg["name"], unit=cfg["unit"],
                min_val=cfg["min"], max_val=cfg["max"],
                color=cfg["color"],
                warning_high=cfg.get("warning_high"),
                warning_low=cfg.get("warning_low")
            )
            setattr(self, f"bar_{pid_key}", bar)
            bars_layout.addWidget(bar)
        mid_layout.addLayout(bars_layout, 2)
        layout.addLayout(mid_layout, 2)

        pg.setConfigOptions(antialias=True)
        self.plot_widget = pg.PlotWidget()
        self.plot_widget.setBackground('#16213e')
        self.plot_widget.setLabel('bottom', 'Tiempo', 's')
        self.plot_widget.setLabel('left', 'Valor')
        self.plot_widget.addLegend(offset=(10, 10))
        self.plot_widget.showGrid(x=True, y=True, alpha=0.3)
        self.plot_widget.setMinimumHeight(120)
        self.rpm_curve = self.plot_widget.plot(pen=pg.mkPen('#E63946', width=2), name='RPM')
        self.speed_curve = self.plot_widget.plot(pen=pg.mkPen('#457B9D', width=2), name='Velocidad')
        layout.addWidget(self.plot_widget, 2)

        self._obd_widget_map = {
            "0C": self.rpm_gauge, "0D": self.speed_gauge,
            "05": self.coolant_temp, "0F": self.intake_temp,
            "11": self.bar_11, "10": self.bar_10, "2F": self.bar_2F,
        }

        return widget

    # ==================== TAB: J1939 AGRICOLA ====================

    def _build_j1939_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(6)

        # Toolbar
        j_toolbar = QHBoxLayout()
        self.j1939_mode_btn = QPushButton("Activar modo J1939")
        self.j1939_mode_btn.setCheckable(True)
        self.j1939_mode_btn.clicked.connect(self._toggle_j1939_mode)
        j_toolbar.addWidget(self.j1939_mode_btn)

        j_toolbar.addWidget(QLabel("CAN Speed:"))
        self.speed_combo = QComboBox()
        self.speed_combo.addItems(["250 kbps (J1939)", "125 kbps", "500 kbps"])
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        j_toolbar.addWidget(self.speed_combo)

        j_toolbar.addStretch()
        self.j1939_status_label = QLabel("Modo: Sniffer")
        j_toolbar.addWidget(self.j1939_status_label)
        self.j1939_pgn_count = QLabel("PGNs: 0 | SPNs: 0")
        j_toolbar.addWidget(self.j1939_pgn_count)
        layout.addLayout(j_toolbar)

        # Splitter: paneles decodificados arriba, log de PGN abajo
        splitter = QSplitter(Qt.Vertical)

        # Panel de valores decodificados (scroll area con grupos)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_content = QWidget()
        self._j1939_grid = QGridLayout(scroll_content)
        self._j1939_grid.setSpacing(8)

        # Crear grupos por categoria
        self._j1939_groups = {}
        categories = [
            ("Motor", ["RPM Motor", "Engine Torque %", "Driver Demand %",
                        "Carga Motor %", "Acelerador %", "Horas Motor", "Rev Totales"]),
            ("Temperaturas", ["Temp Coolant", "Temp Combustible", "Temp Aceite",
                               "Temp Aceite Turbo", "Temp Intercooler", "Temp Admision",
                               "Temp Escape", "Temp Ambiente", "Temp Hidraulico"]),
            ("Presiones", ["Presion Combustible", "Presion Aceite", "Presion Carter",
                            "Presion Ciguenal", "Presion Coolant", "Presion Turbo",
                            "Presion Atm", "Presion Hidraulico"]),
            ("Niveles", ["Nivel Aceite %", "Nivel Coolant %", "Nivel Combustible",
                          "Nivel Lavaparabrisas"]),
            ("Consumo", ["Consumo", "Economia Inst", "Economia Prom"]),
            ("Transmision", ["Marcha Selec", "Marcha Actual",
                              "RPM Entrada Trans", "RPM Salida Trans"]),
            ("Velocidad", ["Velocidad", "Velocidad Rueda", "Vel GPS",
                            "Rumbo", "Altitud", "Cruise Control", "Freno"]),
            ("GPS", ["Latitud", "Longitud"]),
            ("PTO", ["PTO Enganche", "PTO Economia", "RPM PTO Front", "RPM PTO Rear"]),
            ("Diagnostico", ["Lamp Protect", "Lamp Amber", "Lamp Red", "Lamp MIL",
                              "DTC SPN", "DTC FMI", "DTC Count"]),
        ]

        col = 0
        row = 0
        for cat_name, spn_names in categories:
            group = QGroupBox(cat_name)
            group_layout = QGridLayout(group)
            group_layout.setSpacing(3)
            group_layout.setContentsMargins(6, 6, 6, 6)

            for i, spn in enumerate(spn_names):
                name_lbl = QLabel(f"{spn}:")
                name_lbl.setStyleSheet("color: #808080; font-size: 11px;")
                val_lbl = QLabel("---")
                val_lbl.setStyleSheet("color: #e0e0e0; font-size: 13px; font-weight: bold;")
                val_lbl.setMinimumWidth(100)
                group_layout.addWidget(name_lbl, i, 0)
                group_layout.addWidget(val_lbl, i, 1)
                self._j1939_labels[spn] = val_lbl

            self._j1939_grid.addWidget(group, row, col)
            col += 1
            if col >= 3:
                col = 0
                row += 1

        scroll.setWidget(scroll_content)
        splitter.addWidget(scroll)

        # Log de PGNs
        self.j1939_log_table = QTableWidget(0, 6)
        self.j1939_log_table.setHorizontalHeaderLabels(
            ["Tiempo", "PGN", "Nombre", "SA", "Pri", "Datos"]
        )
        self.j1939_log_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.j1939_log_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.j1939_log_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.j1939_log_table.setMaximumHeight(200)
        splitter.addWidget(self.j1939_log_table)

        splitter.setSizes([500, 200])
        layout.addWidget(splitter)

        return widget

    # ==================== BARRA CONEXION ====================

    def _build_connection_bar(self):
        conn_frame = QFrame()
        conn_frame.setStyleSheet("background-color: #16213e; border-radius: 6px;")
        conn_layout = QHBoxLayout(conn_frame)
        conn_layout.setContentsMargins(10, 5, 10, 5)

        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(250)
        conn_layout.addWidget(QLabel("Puerto:"))
        conn_layout.addWidget(self.port_combo)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self._refresh_ports)
        conn_layout.addWidget(self.refresh_btn)

        self.connect_btn = QPushButton("Conectar")
        self.connect_btn.setCheckable(True)
        self.connect_btn.clicked.connect(self._toggle_connection)
        conn_layout.addWidget(self.connect_btn)
        conn_layout.addStretch()

        self.status_label = QLabel("Desconectado")
        self.status_label.setStyleSheet("color: #a0a0a0; font-style: italic;")
        conn_layout.addWidget(self.status_label)

        return conn_frame

    # ==================== HANDLERS ====================

    def _on_can_data(self, id_str, is_extended, length, data_hex):
        now = time.time()
        t = now - self._start_time

        if self._filter_id and self._filter_id not in id_str:
            return

        key = ("X" + id_str) if is_extended else id_str
        if key in self._can_ids:
            self._can_ids[key]["data"] = data_hex
            self._can_ids[key]["count"] += 1
            self._can_ids[key]["time"] = t
        else:
            self._can_ids[key] = {
                "ext": is_extended, "len": length,
                "data": data_hex, "count": 1, "time": t
            }

        row = self.can_log_table.rowCount()
        if row >= self._max_log:
            self.can_log_table.removeRow(0)
            row = self.can_log_table.rowCount()

        self.can_log_table.insertRow(row)
        self.can_log_table.setItem(row, 0, QTableWidgetItem(f"{t:.3f}"))
        self.can_log_table.setItem(row, 1, QTableWidgetItem(id_str))
        ext_item = QTableWidgetItem("EXT" if is_extended else "STD")
        ext_item.setForeground(QColor("#E9C46A") if is_extended else QColor("#2A9D8F"))
        self.can_log_table.setItem(row, 2, ext_item)
        self.can_log_table.setItem(row, 3, QTableWidgetItem(str(length)))
        self.can_log_table.setItem(row, 4, QTableWidgetItem(data_hex))

        if self._auto_scroll:
            self.can_log_table.scrollToBottom()

        total = sum(v["count"] for v in self._can_ids.values())
        self.msg_count_label.setText(f"Mensajes: {total} | IDs unicos: {len(self._can_ids)}")

    def _update_can_id_table(self):
        self.can_id_table.setSortingEnabled(False)
        self.can_id_table.setRowCount(len(self._can_ids))
        for i, (key, info) in enumerate(sorted(self._can_ids.items())):
            display_id = key[1:] if key.startswith("X") else key
            self.can_id_table.setItem(i, 0, QTableWidgetItem(display_id))
            ext_item = QTableWidgetItem("EXT" if info["ext"] else "STD")
            ext_item.setForeground(QColor("#E9C46A") if info["ext"] else QColor("#2A9D8F"))
            self.can_id_table.setItem(i, 1, ext_item)
            self.can_id_table.setItem(i, 2, QTableWidgetItem(str(info["len"])))
            self.can_id_table.setItem(i, 3, QTableWidgetItem(info["data"]))
            self.can_id_table.setItem(i, 4, QTableWidgetItem(str(info["count"])))
        self.can_id_table.setSortingEnabled(True)

    def _on_obd_data(self, pid, value):
        widget = self._obd_widget_map.get(pid)
        if widget:
            widget.set_value(value)

        t = time.time() - self._start_time
        if pid == "0C":
            self._time_history.append(t)
            self._rpm_history.append(value)
            self.rpm_curve.setData(list(self._time_history), list(self._rpm_history))
        elif pid == "0D":
            if not self._time_history:
                self._time_history.append(t)
            self._speed_history.append(value)
            times = list(self._time_history)
            speeds = list(self._speed_history)
            min_len = min(len(times), len(speeds))
            self.speed_curve.setData(times[:min_len], speeds[:min_len])

    def _on_j1939_data(self, pgn, sa, priority, length, data_hex):
        t = time.time() - self._start_time

        # Parsear bytes
        data_bytes = []
        for b in data_hex.split():
            try:
                data_bytes.append(int(b, 16))
            except ValueError:
                data_bytes.append(0)
        # Pad a 8 bytes
        while len(data_bytes) < 8:
            data_bytes.append(0xFF)

        # Decodificar
        decoded = decode_j1939(pgn, data_bytes)

        # Actualizar labels de valores decodificados
        if decoded:
            for spn_name, info in decoded.items():
                val = info["value"]
                unit = info["unit"]
                self._j1939_spn_values[spn_name] = info
                lbl = self._j1939_labels.get(spn_name)
                if lbl:
                    display = f"{val} {unit}" if unit else str(val)
                    lbl.setText(display)
                    # Color segun tipo
                    if isinstance(val, str):
                        color = "#2A9D8F" if val == "ON" else "#a0a0a0"
                    else:
                        color = "#e0e0e0"
                    lbl.setStyleSheet(f"color: {color}; font-size: 13px; font-weight: bold;")

        # Log de PGN
        row = self.j1939_log_table.rowCount()
        if row >= 2000:
            self.j1939_log_table.removeRow(0)
            row = self.j1939_log_table.rowCount()

        pgn_name = PGN_NAMES.get(pgn, f"PGN {pgn}")
        self.j1939_log_table.insertRow(row)
        self.j1939_log_table.setItem(row, 0, QTableWidgetItem(f"{t:.3f}"))
        self.j1939_log_table.setItem(row, 1, QTableWidgetItem(str(pgn)))

        name_item = QTableWidgetItem(pgn_name)
        if decoded:
            name_item.setForeground(QColor("#2A9D8F"))
        else:
            name_item.setForeground(QColor("#808080"))
        self.j1939_log_table.setItem(row, 2, name_item)
        self.j1939_log_table.setItem(row, 3, QTableWidgetItem(str(sa)))
        self.j1939_log_table.setItem(row, 4, QTableWidgetItem(str(priority)))
        self.j1939_log_table.setItem(row, 5, QTableWidgetItem(data_hex))
        self.j1939_log_table.scrollToBottom()

        # Actualizar contadores
        pgn_set = set()
        for r in range(self.j1939_log_table.rowCount()):
            item = self.j1939_log_table.item(r, 1)
            if item:
                pgn_set.add(item.text())
        self.j1939_pgn_count.setText(
            f"PGNs: {len(pgn_set)} | SPNs: {len(self._j1939_spn_values)}"
        )

    def _toggle_obd_mode(self, checked):
        if checked:
            self.serial_reader.send_command("MODE:OBD")
            self.obd_mode_btn.setText("Desactivar modo OBD")
            self.obd_status_label.setText("Modo: OBD (enviando requests)")
            # Desactivar J1939 si estaba activo
            self.j1939_mode_btn.setChecked(False)
            self.j1939_status_label.setText("Modo: OBD")
        else:
            self.serial_reader.send_command("MODE:SNIFFER")
            self.obd_mode_btn.setText("Activar modo OBD")
            self.obd_status_label.setText("Modo: Sniffer (solo lectura pasiva)")
            self.j1939_status_label.setText("Modo: Sniffer")

    def _toggle_j1939_mode(self, checked):
        if checked:
            self.serial_reader.send_command("MODE:J1939")
            self.j1939_mode_btn.setText("Desactivar modo J1939")
            self.j1939_status_label.setText("Modo: J1939 (decodificando PGNs)")
            # Desactivar OBD si estaba activo
            self.obd_mode_btn.setChecked(False)
            self.obd_status_label.setText("Modo: J1939")
        else:
            self.serial_reader.send_command("MODE:SNIFFER")
            self.j1939_mode_btn.setText("Activar modo J1939")
            self.j1939_status_label.setText("Modo: Sniffer")
            self.obd_status_label.setText("Modo: Sniffer (solo lectura pasiva)")

    def _on_speed_changed(self, index):
        speeds = [250, 125, 500]
        if 0 <= index < len(speeds):
            self.serial_reader.send_command(f"SPEED:{speeds[index]}")

    def _send_can_message(self):
        text = self.send_input.text().strip()
        if text:
            self.serial_reader.send_command(f"SEND:{text}")
            self.send_input.clear()

    def _on_filter_changed(self, text):
        self._filter_id = text.strip().upper()

    def _clear_can_data(self):
        self._can_ids.clear()
        self.can_log_table.setRowCount(0)
        self.can_id_table.setRowCount(0)
        self.msg_count_label.setText("Mensajes: 0 | IDs unicos: 0")

    def _refresh_ports(self):
        self.port_combo.clear()
        for device, description in SerialReader.list_ports():
            self.port_combo.addItem(f"{device} - {description}", device)

    def _toggle_connection(self, checked):
        if checked:
            port = self.port_combo.currentData()
            if port:
                self.serial_reader.connect(port)
                self.connect_btn.setText("Desconectar")
                self._start_time = time.time()
                self._time_history.clear()
                self._rpm_history.clear()
                self._speed_history.clear()
        else:
            self.serial_reader.disconnect()
            self.connect_btn.setText("Conectar")

    def _on_status(self, msg):
        self.status_label.setText(msg)
        self.status_label.setStyleSheet("color: #2A9D8F; font-style: italic;")

    def _on_error(self, msg):
        self.status_label.setText(f"Error: {msg}")
        self.status_label.setStyleSheet("color: #E63946; font-style: italic;")

    def _on_connection_changed(self, connected):
        if not connected:
            self.connect_btn.setChecked(False)
            self.connect_btn.setText("Conectar")

    def closeEvent(self, event):
        self.serial_reader.disconnect()
        super().closeEvent(event)
