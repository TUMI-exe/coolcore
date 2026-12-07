"""Developer helper: capture every page to PNG (used for docs / visual QA)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer


def schedule_screenshots(app, out_dir: str, delay_ms: int = 9000):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    from .ui.main_window import NAV
    keys = [k for k, *_ in NAV]

    def shoot(i=0):
        if i >= len(keys):
            app.quit()
            return
        app.window.navigate(keys[i])
        def grab():
            app.window.grab().save(str(out / f"{i + 1:02d}-{keys[i]}.png"))
            shoot(i + 1)
        QTimer.singleShot(1500, grab)

    QTimer.singleShot(delay_ms, shoot)
