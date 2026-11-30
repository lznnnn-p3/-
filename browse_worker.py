# -*- coding: utf-8 -*-
"""书库/搜索的异步加载线程，避免阻塞 UI 以便显示加载动画。"""
from PySide6.QtCore import QThread, Signal

import shuhaige_api as api


class BrowseWorker(QThread):
    """异步请求书库/搜索结果。

    kind: 'library' | 'search' | 'search_page'
    """
    result = Signal(list, str, object)   # books, search_id, error
    finished_all = Signal()

    def __init__(self, session, kind, sort="0", category="0", status="0",
                 page=1, keyword="", search_id=None, parent=None):
        super().__init__(parent)
        self.session = session
        self.kind = kind
        self.sort = sort
        self.category = category
        self.status = status
        self.page = page
        self.keyword = keyword
        self.search_id = search_id

    def run(self):
        books, sid, err = [], None, None
        try:
            if self.kind == "library":
                books = api.get_library(
                    self.session, self.sort, self.category, self.status, self.page
                )
            elif self.kind == "search":
                books, sid = api.search_books(self.session, self.keyword, self.page)
            elif self.kind == "search_page":
                books = api.get_search_page(self.session, self.search_id, self.page)
        except Exception as e:
            err = str(e)
        self.result.emit(books, sid, err)
        self.finished_all.emit()
