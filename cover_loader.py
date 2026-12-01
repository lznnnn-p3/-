# -*- coding: utf-8 -*-
"""异步加载书籍封面缩略图（QThread + 信号），避免阻塞 UI。"""
from io import BytesIO

import requests
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QPixmap


class CoverLoader(QThread):
    loaded = Signal(int, object)  # row, QPixmap

    def __init__(self, row, url, width=90, height=120, parent=None):
        super().__init__(parent)
        self.row = row
        self.url = url
        self.width = width
        self.height = height
        self._cancelled = False

    def cancel(self):
        """请求取消：线程在检查点自行退出，不强杀。"""
        self._cancelled = True

    def run(self):
        if self._cancelled:
            return
        try:
            r = requests.get(self.url, timeout=12, headers={
                "User-Agent": "Mozilla/5.0 Chrome/120.0.0.0 Safari/537.36",
                "Referer": "https://m.shuhaige.net/",
            })
            if self._cancelled:
                return
            pix = QPixmap()
            if r.status_code == 200 and pix.loadFromData(BytesIO(r.content).read()):
                pix = pix.scaled(
                    self.width, self.height,
                    Qt.KeepAspectRatio, Qt.SmoothTransformation,
                )
                if not self._cancelled:
                    self.loaded.emit(self.row, pix)
        except Exception:
            pass
