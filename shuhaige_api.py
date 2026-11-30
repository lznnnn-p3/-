# -*- coding: utf-8 -*-
"""书海阁站点数据接口：书库过滤 + 搜索。

供 GUI 调用，只负责"找书"，不负责"下载章节"（下载仍在 scrape_shuhaige.py）。
"""

import random
import re
import time

import requests
from bs4 import BeautifulSoup

BASE = "https://m.shuhaige.net"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 13; SM-S901B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
]

# 书库过滤项（URL 片段 -> 显示名），与站点 /shuku/{sort}_{category}_{status}_{page}.html 对应
SORT_OPTIONS = [
    ("0", "默认"), ("allvote", "总推荐"), ("monthvote", "月推荐"),
    ("weekvote", "周推荐"), ("allvisit", "总点击"), ("monthvisit", "月点击"),
    ("weekvisit", "周点击"), ("dayvisit", "日点击"), ("size", "字数"), ("postdate", "入库"),
]
CATEGORY_OPTIONS = [
    ("0", "全部分类"), ("1", "玄幻"), ("2", "奇幻"), ("3", "武侠"), ("4", "都市"),
    ("5", "历史"), ("6", "军事"), ("7", "悬疑"), ("8", "游戏"), ("9", "科幻"),
    ("10", "体育"), ("11", "古言"), ("12", "现言"), ("13", "幻言"), ("14", "仙侠"),
    ("15", "青春"), ("16", "穿越"), ("17", "女生"), ("18", "其他"),
]
STATUS_OPTIONS = [("0", "全部"), ("1", "连载"), ("2", "完本")]


def create_session():
    s = requests.Session()
    s.headers.update({
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": BASE + "/",
    })
    return s


def _get(session, url, retries=3):
    """带简单重试的 GET"""
    last = None
    for attempt in range(retries):
        try:
            r = session.get(url, headers={"User-Agent": random.choice(USER_AGENTS)}, timeout=20)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except Exception as e:
            last = e
            if attempt < retries - 1:
                time.sleep(1 + attempt)
    raise last


def parse_book_items(html):
    """解析书库/搜索页的 li 列表，返回书籍字典列表。纯函数，便于测试。"""
    soup = BeautifulSoup(html, "html.parser")
    books = []
    for li in soup.select("li"):
        name_a = li.select_one("p.bookname a")
        if not name_a:
            continue
        href = name_a.get("href", "")
        m = re.match(r"/(\d+)/?", href)
        if not m:
            continue
        book_id = m.group(1)
        title = name_a.get_text(strip=True)

        cover_img = li.select_one("img")
        cover = cover_img.get("src", "") if cover_img else ""

        author = ""
        category = ""
        status = ""
        data_a = li.select("p.data a")
        for a in data_a:
            txt = a.get_text(strip=True)
            h = a.get("href", "")
            if "/author/" in h:
                author = txt
        tags = li.select("p.data span")
        tag_texts = [t.get_text(strip=True) for t in tags]
        if tag_texts:
            category = tag_texts[0]
        if len(tag_texts) > 1:
            status = tag_texts[1]

        intro_el = li.select_one("p.intro")
        intro = intro_el.get_text(strip=True) if intro_el else ""

        latest = ""
        for p in li.select("p.data"):
            if "最新" in p.get_text():
                latest = p.get_text(strip=True).replace("最新：", "").replace("最新:", "").strip()
                break

        books.append({
            "book_id": book_id,
            "title": title,
            "author": author,
            "category": category,
            "status": status,
            "intro": intro,
            "latest": latest,
            "cover": cover,
        })
    return books


def get_library(session, sort="0", category="0", status="0", page=1):
    """获取书库列表。URL: /shuku/{sort}_{category}_{status}_{page}.html"""
    url = f"{BASE}/shuku/{sort}_{category}_{status}_{page}.html"
    return parse_book_items(_get(session, url))


def search_books(session, keyword, page=1):
    """搜索书籍。先 POST /search.html 拿搜索词ID（302），再取结果页。
    返回 (books, search_id)；搜索词ID可复用于后续翻页。
    """
    r = session.post(
        f"{BASE}/search.html",
        data={"searchkey": keyword},
        headers={"User-Agent": random.choice(USER_AGENTS)},
        timeout=20,
        allow_redirects=False,
    )
    location = r.headers.get("Location", "")
    m = re.search(r"/search/(\d+)/", location)
    if not m:
        # 站点搜索接口偶发失败，重试一次
        r = session.post(
            f"{BASE}/search.html",
            data={"searchkey": keyword},
            headers={"User-Agent": random.choice(USER_AGENTS)},
            timeout=20,
            allow_redirects=False,
        )
        location = r.headers.get("Location", "")
        m = re.search(r"/search/(\d+)/", location)
    if not m:
        return [], None
    search_id = m.group(1)
    books = parse_book_items(_get(session, f"{BASE}/search/{search_id}/{page}.html"))
    return books, search_id


def get_search_page(session, search_id, page):
    """用已知搜索词ID直接翻页（避免重复 POST）"""
    return parse_book_items(_get(session, f"{BASE}/search/{search_id}/{page}.html"))
