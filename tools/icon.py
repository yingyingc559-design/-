from PySide6.QtSvg import QSvgRenderer
from PySide6.QtGui import QImage, QPainter
from PySide6.QtCore import Qt
from PIL import Image
from pathlib import Path
import io
from PySide6.QtCore import QBuffer, QIODevice

r = QSvgRenderer("src/ra_ui/resources/atlas.svg")
assert r.isValid()
im = QImage(256, 256, QImage.Format.Format_ARGB32)
im.fill(Qt.GlobalColor.transparent)
p = QPainter(im)
r.render(p)
p.end()
b = QBuffer()
b.open(QIODevice.OpenModeFlag.WriteOnly)
assert im.save(b, "PNG")
Image.open(io.BytesIO(bytes(b.data()))).save(
    "packaging/atlas.ico", sizes=[(i, i) for i in (16, 24, 32, 48, 64, 128, 256)]
)
