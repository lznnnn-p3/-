# -*- coding: utf-8 -*-
"""在线阅读：目录获取、章节正文解析、内存预缓存、阅读历史。

与下载功能共用 scrape_shuhaige.safe_request（全局限速/UA 轮换/封禁退避），
不额外增加站点压力。
"""
import json
import re
import threading
from collections import OrderedDict
from pathlib import Path

from bs4 import BeautifulSoup

import scrape_shuhaige as crawler

BASE = "https://m.shuhaige.net"

# 在线阅读使用独立 Session，与下载任务的全局 session 隔离：
# 避免并发时互相覆盖，也避免下载的 session.close() 关掉阅读的连接。
_read_session = None
_read_session_lock = threading.Lock()
READ_DELAY = 0.3   # 阅读专用固定间隔，不受下载限流拉高的 current_delay 影响


def _get_session():
    global _read_session
    with _read_session_lock:
        if _read_session is None:
            _read_session = crawler.requests.Session()
            _read_session.headers.update({
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                "Referer": BASE + "/",
            })
        return _read_session


def _read_request(url):
    """阅读专用请求：独立 session、不受停止标志影响、固定间隔。"""
    return crawler.safe_request(
        url, use_session=_get_session(), respect_stop=False, fixed_delay=READ_DELAY
    )

# ---------- 内存章节缓存 ----------
_CACHE_MAX = 6          # 单本书最多缓存几章正文（当前章 + 预加载几章）
_chapter_cache = OrderedDict()   # key: (book_id, index) -> content
_cache_lock = threading.Lock()


def _cache_get(book_id, index):
    key = (book_id, index)
    with _cache_lock:
        if key in _chapter_cache:
            _chapter_cache.move_to_end(key)
            return _chapter_cache[key]
    return None


def _cache_put(book_id, index, content):
    key = (book_id, index)
    with _cache_lock:
        _chapter_cache[key] = content
        _chapter_cache.move_to_end(key)
        while len(_chapter_cache) > _CACHE_MAX:
            _chapter_cache.popitem(last=False)


def clear_cache():
    with _cache_lock:
        _chapter_cache.clear()


def cache_size():
    with _cache_lock:
        return len(_chapter_cache)


def cache_has(book_id, index):
    with _cache_lock:
        return (book_id, index) in _chapter_cache


# ---------- 目录（分页懒加载） ----------
def get_directory_page(book_id, page=1):
    """按页获取目录，返回 (title, chapters, has_more, total_pages, total_chapters)。

    站点每页 50 章，URL 形如 /{id}/ (第1页) 和 /{id}_2/ (第2页起)。
    只抓当前页，避免一次性抓全书目录导致打开慢。

    total_chapters 来自页面上的「共 X 章」文本，是准确值；
    不能用 total_pages * 50 估算（最后一页通常不足 50 章）。
    """
    if page <= 1:
        url = f"{BASE}/{book_id}/"
    else:
        url = f"{BASE}/{book_id}_{page}/"

    html = _read_request(url)
    soup = BeautifulSoup(html, "html.parser")

    title = ""
    for sel in ("p.name strong", "div.detail p.name strong", "div.detail p.name"):
        tag = soup.select_one(sel)
        if tag:
            title = tag.get_text(strip=True)
            break
    if not title:
        t = soup.select_one("title")
        if t:
            title = t.get_text(strip=True).split("(")[0].split("_")[0].strip()

    chapters = crawler.parse_directory_page(html, BASE)
    total_pages = crawler.get_page_count(html)
    has_more = page < total_pages
    total_chapters = _parse_total_chapters(html)
    return title, chapters, has_more, total_pages, total_chapters


_TOTAL_CHAPTERS_RE = re.compile(r"共\s*(\d+)\s*章")


def _parse_total_chapters(html):
    """从目录页文本里解析「共 X 章」，解析不到返回 0。"""
    for m in _TOTAL_CHAPTERS_RE.finditer(html):
        try:
            return int(m.group(1))
        except ValueError:
            continue
    return 0


# ---------- 正文 ----------
def fetch_chapter_text(book_id, chapter, use_cache=True):
    """抓取单章正文（含多页合并 + 广告清理）。命中内存缓存则直接返回。"""
    idx = chapter["index"]
    if use_cache:
        hit = _cache_get(book_id, idx)
        if hit is not None:
            return hit

    paragraphs = []
    url = chapter["url"]
    pages = 0
    while url and pages < crawler.MAX_PAGE_PER_CHAPTER:
        html = _read_request(url)
        soup = BeautifulSoup(html, "html.parser")
        for p in soup.select("div.content p"):
            text = p.get_text(strip=True)
            if text:
                paragraphs.append(text)
        next_url = crawler.get_next_page_url(soup)
        if next_url:
            pages += 1
        url = next_url

    text = crawler.clean_content("\n".join(paragraphs))
    _cache_put(book_id, idx, text)
    return text


# ---------- 阅读历史 ----------
HISTORY_PATH = Path(crawler.BASE_DIR) / "cache" / "reading_history.json"


def _load_history():
    if not HISTORY_PATH.exists():
        return {}
    try:
        with open(HISTORY_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_history(data):
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(HISTORY_PATH)


CHAPTERS_PER_PAGE = 50


def record_progress(book_id, title, chapter_index, chapter_title, cover="",
                    total_pages=0, total_chapters=0):
    """记录阅读进度，含恢复阅读所需的全部信息。

    字段说明：
    - chapter_index:  当前章节全局序号（从0开始），用于定位目录项
    - page:           该章所在目录页码（index//50+1），续读时直接加载这一页
    - total_pages:    全书目录总页数（站点分页，0=未知）
    - total_chapters: 全书总章数（页面「共X章」，0=未知）
    - chapter_title:  章节名，用于目录定位失败时兜底显示

    旧格式（缺 page/total_pages）的记录会被 get_progress/list_history 忽略。
    """
    import datetime
    chapter_index = int(chapter_index)
    data = _load_history()
    data[str(book_id)] = {
        "book_id": str(book_id),
        "title": title,
        "chapter_index": chapter_index,
        "page": chapter_index // CHAPTERS_PER_PAGE + 1,
        "total_pages": int(total_pages or 0),
        "total_chapters": int(total_chapters or 0),
        "chapter_title": chapter_title,
        "cover": cover,
        "updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ts": datetime.datetime.now().timestamp(),
    }
    _save_history(data)


def _valid(entry):
    """只接受含 chapter_index/page/total_pages 的新格式记录，旧记录直接忽略。"""
    return (isinstance(entry, dict)
            and "chapter_index" in entry
            and "page" in entry
            and "total_pages" in entry
            and "total_chapters" in entry)


def get_progress(book_id):
    entry = _load_history().get(str(book_id))
    return entry if _valid(entry) else None


def list_history():
    """返回按最近阅读时间倒序的历史列表（仅新格式）"""
    items = [v for v in _load_history().values() if _valid(v)]
    items.sort(key=lambda x: x.get("ts", 0), reverse=True)
    return items


def remove_history(book_id):
    data = _load_history()
    if str(book_id) in data:
        del data[str(book_id)]
        _save_history(data)
