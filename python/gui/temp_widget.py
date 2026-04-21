"""Widget de termometro vertical para temperaturas."""

from PyQt5.QtWidgets import QWidget
from PyQt5.QtCore import Qt, QRectF, QPropertyAnimation, pyqtProperty
from PyQt5.QtGui import QPainter, QColor, QFont, QLinearGradient


class TempWidget(QWidget):
    """Termometro vertical con gradiente azul-verde-rojo."""

    def __init__(self, name="", unit="\u00b0C", min_val=-40, max_val=215,
                 color="#FF6B35", warning_high=None, parent=None):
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

        self.setMinimumSize(80, 150)
        self.setMaximumWidth(120)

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

    def _temp_color(self, value):
        """Color basado en temperatura: azul (frio) -> verde (normal) -> rojo (caliente)."""
        ratio = (value - self._min) / max(self._max - self._min, 1)
        if ratio < 0.3:
            # Azul a verde
            t = ratio / 0.3
            r = int(30 * (1 - t) + 46 * t)
            g = int(100 * (1 - t) + 204 * t)
            b = int(220 * (1 - t) + 113 * t)
        elif ratio < 0.6:
            # Verde a amarillo
            t = (ratio - 0.3) / 0.3
            r = int(46 * (1 - t) + 230 * t)
            g = int(204 * (1 - t) + 195 * t)
            b = int(113 * (1 - t) + 50 * t)
        else:
            # Amarillo a rojo
            t = (ratio - 0.6) / 0.4
            r = int(230 * (1 - t) + 230 * t)
            g = int(195 * (1 - t) + 57 * t)
            b = int(50 * (1 - t) + 70 * t)
        return QColor(r, g, b)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()

        # Nombre arriba
        painter.setPen(QColor(200, 200, 200))
        font_name = QFont("Segoe UI", 10)
        painter.setFont(font_name)
        painter.drawText(QRectF(0, 4, w, 20), Qt.AlignCenter, self._name)

        # Valor numerico
        is_warning = (self._warning_high is not None and
                      self._animated_value >= self._warning_high)
        val_color = QColor("#FF4444") if is_warning else QColor(240, 240, 240)
        painter.setPen(val_color)
        font_val = QFont("Segoe UI", 16, QFont.Bold)
        painter.setFont(font_val)
        val_text = f"{int(self._animated_value)}{self._unit}"
        painter.drawText(QRectF(0, 24, w, 28), Qt.AlignCenter, val_text)

        # Barra vertical del termometro
        bar_x = w / 2 - 10
        bar_top = 58
        bar_bottom = h - 12
        bar_width = 20
        bar_height = bar_bottom - bar_top

        # Fondo
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(50, 50, 50))
        painter.drawRoundedRect(
            QRectF(bar_x, bar_top, bar_width, bar_height), 6, 6
        )

        # Relleno
        ratio = (self._animated_value - self._min) / max(self._max - self._min, 1)
        fill_height = bar_height * ratio
        if fill_height > 0:
            fill_top = bar_bottom - fill_height
            fill_color = self._temp_color(self._animated_value)
            gradient = QLinearGradient(0, bar_bottom, 0, fill_top)
            gradient.setColorAt(0, fill_color)
            gradient.setColorAt(1, fill_color.lighter(140))
            painter.setBrush(gradient)
            painter.drawRoundedRect(
                QRectF(bar_x, fill_top, bar_width, fill_height), 6, 6
            )

        painter.end()
