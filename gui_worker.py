# -*- coding: utf-8 -*-
"""GUI 爬取线程：在后台调用 scrape_shuhaige.crawl()，用 Qt 信号上报进度。"""
from PySide6.QtCore import QThread, Signal

import scrape_shuhaige as crawler


class CrawlWorker(QThread):
    status = Signal(str)
    progress = Signal(int, int, str, int)   # done, total, title, pages
    rate_limit = Signal(str)               # 限流提示
    stopped_ok = Signal(dict)              # 用户停止事件数据
    finished_ok = Signal(dict)             # done 事件数据
    failed = Signal(str)

    def __init__(self, book_id, workers=2, delay=0.5, output_dir=None, parent=None):
        super().__init__(parent)
        self.book_id = book_id
        self.workers = workers
        self.delay = delay
        self.output_dir = output_dir
        self._stopping = False

    def run(self):
        def on_event(event, **data):
            # 停止后只放行"停止"事件，其余进度更新忽略；
            # 关键：stopped 必须放行，否则 GUI 收不到通知会一直卡在停止中
            if self._stopping and event != "stopped":
                return
            if event == "status":
                self.status.emit(data.get("text", ""))
            elif event == "progress":
                self.progress.emit(
                    data.get("done", 0), data.get("total", 0),
                    data.get("title", ""), data.get("pages", 0),
                )
            elif event == "rate_limit":
                self.rate_limit.emit(data.get("text", ""))
            elif event == "stopped":
                self.stopped_ok.emit(data)
            elif event == "done":
                self.finished_ok.emit(data)

        crawler.set_notifier(on_event)
        emitted_stopped = [False]

        def mark_stopped(*args):
            emitted_stopped[0] = True

        self.stopped_ok.connect(mark_stopped)
        try:
            crawler.crawl(
                self.book_id,
                workers=self.workers,
                delay=self.delay,
                output=self.output_dir,
            )
        except Exception as e:
            if self._stopping and not emitted_stopped[0]:
                # 停止发生在目录阶段等未发 stopped 的路径，补发一次
                self.stopped_ok.emit({"done": 0, "total": 0, "title": self.book_id})
            elif not self._stopping:
                self.failed.emit(str(e))

    def stop(self):
        self._stopping = True
        crawler.request_stop()
