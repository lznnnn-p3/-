# -*- coding: utf-8 -*-
"""在线阅读的异步线程：分页加载目录 / 加载章节正文，并预加载后续章节。

注意：QThread 必须被外部持有引用，直到线程真正结束，
否则 Python GC 回收对象时会在 Qt 侧触发
"QThread: Destroyed while thread is still running" 并导致进程崩溃。
"""
from PySide6.QtCore import QThread, Signal

import online_reader as reader


class DirectoryPageWorker(QThread):
    """异步获取一页目录（每页 50 章），供目录栏按需加载。"""
    ok = Signal(str, list, bool, int, int)   # title, chapters, has_more, total_pages, total_chapters
    failed = Signal(int, str)       # page, error

    def __init__(self, book_id, page=1, parent=None):
        super().__init__(parent)
        self.book_id = book_id
        self.page = page

    def run(self):
        try:
            title, chapters, has_more, total_pages, total_chapters = (
                reader.get_directory_page(self.book_id, self.page)
            )
            if not chapters:
                self.failed.emit(self.page, "未找到章节，可能是 book_id 无效或站点不可用")
                return
            self.ok.emit(title, chapters, has_more, total_pages, total_chapters)
        except Exception as e:
            self.failed.emit(self.page, str(e))


class ChapterWorker(QThread):
    """异步加载一章正文；同时预加载后面 N 章到内存缓存。

    prefetch_only=True 时只做预取，不抓当前章、不发信号（用于命中缓存时滑动预取窗口）。

    支持协作式取消：调用 cancel() 后线程在下一个检查点自行退出，
    不会强杀，避免 QThread 析构崩溃。
    """
    ok = Signal(int, str)           # index, text
    failed = Signal(int, str)       # index, error

    def __init__(self, book_id, chapters, index, prefetch=2, parent=None,
                 prefetch_only=False):
        super().__init__(parent)
        self.book_id = book_id
        self.chapters = chapters
        self.index = index
        self.prefetch = prefetch
        self.prefetch_only = prefetch_only
        self._cancelled = False

    def cancel(self):
        """请求取消（线程在检查点自行退出）"""
        self._cancelled = True

    def run(self):
        if self._cancelled:
            return
        if not self.prefetch_only:
            try:
                target = self.chapters[self.index]
                text = reader.fetch_chapter_text(self.book_id, target)
                if self._cancelled:
                    return
                self.ok.emit(self.index, text)
            except Exception as e:
                if not self._cancelled:
                    self.failed.emit(self.index, str(e))
                return

        # 预加载后续章节（下一章、下下章），失败静默忽略
        for nxt in range(self.index + 1, min(self.index + 1 + self.prefetch, len(self.chapters))):
            if self._cancelled:
                return
            next_ch = self.chapters[nxt]
            if next_ch is None:   # 该章所在目录页尚未加载，跳过预取
                continue
            if reader.cache_has(self.book_id, nxt):
                continue
            try:
                reader.fetch_chapter_text(self.book_id, next_ch)
            except Exception:
                break
