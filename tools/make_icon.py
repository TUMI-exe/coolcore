"""Generate coolcore/assets/coolcore.ico (multi-size) and a PNG for the README."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
from coolcore.ui.main_window import make_logo_pixmap  # noqa: E402

out = ROOT / "coolcore" / "assets"
images = [make_logo_pixmap(s, dpr=1.0).toImage() for s in (16, 24, 32, 48, 64, 128, 256)]
# Qt's ICO writer stores one image per file; write the 256px PNG and assemble the ICO manually.
import struct, io  # noqa: E402
from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402

blobs = []
for img in images:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    blobs.append((img.width(), bytes(ba.data())))
header = struct.pack("<HHH", 0, 1, len(blobs))
offset = 6 + 16 * len(blobs)
entries, data = b"", b""
for size, png in blobs:
    w = 0 if size >= 256 else size
    entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(png), offset + len(data))
    data += png
(out / "coolcore.ico").write_bytes(header + entries + data)
images[-1].save(str(out / "coolcore.png"))
print("wrote", out / "coolcore.ico")
