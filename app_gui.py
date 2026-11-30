# -*- coding: utf-8 -*-
"""书海阁小说爬虫 GUI 入口。

- 书库/搜索：卡片网格（固定5列）展示，支持过滤、翻页、封面
- 未完成列表：显示中断的书籍及进度，支持断点续传
- 爬取控制：速度设置、输出目录、进度与限流提示
"""
import os
import sys
import datetime

from PySide6.QtCore import Qt, QTimer, QSettings
from PySide6.QtGui import QPixmap, QFont, QColor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QScrollArea, QGridLayout,
    QProgressBar, QTextEdit, QMessageBox, QSplitter, QGroupBox, QSpinBox,
    QDoubleSpinBox, QFileDialog, QFrame, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView,
)

import shuhaige_api as api
import scrape_shuhaige as crawler
from gui_worker import CrawlWorker
from cover_loader import CoverLoader
from browse_worker import BrowseWorker

# Ant Design 风格
PRIMARY = "#1890ff"
PRIMARY_HOVER = "#40a9ff"
TEXT = "#303133"
TEXT_SECONDARY = "#909399"
BORDER = "#d9d9d9"
BG = "#f0f2f5"
SUCCESS = "#52c41a"
WARNING = "#faad14"
CARD_BG = "#ffffff"

STYLE = f"""
QMainWindow, QWidget {{ background: {BG}; color: {TEXT}; font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; font-size: 13px; }}
QLineEdit {{ border: 1px solid {BORDER}; border-radius: 4px; padding: 7px 10px; background: #fff; min-height: 24px; }}
QLineEdit:focus {{ border-color: {PRIMARY}; box-shadow: 0 0 0 2px rgba(24,144,255,0.2); }}
QPushButton {{ background: {PRIMARY}; color: white; border: none; border-radius: 4px; padding: 6px 16px; }}
QPushButton:hover {{ background: {PRIMARY_HOVER}; }}
QPushButton:disabled {{ background: #d9d9d9; color: #fff; }}
QPushButton#secondary {{ background: #fff; color: {TEXT}; border: 1px solid {BORDER}; }}
QPushButton#secondary:hover {{ color: {PRIMARY}; border-color: {PRIMARY}; }}
QPushButton#danger {{ background: #fff; color: #ff4d4f; border: 1px solid #ff4d4f; }}
QComboBox, QSpinBox, QDoubleSpinBox {{ border: 1px solid {BORDER}; border-radius: 4px; padding: 5px 8px; background: #fff; min-height: 24px; selection-background-color: {PRIMARY}; }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {PRIMARY_HOVER}; }}
QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {PRIMARY}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QGroupBox QLabel {{ color: {TEXT}; background: transparent; }}
QLabel#field {{ color: {TEXT_SECONDARY}; font-size: 12px; min-height: 24px; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 6px; background: #fff; margin-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; color: {PRIMARY}; font-weight: bold; }}
QProgressBar {{ border: none; border-radius: 6px; height: 14px; background: #f0f0f0; text-align: center; }}
QProgressBar::chunk {{ background: {PRIMARY}; border-radius: 6px; }}
QTextEdit {{ border: 1px solid {BORDER}; border-radius: 6px; background: #fff; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 6px; background: #fff; top: -1px; }}
QTabBar::tab {{ padding: 8px 22px; background: #fafafa; color: {TEXT}; border: 1px solid {BORDER}; border-bottom: none; border-right: none; }}
QTabBar::tab:first {{ border-top-left-radius: 6px; }}
QTabBar::tab:last {{ border-right: 1px solid {BORDER}; border-top-right-radius: 6px; }}
QTabBar::tab:selected {{ color: {PRIMARY}; background: #fff; border-bottom: 2px solid #fff; font-weight: bold; }}
QTabBar::tab:!selected {{ background: #f0f0f0; color: {TEXT_SECONDARY}; }}
QTableWidget {{ border: 1px solid {BORDER}; border-radius: 6px; gridline-color: #f0f0f0; background: #fff; }}
QHeaderView::section {{ background: #fafafa; border: none; border-right: 1px solid {BORDER}; border-bottom: 2px solid {BORDER}; padding: 8px 6px; font-weight: bold; color: {TEXT}; }}
QHeaderView::section:last {{ border-right: none; }}
QLabel#hint {{ color: {TEXT_SECONDARY}; font-size: 12px; }}
QLabel#rate {{ color: {WARNING}; font-weight: bold; }}
QLabel#title {{ color: {PRIMARY}; font-size: 18px; font-weight: bold; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 8px; background: transparent; }}
QScrollBar::handle:vertical {{ background: #d9d9d9; border-radius: 4px; }}
"""

