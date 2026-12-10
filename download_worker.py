# -*- coding: utf-8 -*-
"""「书籍下载」标签页的异步线程：搜索 / 详情 / 文件下载。"""
from pathlib import Path

from PySide6.QtCore import QThread, Signal

import txt808_api as api


class SearchWorker(QThread):
    """异步搜索书籍。"""
    result = Signal(list, object)   # books, error(Exception or None)
    finished_all = Signal()

    def __init__(self, session, keyword, parent=None):
        super().__init__(parent)
        self.session = session
        self.keyword = keyword

    def run(self):
        books, err = [], None
        try:
            books = api.search_books(self.session, self.keyword)
        except Exception as e:
            err = e
        self.result.emit(books, err)
        self.finished_all.emit()


class DetailWorker(QThread):
    """异步获取书籍详情与下载页链接。"""
    result = Signal(object, str)  # detail, error
    finished_all = Signal()

    def __init__(self, session, url, parent=None):
        super().__init__(parent)
        self.session = session
        self.url = url

    def run(self):
        detail, err = None, None
        try:
            detail = api.get_detail(self.session, self.url)
        except Exception as e:
            err = str(e)
        self.result.emit(detail, err)
        self.finished_all.emit()


class TXTDownloadWorker(QThread):
    """异步下载 TXT 文件：优先下载地址1，失败回退地址2。"""
    progress = Signal(int)           # 0-100
    finished_one = Signal(str, str)  # filepath, error

    def __init__(self, session, down_url, dest_dir, parent=None):
        super().__init__(parent)
        self.session = session
        self.down_url = down_url
        self.dest_dir = Path(dest_dir)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    @staticmethod
    def _unique_path(path):
        if not path.exists():
            return path
        stem, suffix = path.stem, path.suffix
        i = 1
        while True:
            candidate = path.with_name(f"{stem}_{i}{suffix}")
            if not candidate.exists():
                return candidate
            i += 1

    def run(self):
        last_err = None
        # -1 表示忙碌跑马灯：解析下载页/建立连接阶段进度条也有反馈
        self.progress.emit(-1)
        # 先从下载页解析直链（避免阻塞 UI），再逐个尝试
        try:
            links = api.get_download_links(self.session, self.down_url)
        except Exception as e:
            self.finished_one.emit("", f"获取下载链接失败: {e}")
            return
        if not links:
            self.finished_one.emit("", "未找到下载直链")
            return
        for link in links:
            if self._cancelled:
                break
            path = None
            try:
                target = self._unique_path(self.dest_dir / link["filename"])
                r = self.session.get(
                    link["url"], stream=True, timeout=60,
                    headers={"User-Agent": api.USER_AGENTS[0]},
                )
                r.raise_for_status()
                total = int(r.headers.get("Content-Length", 0))
                if total:
                    self.progress.emit(0)  # 有总长度，切回确定进度模式
                done = 0
                with open(target, "wb") as f:
                    path = target
                    for chunk in r.iter_content(65536):
                        if self._cancelled:
                            break
                        if not chunk:
                            continue
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            self.progress.emit(min(99, int(done * 100 / total)))
                if self._cancelled:
                    break
                self.progress.emit(100)
                self.finished_one.emit(str(target), None)
                return
            except Exception as e:
                last_err = str(e)
                if path is not None:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
                continue
        self.finished_one.emit("", last_err or "已取消下载")
