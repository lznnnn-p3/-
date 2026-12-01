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
    """按页获取目录，返回 (title, chapters, has_more)。

    站点每页 50 章，URL 形如 /{id}/ (第1页) 和 /{id}_2/ (第2页起)。
    只抓当前页，避免一次性抓全书目录导致打开慢。
    """
    crawler.create_session()
    if page <= 1:
        url = f"{BASE}/{book_id}/"
    else:
        url = f"{BASE}/{book_id}_{page}/"

    html = crawler.safe_request(url)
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
    return title, chapters, has_more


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
        html = crawler.safe_request(url)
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


def record_progress(book_id, title, chapter_index, chapter_title, cover=""):
    """记录阅读进度：书名 + 章节序号 + 章节名 + 时间"""
    import datetime
    data = _load_history()
    data[str(book_id)] = {
        "book_id": str(book_id),
        "title": title,
        "chapter_index": int(chapter_index),
        "chapter_title": chapter_title,
        "cover": cover,
        "updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ts": datetime.datetime.now().timestamp(),
    }
    _save_history(data)


def get_progress(book_id):
    return _load_history().get(str(book_id))


def list_history():
    """返回按最近阅读时间倒序的历史列表"""
    items = list(_load_history().values())
    items.sort(key=lambda x: x.get("ts", 0), reverse=True)
    return items


def remove_history(book_id):
    data = _load_history()
    if str(book_id) in data:
        del data[str(book_id)]
        _save_history(data)
