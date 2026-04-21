"""Widget de gauge circular para RPM y Velocidad."""

import math
from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import Qt, QRectF, QPropertyAnimation, pyqtProperty
from PyQt5.QtGui import QPainter, QPen, QColor, QFont, QConicalGradient


class GaugeWidget(QWidget):
    """Gauge circular con arco, valor numerico centrado y label."""

    def __init__(self, name="", unit="", min_val=0, max_val=100,
                 color="#E63946", warning_high=None, parent=None):
        super().__init__(parent)
        self._name = name
        self._unit = unit
        self._min = min_val
        self._max = max_val
        self._color = QColor(color)
        self._warning_high = warning_high
        self._value = 0.0
        self._animated_value = 0.0

        self._animation = QPropertyAnimation(self, b"animated_value")
        self._animation.setDuration(200)

        self.setMinimumSize(180, 180)

    def get_animated_value(self):
        return self._animated_value

    def set_animated_value(self, val):
        self._animated_value = val
        self.update()

    animated_value = pyqtProperty(float, get_animated_value, set_animated_value)

    def set_value(self, value):
        """Actualiza el valor con animacion."""
        value = max(self._min, min(self._max, value))
        self._value = value
        self._animation.stop()
        self._animation.setStartValue(self._animated_value)
        self._animation.setEndValue(value)
        self._animation.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()
        side = min(w, h)
        margin = 15
        rect = QRectF(
            (w - side) / 2 + margin,
            (h - side) / 2 + margin,
            side - 2 * margin,
            side - 2 * margin
        )

        # Angulos: arco de 240 grados (de 150 a -90 grados)
        start_angle = 225
        span_angle = -270
        ratio = (self._animated_value - self._min) / max(self._max - self._min, 1)

        # Fondo del arco (gris oscuro)
        pen = QPen(QColor(60, 60, 60), 12, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, start_angle * 16, span_angle * 16)

        # Arco de valor
        is_warning = (self._warning_high is not None and
                      self._animated_value >= self._warning_high)
        arc_color = QColor("#FF0000") if is_warning else self._color
        pen = QPen(arc_color, 12, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)
        value_span = span_angle * ratio
        painter.drawArc(rect, start_angle * 16, int(value_span * 16))

        # Valor numerico centrado
        painter.setPen(QColor(240, 240, 240))
        font = QFont("Segoe UI", side // 6, QFont.Bold)
        painter.setFont(font)
        val_text = str(int(self._animated_value))
        painter.drawText(rect, Qt.AlignCenter, val_text)

        # Unidad debajo del valor
        font_small = QFont("Segoe UI", side // 12)
        painter.setFont(font_small)
        painter.setPen(QColor(180, 180, 180))
        unit_rect = QRectF(rect.x(), rect.y() + side * 0.22, rect.width(), rect.height())
        painter.drawText(unit_rect, Qt.AlignCenter, self._unit)

        # Nombre arriba
        name_rect = QRectF(rect.x(), rect.y() - side * 0.18, rect.width(), rect.height())
        painter.setPen(QColor(200, 200, 200))
        painter.setFont(font_small)
        painter.drawText(name_rect, Qt.AlignCenter, self._name)

        painter.end()
