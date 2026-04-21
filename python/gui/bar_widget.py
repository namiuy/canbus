"""Widget de barra horizontal para Throttle, MAF, Fuel Level."""

from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import Qt, QRectF, QPropertyAnimation, pyqtProperty
from PyQt5.QtGui import QPainter, QColor, QFont, QLinearGradient


class BarWidget(QWidget):
    """Barra horizontal con gradiente y valor numerico."""

    def __init__(self, name="", unit="", min_val=0, max_val=100,
                 color="#2A9D8F", warning_high=None, warning_low=None,
                 parent=None):
        super().__init__(parent)
        self._name = name
        self._unit = unit
        self._min = min_val
        self._max = max_val
        self._color = QColor(color)
        self._warning_high = warning_high
        self._warning_low = warning_low
        self._value = 0.0
        self._animated_value = 0.0

        self._animation = QPropertyAnimation(self, b"animated_value")
        self._animation.setDuration(200)

        self.setMinimumSize(200, 60)
        self.setMaximumHeight(80)

    def get_animated_value(self):
        return self._animated_value

    def set_animated_value(self, val):
        self._animated_value = val
        self.update()

    animated_value = pyqtProperty(float, get_animated_value, set_animated_value)

    def set_value(self, value):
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
        margin = 8
        bar_height = 18
        bar_y = h - margin - bar_height
        bar_width = w - 2 * margin

        ratio = (self._animated_value - self._min) / max(self._max - self._min, 1)

        # Nombre y valor
        painter.setPen(QColor(200, 200, 200))
        font = QFont("Segoe UI", 11)
        painter.setFont(font)
        painter.drawText(margin, bar_y - 8, self._name)

        # Valor a la derecha
        is_warning = False
        if self._warning_high is not None and self._animated_value >= self._warning_high:
            is_warning = True
        if self._warning_low is not None and self._animated_value <= self._warning_low:
            is_warning = True

        val_color = QColor("#FF4444") if is_warning else QColor(240, 240, 240)
        painter.setPen(val_color)
        font_bold = QFont("Segoe UI", 12, QFont.Bold)
        painter.setFont(font_bold)
        val_text = f"{self._animated_value:.1f} {self._unit}"
        painter.drawText(
            QRectF(margin, bar_y - 26, bar_width, 20),
            Qt.AlignRight | Qt.AlignVCenter,
            val_text
        )

        # Fondo de la barra
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(50, 50, 50))
        painter.drawRoundedRect(
            QRectF(margin, bar_y, bar_width, bar_height), 4, 4
        )

        # Barra de valor con gradiente
        fill_width = bar_width * ratio
        if fill_width > 0:
            bar_color = QColor("#FF4444") if is_warning else self._color
            gradient = QLinearGradient(margin, 0, margin + fill_width, 0)
            gradient.setColorAt(0, bar_color.lighter(130))
            gradient.setColorAt(1, bar_color)
            painter.setBrush(gradient)
            painter.drawRoundedRect(
                QRectF(margin, bar_y, fill_width, bar_height), 4, 4
            )

        painter.end()