COLS = 5       # 固定一行5列
CARD_W = 150
CARD_H = 205


class BookCard(QFrame):
    """书籍卡片：封面 + 书名 + 作者 + 状态"""
    def __init__(self, book):
        super().__init__()
        self.setFixedSize(CARD_W, CARD_H)
        self.setStyleSheet(f"""
            QFrame {{ background: {CARD_BG}; border: 1px solid {BORDER}; border-radius: 8px; }}
            QFrame:hover {{ border-color: {PRIMARY}; }}
        """)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 8)
        v.setSpacing(6)

        self.cover = QLabel()
        self.cover.setFixedSize(96, 128)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setStyleSheet("background: #f5f5f5; border-radius: 4px;")
        ph = QPixmap(96, 128)
        ph.fill(QColor("#f0f0f0"))
        self.cover.setPixmap(ph)
        cov_wrap = QHBoxLayout()
        cov_wrap.addStretch()
        cov_wrap.addWidget(self.cover)
        cov_wrap.addStretch()
        v.addLayout(cov_wrap)

        title = QLabel(book["title"])
        title.setAlignment(Qt.AlignHCenter)
        title.setFont(QFont("Microsoft YaHei", 9, QFont.Bold))
        title.setWordWrap(True)
        title.setFixedHeight(30)
        v.addWidget(title)

        meta = QLabel(f"{book.get('author','')} · {book.get('status','')}")
        meta.setAlignment(Qt.AlignHCenter)
        meta.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        v.addWidget(meta)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("书海阁小说爬虫")
        self.resize(1320, 900)
        self.setStyleSheet(STYLE)

        self.session = api.create_session()
        self.mode = "library"
        self.page = 1
        self.search_id = None
        self.books = []
        self.worker = None
        self.browse_worker = None
        self.cover_loaders = []
        # 设置持久化（写入用户配置目录，不随 exe 重启丢失）
        self.settings = QSettings("ShuhaigeCrawler", "Settings")

        self._build_ui()
        self._restore_settings()
        self.load_library()
        self.refresh_unfinished()
        # 窗口显示后按 4:1 设置书库/详情宽度
        QTimer.singleShot(0, self._apply_split_ratio)

    def _restore_settings(self):
        """恢复上次保存的爬取设置"""
        self.spin_workers.setValue(int(self.settings.value("workers", 2)))
        self.spin_delay.setValue(float(self.settings.value("delay", 0.5)))
        self.edt_output.setText(str(self.settings.value("output_dir", "")))

    def _save_settings(self):
        """保存当前爬取设置"""
        self.settings.setValue("workers", self.spin_workers.value())
        self.settings.setValue("delay", self.spin_delay.value())
        self.settings.setValue("output_dir", self.edt_output.text().strip())

    @staticmethod
    def _field(text):
        """统一的字段名标签样式（浅灰、无背景、清爽）"""
        lab = QLabel(text)
        lab.setObjectName("field")
        return lab

    def _apply_split_ratio(self):
        total = self.browse_splitter.width()
        if total > 0:
            self.browse_splitter.setSizes([int(total * 4 / 5), int(total / 5)])

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(18, 12, 18, 12)
        v.setSpacing(10)

        # 顶部
        top = QHBoxLayout()
        logo = QLabel("书海阁小说爬虫")
        logo.setObjectName("title")
        top.addWidget(logo)
        top.addStretch()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("输入书名搜索，例如：斗破苍穹")
        self.search_box.setFixedWidth(340)
        self.search_box.returnPressed.connect(self.do_search)
        btn_search = QPushButton("搜索")
        btn_search.clicked.connect(self.do_search)
        btn_home = QPushButton("书库首页")
        btn_home.setObjectName("secondary")
        btn_home.clicked.connect(self.show_library)
        top.addWidget(self.search_box)
        top.addWidget(btn_search)
        top.addWidget(btn_home)
        v.addLayout(top)

        # 标签页：书库 / 未完成
        self.tabs = QTabWidget()
        self.tab_browse = QWidget()
        self.tab_unfinished = QWidget()
        self.tabs.addTab(self.tab_browse, "书库 / 搜索")
        self.tabs.addTab(self.tab_unfinished, "未完成列表")
        v.addWidget(self.tabs, 1)

        self._build_browse_tab()
        self._build_unfinished_tab()

        # 爬取控制
        ctrl = QGroupBox("爬取控制")
        cl = QVBoxLayout()
        row1 = QHBoxLayout()
        row1.addWidget(self._field("选中书籍:"))
        self.lbl_selected = QLabel("未选择")
        self.lbl_selected.setStyleSheet(f"color: {PRIMARY}; font-weight: bold; background: transparent;")
        row1.addWidget(self.lbl_selected)
        row1.addWidget(self._field("book_id:"))
        self.lbl_bookid = QLabel("-")
        self.lbl_bookid.setStyleSheet("background: transparent;")
        row1.addWidget(self.lbl_bookid)
        row1.addStretch()
        self.btn_crawl = QPushButton("开始爬取")
        self.btn_crawl.clicked.connect(self.start_crawl)
        self.btn_stop = QPushButton("停止")
        self.btn_stop.setObjectName("secondary")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_crawl)
        row1.addWidget(self.btn_crawl)
        row1.addWidget(self.btn_stop)
        cl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(self._field("并发数:"))
        self.spin_workers = QSpinBox()
        self.spin_workers.setRange(1, 8)
        self.spin_workers.setValue(2)
        self.spin_workers.setFixedWidth(64)
        row2.addWidget(self.spin_workers)
        row2.addWidget(self._field("间隔(秒):"))
        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setRange(0.2, 10.0)
        self.spin_delay.setSingleStep(0.1)
        self.spin_delay.setValue(0.5)
        self.spin_delay.setFixedWidth(72)
        row2.addWidget(self.spin_delay)
        row2.addSpacing(16)
        row2.addWidget(self._field("输出目录:"))
        self.edt_output = QLineEdit()
        self.edt_output.setPlaceholderText("留空则使用项目 output/ 目录")
        self.btn_browse = QPushButton("选择")
        self.btn_browse.setObjectName("secondary")
        self.btn_browse.clicked.connect(self.choose_output)
        self.btn_open = QPushButton("打开目录")
        self.btn_open.setObjectName("secondary")
        self.btn_open.clicked.connect(self.open_output)
        row2.addWidget(self.edt_output, 1)
        row2.addWidget(self.btn_browse)
        row2.addWidget(self.btn_open)
        cl.addLayout(row2)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        cl.addWidget(self.progress)
        self.lbl_progress = QLabel("就绪")
        self.lbl_progress.setObjectName("hint")
        cl.addWidget(self.lbl_progress)
        self.lbl_rate = QLabel("")
        self.lbl_rate.setObjectName("rate")
        self.lbl_rate.setWordWrap(True)
        self.lbl_rate.setVisible(False)  # 平时隐藏，限流时才显示
        cl.addWidget(self.lbl_rate)
        ctrl.setLayout(cl)
        v.addWidget(ctrl)

    def _build_browse_tab(self):
        lay = QVBoxLayout(self.tab_browse)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        self.filter_box = QGroupBox("书库筛选")
        fl = QHBoxLayout()
        self.cmb_sort = QComboBox()
        for value, label in api.SORT_OPTIONS:
            self.cmb_sort.addItem(label, value)
        self.cmb_category = QComboBox()
        for value, label in api.CATEGORY_OPTIONS:
            self.cmb_category.addItem(label, value)
        self.cmb_status = QComboBox()
        for value, label in api.STATUS_OPTIONS:
            self.cmb_status.addItem(label, value)
        btn_filter = QPushButton("应用筛选")
        btn_filter.clicked.connect(self.apply_filter)
        for text, widget in [
            ("排序:", self.cmb_sort), ("分类:", self.cmb_category), ("状态:", self.cmb_status)
        ]:
            lab = QLabel(text)
            lab.setObjectName("field")
            fl.addWidget(lab)
            fl.addWidget(widget)
            fl.addSpacing(8)
        fl.addWidget(btn_filter)
        fl.addStretch()
        self.filter_box.setLayout(fl)
        lay.addWidget(self.filter_box)

        # 卡片网格 + 详情
        splitter = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.cards_container = QWidget()
        self.grid = QGridLayout(self.cards_container)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.scroll.setWidget(self.cards_container)
        lv.addWidget(self.scroll)
        splitter.addWidget(left)

        # 加载遮罩：覆盖在卡片区上方，异步请求期间显示
        self.loading_overlay = QWidget(left)
        self.loading_overlay.setStyleSheet(
            f"background: rgba(255,255,255,0.92); border-radius: 8px;"
        )
        lov = QVBoxLayout(self.loading_overlay)
        lov.setAlignment(Qt.AlignCenter)
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)  # indeterminate：来回滚动的忙碌动画
        self.loading_bar.setFixedWidth(260)
        self.loading_bar.setTextVisible(False)
        lov.addWidget(self.loading_bar)
        self.loading_label = QLabel("正在加载...")
        self.loading_label.setAlignment(Qt.AlignCenter)
        self.loading_label.setStyleSheet(f"color: {PRIMARY}; font-size: 14px; margin-top: 12px;")
        lov.addWidget(self.loading_label)
        self.loading_overlay.hide()

        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择一本书查看详情")
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)  # 书库:详情 = 4:1
        self.browse_splitter = splitter
        # QTextEdit 默认最小宽度较大，压小以便 4:1 生效
        self.detail.setMinimumWidth(180)
        lay.addWidget(splitter, 1)

        page_bar = QHBoxLayout()
        self.btn_prev = QPushButton("上一页")
        self.btn_prev.setObjectName("secondary")
        self.btn_prev.clicked.connect(self.prev_page)
        self.lbl_page = QLabel("第 1 页")
        self.btn_next = QPushButton("下一页")
        self.btn_next.setObjectName("secondary")
        self.btn_next.clicked.connect(self.next_page)
        page_bar.addStretch()
        page_bar.addWidget(self.btn_prev)
        page_bar.addWidget(self.lbl_page)
        page_bar.addWidget(self.btn_next)
        page_bar.addStretch()
        lay.addLayout(page_bar)

    def _build_unfinished_tab(self):
        lay = QVBoxLayout(self.tab_unfinished)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        head = QHBoxLayout()
        tip = QLabel("中断的书籍会显示在这里，点击「继续下载」自动断点续传")
        tip.setObjectName("hint")
        head.addWidget(tip)
        head.addStretch()
        btn_refresh = QPushButton("刷新列表")
        btn_refresh.setObjectName("secondary")
        btn_refresh.clicked.connect(self.refresh_unfinished)
        head.addWidget(btn_refresh)
        lay.addLayout(head)

        self.uf_table = QTableWidget()
        self.uf_table.setColumnCount(6)
        self.uf_table.setHorizontalHeaderLabels(
            ["书名", "book_id", "进度", "章节数", "最后爬取章节", "操作"]
        )
        header = self.uf_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)       # 书名
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.setSectionResizeMode(4, QHeaderView.Stretch)       # 最后章节
        header.setSectionResizeMode(5, QHeaderView.Fixed)
        self.uf_table.setColumnWidth(1, 100)   # book_id
        self.uf_table.setColumnWidth(2, 70)    # 进度
        self.uf_table.setColumnWidth(3, 85)    # 章节数
        self.uf_table.setColumnWidth(5, 100)   # 操作
        self.uf_table.verticalHeader().setVisible(False)
        self.uf_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.uf_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.uf_table.setAlternatingRowColors(True)
        self.uf_table.setShowGrid(True)
        lay.addWidget(self.uf_table, 1)

    # ---------- 书库/搜索 ----------
    def show_library(self):
        self.mode = "library"
        self.page = 1
        self.search_id = None
        self.filter_box.setVisible(True)
        self.tabs.setCurrentWidget(self.tab_browse)
        self.load_library()

    def _show_loading(self, text="正在加载..."):
        """显示卡片区加载遮罩"""
        self.scroll.setEnabled(False)
        self.loading_label.setText(text)
        geo = self.scroll.geometry()
        self.loading_overlay.setGeometry(0, 0, geo.width(), geo.height())
        self.loading_overlay.raise_()
        self.loading_overlay.show()

    def _hide_loading(self):
        self.loading_overlay.hide()
        self.scroll.setEnabled(True)

    def _start_browse(self, worker, success_msg):
        """启动异步浏览请求并显示加载动画"""
        # 若上一次请求还在跑，先停掉
        if self.browse_worker and self.browse_worker.isRunning():
            self.browse_worker.terminate()
            self.browse_worker.wait(200)
        self.browse_worker = worker
        self._show_loading("正在加载书库..." if worker.kind == "library" else "正在搜索...")

        def on_result(books, sid, err):
            self._hide_loading()
            if err:
                label = "搜索失败" if worker.kind in ("search", "search_page") else "加载失败"
                QMessageBox.warning(self, label, f"{label}：{err}")
                self._set_status(label)
                return
            self.books = books
            if worker.kind == "search":
                self.search_id = sid
            self._fill_cards()
            self._set_status(success_msg(len(books)))

        worker.result.connect(on_result)
        worker.finished_all.connect(self._hide_loading)
        worker.start()

    def load_library(self):
        self._set_status("正在加载书库...")
        worker = BrowseWorker(
            self.session, "library",
            sort=self.cmb_sort.currentData(),
            category=self.cmb_category.currentData(),
            status=self.cmb_status.currentData(),
            page=self.page,
        )
        self._start_browse(
            worker, lambda n: f"书库加载完成，共 {n} 本"
        )

    def apply_filter(self):
        self.mode = "library"
        self.page = 1
        self.load_library()

    def do_search(self):
        kw = self.search_box.text().strip()
        if not kw:
            QMessageBox.information(self, "提示", "请输入搜索关键词")
            return
        self.mode = "search"
        self.page = 1
        self.filter_box.setVisible(False)
        self.tabs.setCurrentWidget(self.tab_browse)
        self._set_status(f"正在搜索「{kw}」...")
        worker = BrowseWorker(
            self.session, "search", page=self.page, keyword=kw
        )
        self._start_browse(
            worker,
            lambda n: (f"搜索「{kw}」完成，共 {n} 本" if n
                       else "未找到结果或搜索接口暂时不可用，请重试"),
        )

    def _fill_cards(self):
        # 清空布局
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self.cover_loaders.clear()

        for i, b in enumerate(self.books):
            row, col = divmod(i, COLS)
            card = BookCard(b)
            card.mousePressEvent = lambda e, bk=b: self.on_card_click(bk)
            self.grid.addWidget(card, row, col)
            if b.get("cover"):
                loader = CoverLoader(i, b["cover"])
                loader.loaded.connect(self.on_cover_loaded)
                self.cover_loaders.append(loader)
                loader.start()
        self.lbl_page.setText(f"第 {self.page} 页")

    def on_card_click(self, book):
        self.lbl_selected.setText(book["title"])
        self.lbl_bookid.setText(book["book_id"])
        self.detail.setHtml(
            f"<h2 style='color:{PRIMARY}'>{book['title']}</h2>"
            f"<p><b>作者：</b>{book.get('author','')}　<b>分类：</b>{book.get('category','')}　"
            f"<b>状态：</b>{book.get('status','')}</p>"
            f"<p><b>book_id：</b>{book['book_id']}</p>"
            f"<p><b>最新章节：</b>{book.get('latest','')}</p>"
            f"<p><b>简介：</b><br>{book.get('intro','')}</p>"
        )

    def on_cover_loaded(self, row, pixmap):
        # 按 grid 位置找到对应 card
        item = self.grid.itemAtPosition(row // COLS, row % COLS)
        if item and item.widget():
            item.widget().cover.setPixmap(pixmap)

    def next_page(self):
        self.page += 1
        self._reload_page()

    def prev_page(self):
        if self.page > 1:
            self.page -= 1
            self._reload_page()

    def _reload_page(self):
        if self.mode == "search" and self.search_id:
            self._set_status(f"正在加载第 {self.page} 页...")
            worker = BrowseWorker(
                self.session, "search_page", page=self.page, search_id=self.search_id
            )
            self._start_browse(
                worker, lambda n: f"第 {self.page} 页，共 {n} 本"
            )
        else:
            self.load_library()

    # ---------- 未完成列表 ----------
    def refresh_unfinished(self):
        books = crawler.get_unfinished_books()
        self.uf_table.setRowCount(0)
        for b in books:
            r = self.uf_table.rowCount()
            self.uf_table.insertRow(r)
            total = b["total"]
            pct = f"{b['done']*100//total}%" if total else "?"
            self.uf_table.setItem(r, 0, QTableWidgetItem(b["title"]))
            self.uf_table.setItem(r, 1, QTableWidgetItem(b["book_id"]))
            self.uf_table.setItem(r, 2, QTableWidgetItem(pct))
            self.uf_table.setItem(r, 3, QTableWidgetItem(f"{b['done']}/{total or '?'}"))
            self.uf_table.setItem(r, 4, QTableWidgetItem(b["last_chapter"]))
            btn = QPushButton("继续下载")
            btn.clicked.connect(lambda _, bid=b["book_id"], t=b["title"]: self.resume_book(bid, t))
            self.uf_table.setCellWidget(r, 5, btn)

    def resume_book(self, book_id, title):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "提示", "正在爬取中，请先停止")
            return
        self.lbl_selected.setText(title)
        self.lbl_bookid.setText(book_id)
        self.tabs.setCurrentWidget(self.tab_browse)
        self.start_crawl()

    # ---------- 输出目录 ----------
    def choose_output(self):
        d = QFileDialog.getExistingDirectory(self, "选择输出目录")
        if d:
            self.edt_output.setText(d)

    def open_output(self):
        path = self.edt_output.text().strip() or os.path.join(os.getcwd(), "output")
        if not os.path.exists(path):
            os.makedirs(path, exist_ok=True)
        try:
            os.startfile(path)
        except Exception as e:
            QMessageBox.warning(self, "打开失败", f"无法打开目录：{e}")

    # ---------- 爬取 ----------
    def start_crawl(self):
        book_id = self.lbl_bookid.text().strip()
        if not book_id or book_id == "-":
            QMessageBox.information(self, "提示", "请先选择一本书")
            return
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "提示", "正在爬取中，请先停止")
            return
        self._save_settings()
        self.progress.setValue(0)
        self.lbl_rate.setText("")
        self.lbl_rate.setVisible(False)
        self._set_status(f"准备爬取《{self.lbl_selected.text()}》...")
        output_dir = self.edt_output.text().strip() or None
        if output_dir:
            try:
                os.makedirs(output_dir, exist_ok=True)
            except OSError as e:
                QMessageBox.warning(self, "输出目录不可用", f"无法创建输出目录：{e}")
                return
        self.worker = CrawlWorker(
            book_id,
            workers=self.spin_workers.value(),
            delay=self.spin_delay.value(),
            output_dir=output_dir,
        )
        self.worker.status.connect(self._set_status)
        self.worker.progress.connect(self.on_progress)
        self.worker.rate_limit.connect(self.on_rate_limit)
        self.worker.stopped_ok.connect(self.on_crawl_stopped)
        self.worker.finished_ok.connect(self.on_crawl_done)
        self.worker.failed.connect(self.on_crawl_failed)
        self.worker.start()
        self.btn_crawl.setEnabled(False)
        self.btn_stop.setEnabled(True)

    def _set_status(self, text):
        self.lbl_progress.setText(text)

    def on_progress(self, done, total, title, pages):
        pct = int(done * 100 / total) if total else 0
        self.progress.setValue(pct)
        self.lbl_progress.setText(f"{done}/{total} · {title}" + (f" (+{pages}页)" if pages else ""))

    def on_rate_limit(self, text):
        self.lbl_rate.setText("⚠ " + text)
        self.lbl_rate.setVisible(True)

    def on_crawl_done(self, data):
        self.progress.setValue(100)
        self.lbl_rate.setVisible(False)
        self._set_status(
            f"完成：{data.get('success',0)}/{data.get('total',0)} 章成功，失败 {data.get('failed',0)} 章"
        )
        self.btn_crawl.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.refresh_unfinished()
        QMessageBox.information(
            self, "爬取完成",
            f"《{data.get('title','')}》爬取完成\n"
            f"成功 {data.get('success',0)} / {data.get('total',0)} 章\n"
            f"输出：{data.get('output','')}",
        )

    def on_crawl_stopped(self, data):
        done, total = data.get("done", 0), data.get("total", 0)
        title = data.get("title", "")
        self.progress.setValue(int(done * 100 / total) if total else 0)
        self.lbl_rate.setVisible(False)
        self._set_status(f"爬取中断：已下载 {done}/{total} 章，缓存已保留，可在未完成列表续传")
        self.btn_crawl.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.refresh_unfinished()
        QMessageBox.information(
            self, "爬取中断",
            f"《{title}》爬取已中断\n"
            f"已下载 {done} / {total} 章\n"
            f"缓存已保留，可在「未完成列表」点击继续下载续传",
        )

    def on_crawl_failed(self, msg):
        self._set_status(f"爬取失败：{msg}")
        self.btn_crawl.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.refresh_unfinished()
        QMessageBox.warning(self, "爬取失败", msg)

    def stop_crawl(self):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self._set_status("正在停止...")
            self.btn_stop.setEnabled(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.loading_overlay.isVisible():
            geo = self.scroll.geometry()
            self.loading_overlay.setGeometry(0, 0, geo.width(), geo.height())

    def closeEvent(self, event):
        self._save_settings()
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        if self.browse_worker and self.browse_worker.isRunning():
            self.browse_worker.terminate()
            self.browse_worker.wait(300)
        for loader in self.cover_loaders:
            if loader.isRunning():
                loader.wait(300)
        event.accept()


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
