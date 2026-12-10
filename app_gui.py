# -*- coding: utf-8 -*-
"""书海阁小说爬虫 GUI 入口。

- 书库/搜索：卡片网格（固定5列）展示，支持过滤、翻页、封面
- 未完成列表：显示中断的书籍及进度，支持断点续传
- 爬取控制：速度设置、输出目录、进度与限流提示
"""
import os
import sys
import time
import datetime

from PySide6.QtCore import Qt, QTimer, QSettings, Signal, QPoint, QEvent, QSize
from PySide6.QtGui import QPixmap, QFont, QColor, QKeySequence, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QComboBox, QScrollArea, QGridLayout,
    QProgressBar, QTextEdit, QMessageBox, QSplitter, QGroupBox, QSpinBox,
    QDoubleSpinBox, QFileDialog, QFrame, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QKeySequenceEdit,
    QListWidget, QListWidgetItem,
)

import shuhaige_api as api
import scrape_shuhaige as crawler
from gui_worker import CrawlWorker
from cover_loader import CoverLoader
from browse_worker import BrowseWorker
from read_worker import DirectoryPageWorker, ChapterWorker
from boss_key import BossKey
import online_reader as reader
import txt808_api as txt_api
from download_worker import SearchWorker, DetailWorker, TXTDownloadWorker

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
QLabel#speed {{ color: {PRIMARY}; font-size: 12px; }}
QLabel#title {{ color: {PRIMARY}; font-size: 18px; font-weight: bold; }}
QKeySequenceEdit {{ border: 1px solid {BORDER}; border-radius: 4px; padding: 5px 8px; background: #fff; min-height: 24px; }}
QToolButton#collapse {{ background: transparent; border: none; color: {TEXT_SECONDARY}; padding: 2px 6px; }}
QToolButton#collapse:hover {{ color: {PRIMARY}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ width: 8px; background: transparent; }}
QScrollBar::handle:vertical {{ background: #d9d9d9; border-radius: 4px; }}
"""

COLS = 5       # 固定一行5列
CARD_W = 150
CARD_H = 205

# 阅读器主题：(背景色, 文字色)
READER_THEMES = {
    "白色": ("#ffffff", "#303133"),
    "米黄": ("#f5f0e1", "#3a3226"),
    "护眼绿": ("#cce8cf", "#2b3a2d"),
    "夜间灰": ("#2b2b2b", "#c8c8c8"),
    "纯黑": ("#141414", "#9e9e9e"),
}
READER_FONT_MIN = 12
READER_FONT_MAX = 32
READER_FONT_DEFAULT = 17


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


class ReaderWindow(QMainWindow):
    """独立阅读窗口：左侧可收纳目录（滚动到底懒加载下一页），右侧正文。"""

    closed = Signal()

    def __init__(self, book_id, title, has_more=True, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"阅读 - {title}")
        self.resize(980, 760)
        self.setStyleSheet(STYLE)
        self.book_id = str(book_id)
        self.book_title = title
        self.chapters = []          # 已加载的全部章节（跨页累积）
        self.index = 0
        self.cover = ""
        self._worker = None
        self._dir_worker = None
        self._workers = []          # 保持 QThread 引用直到线程真正结束
        self._load_seq = 0          # 章节加载序号，用于丢弃过期结果
        self._want_index = None     # 期望加载的章节序号（串行加载用）
        self._want_ok = None
        self._want_fail = None
        self._want_prefetch_only = False
        self._has_more = has_more
        self._loading_dir = False
        self._dir_expanded = True
        self._pending_start = 0
        self._current_page = 0              # 当前目录显示的页码（兼容旧字段）
        self._dir_loaded_pages = []         # 已加载页码，按升序排列（栈式累加）
        self._page_from_index = None        # 续读时按目标章号推算的起始页
        self._total_pages = None            # 目录总页数
        self._total_chapters = 0            # 全书总章数（页面「共X章」）
        # 阅读样式（持久化）
        self._settings = QSettings("ShuhaigeCrawler", "Reader")
        self._font_size = int(self._settings.value("font_size", READER_FONT_DEFAULT))
        self._theme = str(self._settings.value("theme", "白色"))
        if self._theme not in READER_THEMES:
            self._theme = "白色"

        central = QWidget()
        central.setObjectName("readRoot")
        central.setAutoFillBackground(True)
        self.setCentralWidget(central)
        h = QHBoxLayout(central)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # ---------- 左侧目录栏 ----------
        self.dir_panel = QWidget()
        self.dir_panel.setObjectName("dirPanel")
        self.dir_panel.setFixedWidth(230)
        self.dir_panel.setStyleSheet(f"background:#fff; border-right:1px solid {BORDER};")
        dv = QVBoxLayout(self.dir_panel)
        dv.setContentsMargins(8, 8, 4, 8)
        dv.setSpacing(6)
        lbl = QLabel("目录")
        lbl.setStyleSheet(f"color:{TEXT_SECONDARY}; font-size:12px; font-weight:bold;")
        dv.addWidget(lbl)
        self.dir_list = QListWidget()
        # 关闭横向滚动：长标题用省略号截断，避免底部出现横向滚动条和多余空隙
        self.dir_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.dir_list.setTextElideMode(Qt.ElideRight)
        self.dir_list.setWordWrap(False)
        self.dir_list.setStyleSheet(
            "QListWidget { border:none; background:#fff; outline:none; }"
            "QListWidget::item { padding:6px 4px; border-radius:4px; }"
            "QListWidget::item:selected { background:%s; color:#fff; }"
            "QListWidget::item:hover { background:#e6f4ff; color:%s; }"
            % (PRIMARY, TEXT)
        )
        self.dir_list.itemClicked.connect(self._on_dir_clicked)
        self.dir_list.verticalScrollBar().valueChanged.connect(self._on_dir_scroll)
        # 目录不足一屏时滚动条无事件，用滚轮继续加载
        self.dir_list.installEventFilter(self)
        dv.addWidget(self.dir_list, 1)
        # 加载提示标签：平时隐藏，只在出错时显示，避免底部留空白
        self.dir_loading = QLabel("")
        self.dir_loading.setObjectName("hint")
        self.dir_loading.setVisible(False)
        dv.addWidget(self.dir_loading)
        h.addWidget(self.dir_panel)

        # ---------- 右侧阅读区 ----------
        self.read_area = QWidget()
        self.read_area.setObjectName("readArea")
        rv = QVBoxLayout(self.read_area)
        rv.setContentsMargins(16, 10, 16, 10)
        rv.setSpacing(8)

        bar = QHBoxLayout()
        self._bar_labels = []       # 工具栏普通文字标签，随主题改色
        self.btn_toggle_dir = QPushButton("☰")
        self.btn_toggle_dir.setFixedWidth(36)
        self.btn_toggle_dir.setObjectName("secondary")
        self.btn_toggle_dir.setToolTip("收纳/展开目录")
        self.btn_toggle_dir.clicked.connect(self.toggle_dir)
        bar.addWidget(self.btn_toggle_dir)
        self.lbl_book = QLabel(title)
        bar.addWidget(self.lbl_book)
        bar.addStretch()

        # 字号调节
        lab_font = QLabel("字号")
        self._bar_labels.append(lab_font)
        bar.addWidget(lab_font)
        self.btn_font_dec = QPushButton("-")
        self.btn_font_dec.setFixedSize(36, 32)
        self.btn_font_dec.setObjectName("secondary")
        self.btn_font_dec.setToolTip("缩小字号")
        self.btn_font_dec.clicked.connect(lambda: self._set_font_size(self._font_size - 1))
        bar.addWidget(self.btn_font_dec)
        self.lbl_font = QLabel(str(self._font_size))
        self.lbl_font.setFixedWidth(26)
        self.lbl_font.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.lbl_font)
        self.btn_font_inc = QPushButton("+")
        self.btn_font_inc.setFixedSize(36, 32)
        self.btn_font_inc.setObjectName("secondary")
        self.btn_font_inc.setToolTip("放大字号")
        self.btn_font_inc.clicked.connect(lambda: self._set_font_size(self._font_size + 1))
        bar.addWidget(self.btn_font_inc)

        bar.addSpacing(12)
        # 背景色
        lab_theme = QLabel("背景")
        self._bar_labels.append(lab_theme)
        bar.addWidget(lab_theme)
        self.cmb_theme = QComboBox()
        self.cmb_theme.addItems(list(READER_THEMES.keys()))
        self.cmb_theme.setCurrentText(self._theme)
        self.cmb_theme.setFixedWidth(90)
        self.cmb_theme.currentTextChanged.connect(self._set_theme)
        bar.addWidget(self.cmb_theme)

        bar.addSpacing(8)
        self.lbl_status = QLabel("")
        self.lbl_status.setAlignment(Qt.AlignCenter)
        self.lbl_status.setMinimumWidth(64)
        bar.addWidget(self.lbl_status)
        rv.addLayout(bar)

        self.text = QTextEdit()
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QTextEdit.WidgetWidth)
        rv.addWidget(self.text, 1)

        nav = QHBoxLayout()
        self.btn_prev = QPushButton("上一章")
        self.btn_prev.setObjectName("secondary")
        self.btn_prev.clicked.connect(self.prev_chapter)
        self.btn_next = QPushButton("下一章")
        self.btn_next.clicked.connect(self.next_chapter)
        nav.addWidget(self.btn_prev)
        nav.addWidget(self.btn_next)
        nav.addStretch()
        rv.addLayout(nav)

        # 阅读进度条：显示读到哪里
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        rv.addWidget(self.progress)

        h.addWidget(self.read_area, 1)

        # 加载遮罩：覆盖整个窗口（目录栏 + 正文 + 翻章按钮），加载期间阻止操作
        self.read_overlay = QWidget(self.centralWidget())
        self.read_overlay.setStyleSheet("background: rgba(255,255,255,0.82);")
        rov = QVBoxLayout(self.read_overlay)
        rov.setAlignment(Qt.AlignCenter)
        self.read_loading_bar = QProgressBar()
        self.read_loading_bar.setRange(0, 0)
        self.read_loading_bar.setTextVisible(False)
        self.read_loading_bar.setFixedWidth(220)
        rov.addWidget(self.read_loading_bar)
        self.read_loading_label = QLabel("正在加载章节...")
        self.read_loading_label.setAlignment(Qt.AlignCenter)
        self.read_loading_label.setObjectName("hint")
        rov.addWidget(self.read_loading_label)
        self.read_overlay.hide()

        # 所有控件就绪后再应用字号与主题
        self._apply_text_style()

    # ---------- 阅读加载遮罩 ----------
    def _show_read_loading(self, text="正在加载章节..."):
        self.read_loading_label.setText(text)
        self.btn_prev.setEnabled(False)
        self.btn_next.setEnabled(False)
        self.btn_toggle_dir.setEnabled(False)
        self.combo_blocked = True
        geo = self.centralWidget().geometry()
        self.read_overlay.setGeometry(0, 0, geo.width(), geo.height())
        self.read_overlay.raise_()
        self.read_overlay.show()

    def _hide_read_loading(self):
        self.read_overlay.hide()
        self.combo_blocked = False
        self.btn_toggle_dir.setEnabled(True)
        # 翻章按钮可用性由当前章节位置决定
        self.btn_prev.setEnabled(self.index > 0)
        self.btn_next.setEnabled(
            self.index < len(self.chapters) - 1 or self._has_more
        )

    def eventFilter(self, obj, event):
        """捕获目录列表的滚轮事件：内容不足一屏时也能向上/向下加载。"""
        if obj is self.dir_list and event.type() == QEvent.Wheel:
            self._on_dir_wheel(event)
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.read_overlay.isVisible():
            geo = self.centralWidget().geometry()
            self.read_overlay.setGeometry(0, 0, geo.width(), geo.height())

    # ---------- 目录加载（按页） ----------
    PAGE_SIZE = 50

    def load_first_page(self):
        """首次打开：续读时只加载目标章所在页，否则加载第1页。"""
        start = max(0, int(self._pending_start or 0))
        page = start // self.PAGE_SIZE + 1
        # 续读目标页记录下来，用于加载后定位
        self._page_from_index = page
        self._load_dir_page(page)

    def jump_to(self, index):
        """跳转到指定章号：加载对应目录页后定位。"""
        index = max(0, int(index))
        page = index // self.PAGE_SIZE + 1
        if self._chapter_ready(index):
            if index != self.index:
                self._load(index)
            return
        self._pending_start = index
        self._page_from_index = page
        self._load_dir_page(page)

    def _chapter_ready(self, index):
        return (index < len(self.chapters) and self.chapters[index] is not None)

    def _load_dir_page(self, page, side="bottom"):
        """加载指定页目录（每页50章），结果累加到目录栈。

        side: "bottom" 向下加载（占位提示放在列表末尾）；
              "top"    向上加载（占位提示放在列表开头）。
        """
        if self._loading_dir:
            return
        if page in self._dir_loaded_pages:
            self._select_current_row(scroll=True)
            return
        self._loading_dir = True
        self._loading_side = side
        self._show_loading_placeholder(side)
        worker = DirectoryPageWorker(self.book_id, page)
        worker.ok.connect(
            lambda t, chs, more, total, total_ch, p=page:
                self._on_dir_ok(t, chs, more, p, total, total_ch)
        )
        worker.failed.connect(self._on_dir_failed)
        worker.finished.connect(lambda w=worker: self._release_worker(w))
        self._workers.append(worker)
        self._dir_worker = worker
        worker.start()

    LOADING_MARKER = -1

    def _show_loading_placeholder(self, side):
        """在列表顶部/底部插入「正在加载中...」占位项。"""
        item = QListWidgetItem("  正在加载中...")
        item.setData(Qt.UserRole, self.LOADING_MARKER)
        item.setFlags(Qt.NoItemFlags)          # 不可选中/点击
        # 左对齐：目录标题过长时会出现横向滚动，居中会被挤出可视区
        item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        # 固定在列宽内，避免参与横向撑宽
        item.setSizeHint(QSize(self.dir_list.width() - 16, 30))
        if side == "top":
            self.dir_list.insertItem(0, item)
        else:
            self.dir_list.addItem(item)

    def _remove_loading_placeholder(self):
        """移除加载占位项。"""
        for i in range(self.dir_list.count() - 1, -1, -1):
            if self.dir_list.item(i).data(Qt.UserRole) == self.LOADING_MARKER:
                self.dir_list.takeItem(i)

    def _on_dir_ok(self, title, chapters, has_more, page, total_pages=0,
                   total_chapters=0):
        self._loading_dir = False
        self._remove_loading_placeholder()
        self._has_more = has_more
        if title:
            self.book_title = title
            self.lbl_book.setText(title)
        # 目录页直接给出总页数与「共X章」准确总数
        if total_pages:
            self._total_pages = total_pages
        if total_chapters:
            self._total_chapters = total_chapters

        # 把本页章节写入 chapters 对应位置（稀疏填充）
        base = (page - 1) * self.PAGE_SIZE
        if len(self.chapters) < base + len(chapters):
            self.chapters.extend([None] * (base + len(chapters) - len(self.chapters)))
        for i, ch in enumerate(chapters):
            idx = base + i
            ch["index"] = idx
            self.chapters[idx] = ch

        # 记录已加载页并保持升序（栈式累加）
        is_new = page not in self._dir_loaded_pages
        if is_new:
            self._dir_loaded_pages.append(page)
            self._dir_loaded_pages.sort()
        self._current_page = page

        # 渲染目录：以当前视口顶部项为锚点，保证视觉位置不跳
        self._render_dir_list()

        # 续读定位：目标章在本页则加载正文
        target = getattr(self, "_pending_start", 0)
        if target and self._chapter_ready(target):
            self._pending_start = 0
            self._page_from_index = None
            self._load(target)
        elif page == 1 and not target and chapters and self.index == 0 \
                and not self.text.toPlainText().strip():
            # 普通打开：加载第1章
            self._load(0)

    def _dir_anchor(self):
        """取当前视口顶部可见项，作为重建列表后的定位锚点。

        返回 (anchor_index, offset)，offset 为该项顶部距视口顶部的像素距离。
        取不到时返回 (None, 0)。
        """
        top_row = self.dir_list.indexAt(QPoint(0, 0)).row()
        if top_row < 0:
            # 视口顶部无项（滚动在项之间），退而取前一行
            top_row = max(0, self.dir_list.indexAt(QPoint(0, 1)).row())
        if top_row < 0 or top_row >= self.dir_list.count():
            return None, 0
        item = self.dir_list.item(top_row)
        anchor_index = item.data(Qt.UserRole)
        if anchor_index == self.LOADING_MARKER:
            return None, 0
        offset = self.dir_list.visualItemRect(item).top()
        return anchor_index, offset

    def _render_dir_list(self):
        """按已加载页顺序渲染全部章节（栈式累加，不替换已有内容）。

        关键：以渲染前视口顶部项为锚点，渲染后把它还原到相同视觉位置，
        这样新内容只在下方（追加）或上方（前插）自然延伸，不会跳到最上/最下。
        """
        if getattr(self, "_showing_dir", False):
            return
        self._showing_dir = True

        anchor_index, anchor_offset = self._dir_anchor()
        sb = self.dir_list.verticalScrollBar()
        old_value = sb.value()
        # 临时断开滚动信号，避免重建列表时触发翻页
        try:
            sb.valueChanged.disconnect(self._on_dir_scroll)
        except Exception:
            pass

        self.dir_list.clear()
        # 逐页、逐章渲染；注意必须逐个 addItem，addItems 会丢失文本和 data
        for p in self._dir_loaded_pages:
            base = (p - 1) * self.PAGE_SIZE
            for i in range(self.PAGE_SIZE):
                idx = base + i
                if idx >= len(self.chapters):
                    break
                ch = self.chapters[idx]
                if ch is None:
                    continue
                item = QListWidgetItem(f"{idx+1}. {ch['title']}")
                item.setData(Qt.UserRole, idx)
                self.dir_list.addItem(item)

        # 还原锚点位置：让 anchor 项回到它原来的视口位置，
        # 这样新加载的内容只会从下方（追加）或上方（前插）延伸出来。
        if anchor_index is not None:
            row = self._find_row_by_index(anchor_index)
            if row >= 0:
                self._scroll_row_to_offset(row, anchor_offset)
            else:
                sb.setValue(min(old_value, sb.maximum()))
        else:
            # 没有锚点（首次渲染）：保持在原位置（通常是顶部）
            sb.setValue(min(old_value, sb.maximum()))

        # 注意：不能再调 setCurrentRow/scrollToItem 做「选中」，
        # 它们会强制把选中行滚进视野，正是导致跳到当前章节位置的原因。
        # 改为只设置选中标记、不动滚动位置。
        self._mark_current_row_silently()

        sb.valueChanged.connect(self._on_dir_scroll)
        self._showing_dir = False
        self.dir_loading.setText("")
        self.dir_loading.setVisible(False)

    def _mark_current_row_silently(self):
        """仅设置选中标记，绝不改变滚动位置。

        用 setCurrentRow 会滚动到该项；这里通过 blockSignals + 临时保存/恢复
        滚动条位置，确保视觉完全不动。
        """
        row = self._find_row_by_index(self.index)
        if row < 0:
            return
        sb = self.dir_list.verticalScrollBar()
        saved = sb.value()
        self.dir_list.blockSignals(True)
        try:
            self.dir_list.setCurrentRow(row)
        finally:
            self.dir_list.blockSignals(False)
        if sb.value() != saved:
            sb.setValue(saved)

    def _find_row_by_index(self, idx):
        """在目录列表中查找全局章节序号对应的行号，找不到返回 -1。"""
        for i in range(self.dir_list.count()):
            if self.dir_list.item(i).data(Qt.UserRole) == idx:
                return i
        return -1

    def _scroll_row_to_offset(self, row, target_offset):
        """把第 row 行滚动到视口顶部偏移 target_offset 的位置。

        做法：用 scrollToItem(PositionAtTop) 把锚点行对齐到顶部，
        再按 target_offset 反向补偿，最后用实际 rect 值精修。
        """
        item = self.dir_list.item(row)
        if item is None:
            return
        self.dir_list.doItemsLayout()
        sb = self.dir_list.verticalScrollBar()

        # 先把锚点行滚到视口顶部
        self.dir_list.scrollToItem(item, QAbstractItemView.PositionAtTop)
        self.dir_list.doItemsLayout()

        # 补偿 offset：target_offset 是原始距顶部距离
        for _ in range(4):
            top = self.dir_list.visualItemRect(item).top()
            delta = top - target_offset
            if delta == 0:
                break
            new_val = max(0, min(sb.value() + delta, sb.maximum()))
            if new_val == sb.value():
                break
            sb.setValue(new_val)
            self.dir_list.doItemsLayout()

    def _select_current_row(self, scroll=True):
        """选中当前章节所在的目录项。

        scroll=False：只设选中态，绝不移动滚动条（渲染时用，避免飘动）。
        scroll=True ：目标不在可视区时才滚动，且只滚到刚好可见。
        """
        for i in range(self.dir_list.count()):
            item = self.dir_list.item(i)
            if item.data(Qt.UserRole) != self.index:
                continue
            if not scroll:
                self.dir_list.setCurrentRow(i)
                return
            # 用行号与可见行范围判断，比 visualItemRect 更可靠
            first = self.dir_list.indexAt(QPoint(0, 0)).row()
            last = self.dir_list.indexAt(QPoint(0, self.dir_list.viewport().height() - 1)).row()
            if first < 0:
                first = 0
            if last < 0:
                last = self.dir_list.count() - 1
            self.dir_list.setCurrentRow(i)
            if i < first or i > last:
                self.dir_list.scrollToItem(item, QAbstractItemView.EnsureVisible)
            return

    def _on_dir_failed(self, page, err):
        self._loading_dir = False
        self._remove_loading_placeholder()
        self.dir_loading.setText(f"目录加载失败：{err}")
        self.dir_loading.setVisible(True)

    def _on_dir_scroll(self, value):
        """滚动到底/顶时继续加载目录（栈式累加，不清空已有内容）。

        内容不足一屏时滚动条最大值为 0，此时按滚动方向无法判断，
        改为在列表底部/顶部被点击或滚轮操作时由 wheel 事件补触发。
        """
        if getattr(self, "_showing_dir", False):
            return
        sb = self.dir_list.verticalScrollBar()
        loaded = self._dir_loaded_pages
        if not loaded:
            return
        at_bottom = sb.maximum() <= 0 or value >= sb.maximum() - 2
        at_top = value <= 2
        if sb.maximum() <= 0:
            # 不足一屏：无法靠滚动区分方向，交由 wheel 事件处理
            return
        if at_bottom:
            last = loaded[-1]
            if self._total_pages is None or last < self._total_pages:
                self._load_dir_page(last + 1, side="bottom")
        elif at_top:
            first = loaded[0]
            if first > 1:
                self._load_dir_page(first - 1, side="top")

    def _on_dir_wheel(self, event):
        """目录不足一屏时，滚轮向下/向上也能继续加载。"""
        if getattr(self, "_showing_dir", False):
            return
        sb = self.dir_list.verticalScrollBar()
        if sb.maximum() > 0:
            return          # 可滚动时交给 _on_dir_scroll
        loaded = self._dir_loaded_pages
        if not loaded:
            return
        if event.angleDelta().y() < 0:
            last = loaded[-1]
            if self._total_pages is None or last < self._total_pages:
                self._load_dir_page(last + 1, side="bottom")
        else:
            first = loaded[0]
            if first > 1:
                self._load_dir_page(first - 1, side="top")

    def _on_dir_clicked(self, item):
        idx = item.data(Qt.UserRole)
        if idx is None or idx == self.LOADING_MARKER:
            return
        if idx != self.index:
            self._load(idx)

    def toggle_dir(self):
        """收纳/展开目录栏"""
        self._dir_expanded = not self._dir_expanded
        self.dir_panel.setVisible(self._dir_expanded)

    # ---------- 阅读样式 ----------
    def _apply_text_style(self):
        """按当前字号与主题刷新正文样式"""
        bg, fg = READER_THEMES[self._theme]
        dark = self._theme in ("夜间灰", "纯黑")

        # 整个窗口统一背景色（否则工具栏/底部会残留默认灰底）
        self.setStyleSheet(
            STYLE + f"""
            QMainWindow, QWidget#readRoot, QWidget#readArea {{ background: {bg}; }}
            QWidget#dirPanel {{ background: {bg}; border-right: 1px solid {BORDER}; }}
            """
        )
        self.dir_panel.setStyleSheet(
            f"background:{bg}; border-right:1px solid {BORDER};"
        )
        self.text.setStyleSheet(
            f"QTextEdit {{ background:{bg}; color:{fg}; border:none;"
            f"padding:16px 24px; font-size:{self._font_size}px; }}"
        )
        self.dir_list.setStyleSheet(
            f"QListWidget {{ border:none; background:{bg}; color:{fg}; outline:none; }}"
            f"QListWidget::item {{ padding:6px 4px; border-radius:4px; }}"
            f"QListWidget::item:selected {{ background:{PRIMARY}; color:#fff; }}"
            f"QListWidget::item:hover {{ background:#e6f4ff; color:{TEXT}; }}"
        )
        self.dir_loading.setStyleSheet(f"color:{fg}; font-size:12px;")
        # 加载遮罩跟随主题（半透明主题色）
        overlay_bg = "rgba(20,20,20,0.82)" if dark else "rgba(255,255,255,0.85)"
        self.read_overlay.setStyleSheet(f"background:{overlay_bg};")
        self.read_loading_label.setStyleSheet(f"color:{fg}; font-size:14px;")
        # 页码：白底小标签，和主题背景区分开
        page_fg = "#303133" if not dark else "#c8c8c8"
        page_bg = "#ffffff" if not dark else "#3a3a3a"
        self.lbl_status.setStyleSheet(
            f"color:{page_fg}; background:{page_bg}; font-size:12px;"
            f"border:1px solid {BORDER if not dark else '#555'};"
            f"border-radius:4px; padding:3px 8px;"
        )
        # 工具栏上的普通文字标签
        for lab in self._bar_labels:
            lab.setStyleSheet(f"color:{fg}; font-size:12px; background:transparent;")
        self.lbl_font.setStyleSheet(f"color:{fg}; font-size:12px; background:transparent;")
        self.lbl_book.setStyleSheet(
            f"color:{PRIMARY}; font-weight:bold; font-size:14px; background:transparent;"
        )

        if dark:
            btn_css = (
                f"QPushButton {{ background:#3a3a3a; color:{fg};"
                f"border:1px solid #555; border-radius:4px; padding:6px 16px; }}"
                f"QPushButton:hover {{ background:#4a4a4a; color:#fff; }}"
            )
            small_css = (
                f"QPushButton {{ background:#3a3a3a; color:{fg};"
                f"border:1px solid #555; border-radius:4px; padding:2px; }}"
                f"QPushButton:hover {{ background:#4a4a4a; color:#fff; }}"
            )
            self.cmb_theme.setStyleSheet(
                f"QComboBox {{ background:#3a3a3a; color:{fg};"
                f"border:1px solid #555; border-radius:4px; padding:5px 8px; }}"
            )
            bar_bg = "#3a3a3a"
        else:
            btn_css = (
                f"QPushButton {{ background:#fff; color:{TEXT};"
                f"border:1px solid {BORDER}; border-radius:4px; padding:6px 16px; }}"
                f"QPushButton:hover {{ color:{PRIMARY}; border-color:{PRIMARY}; }}"
            )
            small_css = (
                f"QPushButton {{ background:#fff; color:{TEXT};"
                f"border:1px solid {BORDER}; border-radius:4px; padding:2px; }}"
                f"QPushButton:hover {{ color:{PRIMARY}; border-color:{PRIMARY}; }}"
            )
            self.cmb_theme.setStyleSheet(
                f"QComboBox {{ background:#fff; color:{TEXT};"
                f"border:1px solid {BORDER}; border-radius:4px; padding:5px 8px; }}"
            )
            bar_bg = "#e8e8e8"

        # 进度条跟随主题
        self.progress.setStyleSheet(
            f"QProgressBar {{ border:none; border-radius:2px; background:{bar_bg}; }}"
            f"QProgressBar::chunk {{ background:{PRIMARY}; border-radius:2px; }}"
        )
        # 滚动条跟随主题：竖向细，横向同样细且用同一套配色
        if dark:
            track, handle, handle_hover = bg, "#555", "#777"
        else:
            track, handle, handle_hover = bg, "#d0d0d0", "#b0b0b0"
        sb_css = (
            f"QScrollBar:vertical {{ width:8px; background:{track}; border:none; margin:0; }}"
            f"QScrollBar::handle:vertical {{ background:{handle}; border-radius:4px;"
            f"min-height:30px; margin:1px 0; }}"
            f"QScrollBar::handle:vertical:hover {{ background:{handle_hover}; }}"
            f"QScrollBar:horizontal {{ height:8px; background:{track}; border:none; margin:0; }}"
            f"QScrollBar::handle:horizontal {{ background:{handle}; border-radius:4px;"
            f"min-width:30px; margin:0 1px; }}"
            f"QScrollBar::handle:horizontal:hover {{ background:{handle_hover}; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}"
            f"QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}"
            f"QScrollBar::add-page, QScrollBar::sub-page {{ background:{track}; }}"
        )
        self.text.verticalScrollBar().setStyleSheet(sb_css)
        self.text.horizontalScrollBar().setStyleSheet(sb_css)
        self.dir_list.verticalScrollBar().setStyleSheet(sb_css)
        self.dir_list.horizontalScrollBar().setStyleSheet(sb_css)

        for btn in (self.btn_prev, self.btn_next, self.btn_toggle_dir):
            btn.setStyleSheet(btn_css)
        for btn in (self.btn_font_dec, self.btn_font_inc):
            btn.setStyleSheet(small_css)

    def _set_font_size(self, size):
        size = max(READER_FONT_MIN, min(READER_FONT_MAX, int(size)))
        if size == self._font_size:
            return
        self._font_size = size
        self.lbl_font.setText(str(size))
        self._apply_text_style()
        self._settings.setValue("font_size", size)

    def _set_theme(self, name):
        if name not in READER_THEMES:
            return
        self._theme = name
        self._settings.setValue("theme", name)
        if hasattr(self, "text"):   # UI 尚未构建完成时只记状态
            self._apply_text_style()

    # ---------- 章节加载 ----------
    def _start_chapter_worker(self, idx, on_ok, on_fail, prefetch_only=False):
        """启动章节加载（或仅预取）。

        不并发：同一时刻只允许一个 worker。切换章节时若已有 worker 在跑，
        只登记最新目标，等它结束后再加载最新章，避免线程堆积导致崩溃。
        prefetch_only=True 时不抓当前章、不弹遮罩，只把后两章补进缓存。
        """
        self._want_index = idx
        self._want_ok = on_ok
        self._want_fail = on_fail
        self._want_prefetch_only = prefetch_only
        if self._worker is not None and self._worker.isRunning():
            # 已有任务在跑，标记取消；它结束后会接着加载最新目标
            self._worker.cancel()
            return
        self._spawn_chapter_worker()

    def _spawn_chapter_worker(self):
        idx = self._want_index
        if idx is None:
            return
        worker = ChapterWorker(self.book_id, list(self.chapters), idx, prefetch=2,
                               prefetch_only=self._want_prefetch_only)
        self._worker = worker
        self._workers.append(worker)

        def on_done():
            # 线程结束：若目标已变，继续加载最新目标
            if worker in self._workers:
                self._workers.remove(worker)
            if self._worker is worker:
                self._worker = None
            worker.deleteLater()
            if self._want_index is not None and self._want_index != idx \
                    and self.isVisible():
                self._spawn_chapter_worker()

        worker.ok.connect(lambda i, t: (
            self._want_ok(i, t) if i == self._want_index and self._want_ok else None
        ))
        worker.failed.connect(lambda i, e: (
            self._want_fail(i, e) if i == self._want_index and self._want_fail else None
        ))
        worker.finished.connect(on_done)
        worker.start()

    def _release_worker(self, worker):
        if worker in self._workers:
            self._workers.remove(worker)
        if self._worker is worker:
            self._worker = None
        worker.deleteLater()

    def _load(self, idx):
        if not (0 <= idx < len(self.chapters)) or self.chapters[idx] is None:
            # 章节未加载：先加载其所在目录页
            page = idx // self.PAGE_SIZE + 1
            self._pending_start = idx
            self._load_dir_page(page)
            return
        # 切换章节：递增序号，旧请求结果直接丢弃
        self._load_seq += 1
        seq = self._load_seq
        self.index = idx
        ch = self.chapters[idx]
        # 目录只显示当前页，定位到对应项（若不在当前页则切换目录页）
        self._select_dir_index(idx)
        if reader.cache_has(self.book_id, idx):
            text = reader.fetch_chapter_text(self.book_id, ch)
            self._hide_read_loading()
            self._show(idx, text, cached=True)
            # 命中缓存也要把预取窗口往前滑：静默补当前章后两章，失败/无线程都无感
            self._start_chapter_worker(idx, None, None, prefetch_only=True)
            return

        self.lbl_status.setText("加载中...")
        self.text.setPlainText("")
        self._show_read_loading("正在加载章节...")

        def on_ok(i, text):
            if seq == self._load_seq:
                self._hide_read_loading()
                self._show(i, text, cached=False)

        def on_fail(i, err):
            if seq == self._load_seq:
                self._hide_read_loading()
                self.lbl_status.setText("加载失败")
                self.text.setPlainText(
                    f"本章加载失败。\n\n{err}\n\n可点「下一章」继续，或稍后重试。"
                )

        self._start_chapter_worker(idx, on_ok, on_fail)

    def _select_dir_index(self, idx):
        """选中目录中对应 index 的项。

        只有目标项不在可视区域时才滚动（且只滚到刚好可见），
        避免每次点击都强制居中导致列表上下飘动。
        """
        for i in range(self.dir_list.count()):
            item = self.dir_list.item(i)
            if item.data(Qt.UserRole) != idx:
                continue
            # 检测目标项是否已在可视范围内
            rect = self.dir_list.visualItemRect(item)
            viewport = self.dir_list.viewport().rect()
            if viewport.contains(rect):
                # 已可见：只更新选中态，不滚动
                self.dir_list.setCurrentRow(i)
            else:
                self.dir_list.setCurrentRow(i)
                self.dir_list.scrollToItem(
                    item, QAbstractItemView.EnsureVisible
                )
            return

    def _show(self, idx, text, cached):
        ch = self.chapters[idx]
        self.text.setPlainText(f"{ch['title']}\n\n{text}")
        self.text.moveCursor(QTextCursor.Start)
        self.btn_prev.setEnabled(idx > 0)
        # 下一章：只要后面还有内容或还有目录页就允许
        last_loaded = len(self.chapters) - 1
        self.btn_next.setEnabled(idx < last_loaded or self._has_more)
        tag = "（缓存）" if cached else ""
        cur_page = idx // self.PAGE_SIZE + 1
        # 页码：有准确总章数就用它，否则留空避免误导
        if self._total_chapters:
            self.lbl_status.setText(
                f"第{idx+1}/{self._total_chapters}章 {tag}"
            )
            pct = int((idx + 1) * 100 / max(1, self._total_chapters))
        else:
            self.lbl_status.setText(f"第{idx+1}章 {tag}")
            pct = 90 if self._has_more else 100
        self.progress.setValue(max(0, min(100, pct)))
        try:
            reader.record_progress(
                self.book_id, self.book_title, idx, ch["title"], self.cover,
                total_pages=self._total_pages or 0,
                total_chapters=self._total_chapters or 0,
            )
        except Exception:
            pass  # 记录失败不影响阅读

    # ---------- 翻章 ----------
    def prev_chapter(self):
        if self.index > 0:
            self._load(self.index - 1)

    def next_chapter(self):
        nxt = self.index + 1
        if nxt < len(self.chapters) and self.chapters[nxt] is not None:
            self._load(nxt)
        elif self._has_more and not self._loading_dir:
            # 已到已加载目录末尾，加载下一页再继续
            self._pending_start = nxt
            self._load_dir_page(self._current_page + 1)
            self.lbl_status.setText("正在加载后续章节...")

    def shutdown(self):
        """停止所有后台线程。

        关键：QThread 对象必须存活到线程真正结束，否则 Python GC 回收它时
        Qt 会报 "QThread: Destroyed while thread is still running" 并让进程崩溃。
        策略：先请求协作取消 → 等待 → 仍不退出则 terminate 兜底 → 再等待。
        """
        self._want_index = None
        self._want_ok = None
        self._want_fail = None
        for w in list(self._workers):
            if hasattr(w, "cancel"):
                w.cancel()

        for w in list(self._workers):
            if not w.isRunning():
                continue
            if w.wait(3000):
                continue
            # 网络请求卡住：强制终止线程，避免退出时崩溃
            w.terminate()
            w.wait(1000)

        self._workers.clear()
        self._worker = None
        self._dir_worker = None
        self.closed.emit()

    def closeEvent(self, event):
        # 标记为用户主动关闭，主窗口据此从列表中移除
        self.setProperty("user_closed", True)
        self.shutdown()
        super().closeEvent(event)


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
        self._retired_browse_workers = []  # 已终止但尚未安全释放的浏览线程
        self.cover_loaders = []
        # 书籍下载（txt808.cc）：独立 session 与后台线程引用
        self.txt_session = txt_api.create_session()
        self.txt_search_worker = None
        self.txt_detail_worker = None
        self.txt_download_worker = None
        self._txt_downloading = False
        self._current_txt_detail = None
        self._txt_search_seq = 0  # 递增序号，防止旧搜索结果覆盖新结果
        # 设置持久化（写入用户配置目录，不随 exe 重启丢失）
        self.settings = QSettings("ShuhaigeCrawler", "Settings")
        # 速度统计：上次进度的时间与完成数
        self._last_progress = None
        self._boss_hidden = False
        self._reader_windows = []
        self._hidden_readers = []   # 老板键隐藏时暂存原本可见的阅读窗口
        self._main_was_minimized = False   # 触发老板键前主窗口是否处于最小化
        self._main_was_visible = True      # 触发老板键前主窗口是否可见（最小化也算）

        self._build_ui()
        self._restore_settings()
        self.boss_key = BossKey(QApplication.instance(), int(self.winId()), self._toggle_boss)
        self.apply_boss_key()
        self.load_library()
        self.refresh_unfinished()
        # 窗口显示后按 4:1 设置书库/详情宽度
        QTimer.singleShot(0, self._apply_split_ratio)

    def _restore_settings(self):
        """恢复上次保存的爬取设置"""
        self.spin_workers.setValue(int(self.settings.value("workers", 2)))
        self.spin_delay.setValue(float(self.settings.value("delay", 0.5)))
        self.edt_output.setText(str(self.settings.value("output_dir", "")))
        self.boss_key_edit.setKeySequence(
            str(self.settings.value("boss_key", "Shift+Alt+Q"))
        )

    def _save_settings(self):
        """保存当前爬取设置"""
        self.settings.setValue("workers", self.spin_workers.value())
        self.settings.setValue("delay", self.spin_delay.value())
        self.settings.setValue("output_dir", self.edt_output.text().strip())
        self.settings.setValue("boss_key", self.boss_key_edit.keySequence().toString())

    def apply_boss_key(self):
        """按当前输入框中的组合键重新注册全局热键"""
        ok = self.boss_key.set_sequence(self.boss_key_edit.keySequence())
        if not ok:
            self.boss_lbl.setText("⚠ 热键注册失败（可能被其他程序占用）")
        else:
            self.boss_lbl.setText("已生效（全局，最小化也有效）")

    def _toggle_boss(self):
        """老板键触发：隐藏/恢复主窗口及所有阅读窗口（含任务栏图标）。

        恢复时还原触发前的窗口状态：若主窗口原本是最小化的，恢复后仍保持最小化，
        只显示阅读窗口，避免"两个窗口同时弹出"。
        """
        if self._boss_hidden:
            # 恢复主窗口到触发前的状态
            if self._main_was_minimized:
                self.showMinimized()
            elif self._main_was_visible:
                self.showNormal()
                self.activateWindow()
                self.raise_()
            # _main_was_visible=False 时主窗口原本就是隐藏的，保持隐藏
            # 恢复阅读窗口：按各自触发前的状态
            for w, was_min in self._hidden_readers:
                if was_min:
                    w.showMinimized()
                else:
                    w.showNormal()
            self._hidden_readers = []
            self._boss_hidden = False
        else:
            # 记录触发前主窗口状态（最小化窗口 isVisible() 仍可能为 True，用 isMinimized 优先）
            self._main_was_minimized = self.isMinimized()
            self._main_was_visible = self.isVisible() or self._main_was_minimized
            # 记录每个可见阅读窗口及其是否最小化
            self._hidden_readers = [
                (w, w.isMinimized()) for w in self._reader_windows if w.isVisible()
            ]
            for w, _ in self._hidden_readers:
                w.hide()
            self.hide()
            self._boss_hidden = True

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
        self.btn_browse_search = QPushButton("搜索")
        self.btn_browse_search.clicked.connect(self.do_search)
        self.btn_home = QPushButton("书库首页")
        self.btn_home.setObjectName("secondary")
        self.btn_home.clicked.connect(self.show_library)
        top.addWidget(self.search_box)
        top.addWidget(self.btn_browse_search)
        top.addWidget(self.btn_home)
        v.addLayout(top)

        # 标签页：书库 / 未完成
        self.tabs = QTabWidget()
        self.tab_browse = QWidget()
        self.tab_unfinished = QWidget()
        self.tab_shelf = QWidget()
        self.tab_download = QWidget()
        self.tabs.addTab(self.tab_browse, "书库 / 搜索")
        self.tabs.addTab(self.tab_shelf, "阅读书架")
        self.tabs.addTab(self.tab_unfinished, "未完成列表")
        self.tabs.addTab(self.tab_download, "书籍下载")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        v.addWidget(self.tabs, 1)

        self._build_browse_tab()
        self._build_shelf_tab()
        self._build_unfinished_tab()
        self._build_download_tab()

        # 爬取控制（仅书库/搜索标签页显示）
        self.ctrl_group = QGroupBox("爬取控制")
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

        # 速度预设 + 老板键设置
        row3 = QHBoxLayout()
        row3.addWidget(self._field("速度预设:"))
        for label, workers, delay in [
            ("保守", 2, 1.0), ("均衡", 2, 0.5), ("激进", 4, 0.2)
        ]:
            btn = QPushButton(label)
            btn.setObjectName("secondary")
            btn.clicked.connect(
                lambda _, w=workers, d=delay: self._apply_preset(w, d)
            )
            row3.addWidget(btn)
        row3.addSpacing(16)
        row3.addWidget(self._field("老板键:"))
        self.boss_key_edit = QKeySequenceEdit()
        self.boss_key_edit.setFixedWidth(150)
        self.boss_key_edit.setKeySequence("Shift+Alt+Q")
        self.boss_key_edit.keySequenceChanged.connect(self.apply_boss_key)
        row3.addWidget(self.boss_key_edit)
        btn_boss = QPushButton("应用")
        btn_boss.setObjectName("secondary")
        btn_boss.clicked.connect(self.apply_boss_key)
        row3.addWidget(btn_boss)
        self.boss_lbl = QLabel("")
        self.boss_lbl.setObjectName("hint")
        row3.addWidget(self.boss_lbl)
        row3.addStretch()
        cl.addLayout(row3)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        cl.addWidget(self.progress)
        self.lbl_progress = QLabel("就绪")
        self.lbl_progress.setObjectName("hint")
        cl.addWidget(self.lbl_progress)
        self.lbl_speed = QLabel("")
        self.lbl_speed.setObjectName("speed")
        cl.addWidget(self.lbl_speed)
        self.lbl_rate = QLabel("")
        self.lbl_rate.setObjectName("rate")
        self.lbl_rate.setWordWrap(True)
        self.lbl_rate.setVisible(False)  # 平时隐藏，限流时才显示
        cl.addWidget(self.lbl_rate)
        cl.addWidget(self._build_log_panel())
        self.ctrl_group.setLayout(cl)
        v.addWidget(self.ctrl_group)

    def _build_log_panel(self):
        """可折叠日志面板，默认收起"""
        panel = QWidget()
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(4)
        header = QHBoxLayout()
        self.log_toggle = QPushButton("▸ 运行日志")
        self.log_toggle.setObjectName("collapse")
        self.log_toggle.clicked.connect(self._toggle_log)
        header.addWidget(self.log_toggle)
        header.addStretch()
        btn_clear = QPushButton("清空")
        btn_clear.setObjectName("secondary")
        btn_clear.clicked.connect(lambda: self.log_view.clear())
        header.addWidget(btn_clear)
        pv.addLayout(header)
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(140)
        self.log_view.hide()
        pv.addWidget(self.log_view)
        return panel

    def _toggle_log(self):
        visible = self.log_view.isVisible()
        self.log_view.setVisible(not visible)
        self.log_toggle.setText("▾ 运行日志" if not visible else "▸ 运行日志")

    def _log(self, text):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_view.append(f"[{ts}] {text}")

    def _apply_preset(self, workers, delay):
        """应用速度预设"""
        self.spin_workers.setValue(workers)
        self.spin_delay.setValue(delay)
        self._log(f"速度预设：并发 {workers}，间隔 {delay}s")

    def _build_shelf_tab(self):
        lay = QVBoxLayout(self.tab_shelf)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        head = QHBoxLayout()
        tip = QLabel("最近在线看过的书，双击或点「继续阅读」从上次看到的章节接着读")
        tip.setObjectName("hint")
        head.addWidget(tip)
        head.addStretch()
        btn_refresh = QPushButton("刷新")
        btn_refresh.setObjectName("secondary")
        btn_refresh.clicked.connect(self.refresh_shelf)
        head.addWidget(btn_refresh)
        lay.addLayout(head)

        self.shelf_table = QTableWidget()
        self.shelf_table.setColumnCount(5)
        self.shelf_table.setHorizontalHeaderLabels(
            ["书名", "读到", "章节名", "最近阅读", "操作"]
        )
        h = self.shelf_table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        h.setSectionResizeMode(1, QHeaderView.Fixed)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        h.setSectionResizeMode(3, QHeaderView.Fixed)
        h.setSectionResizeMode(4, QHeaderView.Fixed)
        self.shelf_table.setColumnWidth(0, 220)
        self.shelf_table.setColumnWidth(1, 90)
        self.shelf_table.setColumnWidth(3, 140)
        self.shelf_table.setColumnWidth(4, 230)
        self.shelf_table.verticalHeader().setVisible(False)
        self.shelf_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.shelf_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.shelf_table.setAlternatingRowColors(True)
        self.shelf_table.setShowGrid(True)
        self.shelf_table.doubleClicked.connect(self._shelf_double_clicked)
        lay.addWidget(self.shelf_table, 1)

    def _on_tab_changed(self, index):
        # 爬取控制只在书库/搜索标签页显示
        self.ctrl_group.setVisible(self.tabs.widget(index) is self.tab_browse)
        if self.tabs.widget(index) is self.tab_shelf:
            self.refresh_shelf()

    def _shelf_double_clicked(self, index):
        self._resume_reading(index.row())

    def refresh_shelf(self):
        """刷新阅读书架：列出在线阅读过的书及进度"""
        self.shelf_table.setRowCount(0)
        for item in reader.list_history():
            r = self.shelf_table.rowCount()
            self.shelf_table.insertRow(r)
            self.shelf_table.setItem(r, 0, QTableWidgetItem(item.get("title", "")))
            self.shelf_table.setItem(
                r, 1, QTableWidgetItem(f"第 {item.get('chapter_index', 0)+1} 章")
            )
            self.shelf_table.setItem(r, 2, QTableWidgetItem(item.get("chapter_title", "")))
            self.shelf_table.setItem(r, 3, QTableWidgetItem(item.get("updated", "")))
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(2, 2, 2, 2)
            btn_go = QPushButton("继续阅读")
            btn_go.setObjectName("secondary")
            btn_go.clicked.connect(lambda _, row=r: self._resume_reading(row))
            btn_del = QPushButton("移除")
            btn_del.setObjectName("secondary")
            btn_del.clicked.connect(lambda _, row=r: self._remove_history(row))
            hl.addWidget(btn_go)
            hl.addWidget(btn_del)
            self.shelf_table.setCellWidget(r, 4, w)

    def _remove_history(self, row):
        title_item = self.shelf_table.item(row, 0)
        if not title_item:
            return
        # 按书名找回 book_id
        for item in reader.list_history():
            if item.get("title") == title_item.text():
                reader.remove_history(item["book_id"])
                break
        self.refresh_shelf()

    def _resume_reading(self, row):
        title_item = self.shelf_table.item(row, 0)
        if not title_item:
            return
        for item in reader.list_history():
            if item.get("title") == title_item.text():
                self._open_online_reader(
                    item["book_id"], item["title"], item.get("chapter_index", 0),
                    item.get("cover", ""),
                    total_pages=item.get("total_pages", 0),
                    total_chapters=item.get("total_chapters", 0),
                )
                return

    @staticmethod
    def _open_path(path):
        try:
            os.startfile(path)
        except OSError as e:
            QMessageBox.warning(None, "打开失败", str(e))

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
        self.btn_apply_filter = QPushButton("应用筛选")
        self.btn_apply_filter.clicked.connect(self.apply_filter)
        for text, widget in [
            ("排序:", self.cmb_sort), ("分类:", self.cmb_category), ("状态:", self.cmb_status)
        ]:
            lab = QLabel(text)
            lab.setObjectName("field")
            fl.addWidget(lab)
            fl.addWidget(widget)
            fl.addSpacing(8)
        fl.addWidget(self.btn_apply_filter)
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

        # 加载遮罩：覆盖整个书库标签页（含筛选、卡片、翻页按钮），异步请求期间显示
        self.loading_overlay = QWidget(self.tab_browse)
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

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("选择一本书查看详情")
        self.detail.setMinimumWidth(180)
        rv.addWidget(self.detail, 1)
        self.btn_read = QPushButton("在线阅读")
        self.btn_read.setEnabled(False)
        self.btn_read.clicked.connect(self.open_current_book)
        rv.addWidget(self.btn_read)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)  # 书库:详情 = 4:1
        self.browse_splitter = splitter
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

    # ---------- 书籍下载（txt808.cc） ----------
    def _build_download_tab(self):
        lay = QVBoxLayout(self.tab_download)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # 顶部：搜索框 + 搜索按钮
        top = QHBoxLayout()
        self.txt_search_box = QLineEdit()
        self.txt_search_box.setPlaceholderText("输入书名搜索，例如：大主宰")
        self.txt_search_box.returnPressed.connect(self.do_txt_search)
        self.btn_txt_search = QPushButton("搜索")
        self.btn_txt_search.clicked.connect(self.do_txt_search)
        top.addWidget(self.txt_search_box)
        top.addWidget(self.btn_txt_search)
        top.addStretch()
        lay.addLayout(top)

        # 下载路径设置
        path_row = QHBoxLayout()
        path_lab = QLabel("下载路径:")
        path_lab.setObjectName("field")
        self.txt_path_edit = QLineEdit()
        self.txt_path_edit.setReadOnly(True)
        self.txt_path_edit.setText(str(crawler.BASE_DIR / "download"))
        self.btn_txt_path = QPushButton("选择目录")
        self.btn_txt_path.setObjectName("secondary")
        self.btn_txt_path.clicked.connect(self.choose_txt_path)
        self.btn_txt_open_path = QPushButton("打开目录")
        self.btn_txt_open_path.setObjectName("secondary")
        self.btn_txt_open_path.clicked.connect(self.open_txt_path)
        path_row.addWidget(path_lab)
        path_row.addWidget(self.txt_path_edit, 1)
        path_row.addWidget(self.btn_txt_path)
        path_row.addWidget(self.btn_txt_open_path)
        lay.addLayout(path_row)

        # 左侧结果 + 右侧详情
        splitter = QSplitter(Qt.Horizontal)
        self.txt_result_list = QListWidget()
        self.txt_result_list.itemClicked.connect(self._on_txt_item_clicked)
        splitter.addWidget(self.txt_result_list)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(6)
        self.txt_detail = QTextEdit()
        self.txt_detail.setReadOnly(True)
        self.txt_detail.setPlaceholderText("搜索并点击书籍查看详情")
        rv.addWidget(self.txt_detail, 1)
        self.btn_txt_download = QPushButton("下载到电脑")
        self.btn_txt_download.setEnabled(False)
        self.btn_txt_download.clicked.connect(self.do_txt_download)
        rv.addWidget(self.btn_txt_download)
        self.txt_progress = QProgressBar()
        self.txt_progress.setRange(0, 100)
        self.txt_progress.setValue(0)
        self.txt_progress.setTextVisible(True)
        rv.addWidget(self.txt_progress)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        lay.addWidget(splitter, 1)
        self.txt_splitter = splitter

    def choose_txt_path(self):
        folder = QFileDialog.getExistingDirectory(
            self, "选择下载目录", self.txt_path_edit.text().strip()
        )
        if folder:
            self.txt_path_edit.setText(folder)

    def open_txt_path(self):
        path = self.txt_path_edit.text().strip() or str(crawler.BASE_DIR / "download")
        if not os.path.isdir(path):
            QMessageBox.information(self, "提示", "目录不存在，请先选择下载目录")
            return
        os.startfile(path)

    def do_txt_search(self):
        kw = self.txt_search_box.text().strip()
        if not kw:
            QMessageBox.information(self, "提示", "请输入搜索关键词")
            return
        self._txt_search_seq += 1
        seq = self._txt_search_seq
        self.btn_txt_search.setEnabled(False)
        self.txt_result_list.clear()
        self.txt_detail.setPlainText(f"正在搜索「{kw}」...")
        self.btn_txt_download.setEnabled(False)
        self._current_txt_detail = None
        worker = SearchWorker(txt_api.create_session(), kw)
        worker.result.connect(lambda books, err, s=seq: self._on_txt_search_done(books, err, s))
        worker.finished_all.connect(lambda w=worker: self._release_txt_worker(w))
        self.txt_search_worker = worker
        worker.start()

    def _on_txt_search_done(self, books, err, seq):
        if seq != self._txt_search_seq:
            return  # 旧请求结果，丢弃
        self.btn_txt_search.setEnabled(True)
        if err:
            if isinstance(err, txt_api.SearchRateLimit):
                self.txt_detail.setPlainText(f"搜索过于频繁：{err}")
            else:
                self.txt_detail.setPlainText(f"搜索失败：{err}")
            return
        if not books:
            self.txt_detail.setPlainText("未找到相关书籍，请换个关键词试试")
            return
        self.txt_result_list.clear()
        for b in books:
            item = QListWidgetItem(b["title"])
            item.setData(Qt.UserRole, b["url"])
            item.setToolTip(b.get("intro", ""))
            self.txt_result_list.addItem(item)
        self.txt_detail.setPlainText(f"找到 {len(books)} 本，点击左侧查看详情")

    def _on_txt_item_clicked(self, item):
        url = item.data(Qt.UserRole)
        if not url:
            return
        self.txt_detail.setPlainText("正在加载详情...")
        self.btn_txt_download.setEnabled(False)
        self._current_txt_detail = None
        worker = DetailWorker(self.txt_session, url)
        worker.result.connect(self._on_txt_detail_done)
        worker.finished_all.connect(lambda w=worker: self._release_txt_worker(w))
        self.txt_detail_worker = worker
        worker.start()

    def _on_txt_detail_done(self, detail, err):
        if err:
            self.txt_detail.setPlainText(f"加载详情失败：{err}")
            return
        if not detail:
            self.txt_detail.setPlainText("未获取到书籍详情")
            return
        self._current_txt_detail = detail
        lines = [
            f"书名：{detail.get('title', '')}",
            f"作者：{detail.get('author', '')}",
            f"状态：{detail.get('status', '')}",
            f"分类：{detail.get('category', '')}",
            f"大小：{detail.get('size', '')}",
            f"发布时间：{detail.get('date', '')}",
            "",
            "【内容简介】",
            detail.get("intro", ""),
        ]
        self.txt_detail.setPlainText("\n".join(lines))
        self.btn_txt_download.setEnabled(bool(detail.get("down_url")) and not self._txt_downloading)

    def do_txt_download(self):
        detail = self._current_txt_detail
        if not detail or not detail.get("down_url"):
            QMessageBox.information(self, "提示", "请先选择一本书并等待详情加载完成")
            return
        if self.txt_download_worker and self.txt_download_worker.isRunning():
            QMessageBox.information(self, "提示", "正在下载中，请稍候")
            return
        dest = self.txt_path_edit.text().strip() or str(crawler.BASE_DIR / "download")
        try:
            os.makedirs(dest, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, "提示", f"无法创建下载目录：{e}")
            return
        self.btn_txt_download.setEnabled(False)
        self.txt_progress.setValue(0)
        self._txt_downloading = True
        worker = TXTDownloadWorker(self.txt_session, detail["down_url"], dest)
        worker.progress.connect(self._on_txt_progress)
        worker.finished_one.connect(self._on_txt_download_done)
        worker.finished.connect(lambda w=worker: self._release_txt_worker(w))
        self.txt_download_worker = worker
        worker.start()

    def _on_txt_progress(self, value):
        if value < 0:
            self.txt_progress.setRange(0, 0)  # 忙碌跑马灯
        else:
            if self.txt_progress.maximum() == 0:
                self.txt_progress.setRange(0, 100)
            self.txt_progress.setValue(value)

    def _on_txt_download_done(self, path, err):
        self._txt_downloading = False
        self.txt_progress.setRange(0, 100)
        detail = self._current_txt_detail
        self.btn_txt_download.setEnabled(bool(detail and detail.get("down_url")))
        if err:
            self.txt_progress.setValue(0)
            QMessageBox.warning(self, "下载失败", err)
            return
        self.txt_progress.setValue(100)
        QMessageBox.information(self, "下载完成", f"文件已保存：\n{path}")

    def _release_txt_worker(self, worker):
        """线程结束后释放引用；仍运行的保持引用，避免 QThread 析构崩溃。"""
        for attr in ("txt_search_worker", "txt_detail_worker", "txt_download_worker"):
            if getattr(self, attr, None) is worker:
                setattr(self, attr, None)
        if not worker.isRunning():
            worker.deleteLater()

    # ---------- 书库/搜索 ----------
    def show_library(self):
        self.mode = "library"
        self.page = 1
        self.search_id = None
        self.filter_box.setVisible(True)
        self.tabs.setCurrentWidget(self.tab_browse)
        self.load_library()

    def _show_loading(self, text="正在加载..."):
        """显示覆盖整个书库标签页的加载遮罩，并禁用翻页/筛选按钮"""
        self.loading_label.setText(text)
        # 禁用需要请求的按钮，避免加载期间重复触发
        self.btn_prev.setEnabled(False)
        self.btn_next.setEnabled(False)
        self.btn_browse_search.setEnabled(False)
        self.btn_home.setEnabled(False)
        self.btn_apply_filter.setEnabled(False)
        geo = self.tab_browse.geometry()
        self.loading_overlay.setGeometry(0, 0, geo.width(), geo.height())
        self.loading_overlay.raise_()
        self.loading_overlay.show()

    def _hide_loading(self):
        self.loading_overlay.hide()
        # 恢复按钮（翻页按钮的具体可用性由 _reload_page 决定，这里先启用）
        self.btn_prev.setEnabled(True)
        self.btn_next.setEnabled(True)
        self.btn_browse_search.setEnabled(True)
        self.btn_home.setEnabled(True)
        self.btn_apply_filter.setEnabled(True)

    def _start_browse(self, worker, success_msg):
        """启动异步浏览请求并显示加载动画"""
        # 先结束上一次请求：terminate 后必须 wait 并保留引用直到线程真正结束，
        # 否则 QThread 对象被 GC 时进程会崩溃
        old = self.browse_worker
        if old and old is not worker:
            if old.isRunning():
                old.terminate()
                old.wait(500)
            # terminate/wait 后线程已结束，可安全安排删除
            self._retired_browse_workers.append(old)
            old.deleteLater()
        # 清理 retired 列表（引用只保留到 deleteLater 生效）
        self._retired_browse_workers = [
            w for w in self._retired_browse_workers if w.isRunning()
        ]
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
        # 取消旧的封面加载线程；仍在运行的继续持有引用，避免 QThread 析构崩溃
        for loader in list(self.cover_loaders):
            loader.cancel()
        self.cover_loaders = [
            loader for loader in self.cover_loaders if loader.isRunning()
        ]

        for i, b in enumerate(self.books):
            row, col = divmod(i, COLS)
            card = BookCard(b)
            card.mousePressEvent = lambda e, bk=b: self.on_card_click(bk)
            card.mouseDoubleClickEvent = lambda e, bk=b: self._read_book(bk)
            self.grid.addWidget(card, row, col)
            if b.get("cover"):
                loader = CoverLoader(i, b["cover"])
                loader.loaded.connect(self.on_cover_loaded)
                # 线程结束后自动从列表移除，析构前保持引用
                loader.finished.connect(
                    lambda l=loader: self._release_cover_loader(l)
                )
                self.cover_loaders.append(loader)
                loader.start()
        self.lbl_page.setText(f"第 {self.page} 页")

    def _release_cover_loader(self, loader):
        if loader in self.cover_loaders:
            self.cover_loaders.remove(loader)
        loader.deleteLater()

    def on_card_click(self, book):
        self.lbl_selected.setText(book["title"])
        self.lbl_bookid.setText(book["book_id"])
        self._current_book = book
        progress = reader.get_progress(book["book_id"])
        prog_html = ""
        if progress:
            prog_html = (
                f"<p style='color:{PRIMARY}'><b>上次读到：</b>"
                f"第 {progress.get('chapter_index',0)+1} 章 {progress.get('chapter_title','')}"
                f"（{progress.get('updated','')}）</p>"
            )
        self.detail.setHtml(
            f"<h2 style='color:{PRIMARY}'>{book['title']}</h2>"
            f"<p><b>作者：</b>{book.get('author','')}　<b>分类：</b>{book.get('category','')}　"
            f"<b>状态：</b>{book.get('status','')}</p>"
            f"<p><b>book_id：</b>{book['book_id']}</p>"
            f"<p><b>最新章节：</b>{book.get('latest','')}</p>"
            f"{prog_html}"
            f"<p><b>简介：</b><br>{book.get('intro','')}</p>"
        )
        # 在线阅读按钮：点卡片即可直接开始看，无需先下载
        self.btn_read.setEnabled(True)
        self.btn_read.setText("继续阅读" if progress else "在线阅读")

    def open_current_book(self):
        """从书库卡片直接进入在线阅读（无需爬取到本地）"""
        book = getattr(self, "_current_book", None)
        if not book:
            QMessageBox.information(self, "提示", "请先选择一本书")
            return
        self._read_book(book)

    def _read_book(self, book):
        """打开某本书的在线阅读，有历史则从上次章节继续"""
        progress = reader.get_progress(book["book_id"])
        start = progress.get("chapter_index", 0) if progress else 0
        total = progress.get("total_pages", 0) if progress else 0
        total_ch = progress.get("total_chapters", 0) if progress else 0
        self._open_online_reader(
            book["book_id"], book["title"], start, book.get("cover", ""),
            total_pages=total, total_chapters=total_ch,
        )

    def _open_online_reader(self, book_id, title, start_index=0, cover="",
                            total_pages=0, total_chapters=0):
        """打开独立阅读窗口；若已有同书窗口则激活它"""
        # 同一本书已打开：直接激活
        for w in self._reader_windows:
            if w.book_id == str(book_id) and not w.property("user_closed"):
                if not self._boss_hidden:
                    w.showNormal()
                    w.raise_()
                    w.activateWindow()
                if start_index and w.chapters:
                    w.jump_to(start_index)
                return

        win = ReaderWindow(book_id, title, parent=None)
        win.cover = cover
        win._pending_start = start_index
        # 用历史里的总页数/总章数，打开即可显示正确页码与进度
        if total_pages:
            win._total_pages = int(total_pages)
        if total_chapters:
            win._total_chapters = int(total_chapters)
        win.closed.connect(self._on_reader_closed)
        self._reader_windows.append(win)
        # 老板键隐藏期间打开：先不显示，恢复时一并显示（新窗口按正常状态恢复）
        if self._boss_hidden:
            self._hidden_readers.append((win, False))
        else:
            win.show()
        self._set_status(f"正在打开《{title}》...")
        win.load_first_page()

    def _on_reader_closed(self):
        # 只移除真正被用户关闭的窗口；老板键隐藏的窗口仍保留在列表中
        self._reader_windows = [
            w for w in self._reader_windows if not w.property("user_closed")
        ]
        self.refresh_shelf()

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
        self._last_progress = None
        self.lbl_speed.setText("")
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
        self._log(text)

    def on_progress(self, done, total, title, pages):
        pct = int(done * 100 / total) if total else 0
        self.progress.setValue(pct)
        self.lbl_progress.setText(f"{done}/{total} · {title}" + (f" (+{pages}页)" if pages else ""))
        # 计算瞬时速度与预计剩余时间
        now = time.monotonic()
        speed_text = ""
        if self._last_progress and done > self._last_progress[0]:
            prev_done, prev_t = self._last_progress
            elapsed = now - prev_t
            if elapsed > 0:
                speed = (done - prev_done) / elapsed
                remain = (total - done) / speed if speed > 0 and total > done else 0
                speed_text = f"{speed:.1f} 章/秒"
                if remain:
                    mins, secs = divmod(int(remain), 60)
                    speed_text += f" · 预计还需 {mins}分{secs:02d}秒"
        self._last_progress = (done, now)
        self.lbl_speed.setText(speed_text)

    def on_rate_limit(self, text):
        self.lbl_rate.setText("⚠ " + text)
        self.lbl_rate.setVisible(True)
        self._log(f"限流：{text}")

    def on_crawl_done(self, data):
        self.progress.setValue(100)
        self.lbl_speed.setText("")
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
        self.lbl_speed.setText("")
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
            geo = self.tab_browse.geometry()
            self.loading_overlay.setGeometry(0, 0, geo.width(), geo.height())

    def closeEvent(self, event):
        self._save_settings()
        self.boss_key.unregister()
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(3000)
        if self.browse_worker and self.browse_worker.isRunning():
            self.browse_worker.terminate()
            self.browse_worker.wait(1000)
        # 封面线程：wait 超时后必须 terminate，否则对象被 GC 时进程崩溃
        for loader in list(self.cover_loaders):
            if loader.isRunning() and not loader.wait(1000):
                loader.terminate()
                loader.wait(500)
        self.cover_loaders.clear()
        # 书籍下载线程：同样需等待/终止，避免 QThread 析构崩溃
        for w in (self.txt_search_worker, self.txt_detail_worker, self.txt_download_worker):
            if w and w.isRunning():
                w.cancel() if hasattr(w, "cancel") else None
                if not w.wait(1000):
                    w.terminate()
                    w.wait(500)
        # 关闭所有阅读窗口，避免残留后台线程
        for w in list(self._reader_windows):
            try:
                w.shutdown()
                w.close()
            except Exception:
                pass
        self._reader_windows.clear()
        event.accept()


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
