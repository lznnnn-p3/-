# -*- coding: utf-8 -*-
"""txt808.cc（80电子书）数据接口：搜索 + 详情 + 下载直链解析。

只负责"找书/取直链"，实际文件下载由 download_worker.py 完成。
"""
import random
import re
import time
from urllib.parse import unquote, urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://www.txt808.cc"


class SearchRateLimit(Exception):
    """站点限制搜索频率（间隔约 30 秒）。"""


USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 13; SM-S901B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
]


def create_session():
    s = requests.Session()
    s.headers.update({
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": BASE + "/",
    })
    return s


def _get(session, url, retries=3):
    """带简单重试的 GET，显式按 UTF-8 解码（站点 charset=utf-8）。"""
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


def _field(text, pattern):
    m = re.search(pattern, text)
    return m.group(1).strip() if m else ""


def parse_search_results(html):
    """解析搜索结果页，返回 [{title, url, author, category, intro}, ...]。纯函数，便于测试。"""
    soup = BeautifulSoup(html, "html.parser")
    books = []
    seen = set()
    for sl in soup.select("div.slist"):
        title_a = None
        for a in sl.select("a[href]"):
            href = a.get("href", "")
            if re.search(r"/txt\d+\.html", href) and "《" in a.get_text():
                title_a = a
                break
        if not title_a:
            continue
        url = urljoin(BASE, title_a["href"])
        if url in seen:
            continue
        seen.add(url)

        xm = sl.select_one("p.xm")
        xm_text = xm.get_text(" ", strip=True) if xm else ""
        category = _field(xm_text, r"小说类别：\s*(.+?)\s+小说作者：")
        author = _field(xm_text, r"小说作者：\s*(.+)$")

        intro = ""
        for p in sl.select("p"):
            t = p.get_text(" ", strip=True)
            if t.startswith("小说简介："):
                intro = t.replace("小说简介：", "", 1).strip()
                break

        books.append({
            "title": title_a.get_text(strip=True),
            "url": url,
            "author": author,
            "category": category,
            "intro": intro,
        })
    return books


def search_books(session, keyword):
    """POST 搜索，跟随 302 到结果页后解析。

    站点的限流页和"没有搜索到相关内容"页共用同一个「信息提示」模板，
    所以只能靠限流页独有的文案识别限流，不能用 <title>信息提示</title>
    判断，否则会把正常的"无结果"误报成限流。
    """
    data = {"show": "title", "keyboard": keyword, "tbname": "download", "tempid": "1"}
    for attempt in range(2):
        r = session.post(
            BASE + "/e/search/index.php",
            data=data,
            headers={"User-Agent": random.choice(USER_AGENTS)},
            timeout=20,
        )
        r.raise_for_status()
        r.encoding = "utf-8"
        # 只有限流页独有的文案才算限流；"没有搜索到相关的内容"是正常空结果
        if "系统限制的搜索时间间隔" in r.text:
            if attempt == 0:
                session.cookies.pop("ngojmlastsearchtime", None)
                continue
            raise SearchRateLimit("操作过于频繁，请稍后再试")
        return parse_search_results(r.text)  # 无结果时返回空列表


def parse_detail(html, page_url):
    """解析详情页，返回书籍信息 dict。纯函数，便于测试。"""
    soup = BeautifulSoup(html, "html.parser")
    # 标题：优先 h2（详情页书籍名），再从 title 取「XXX TXT下载」前缀
    h2 = soup.find("h2")
    title = h2.get_text(strip=True) if h2 else ""
    if not title:
        title = _field(soup.title.get_text() if soup.title else "", r"《([^》]+)》")

    nr = soup.select_one("div.nrlist") or soup.select_one("div.detail")
    info = nr.get_text(" ", strip=True) if nr else soup.get_text(" ", strip=True)
    author = _field(info, r"小说作者：\s*(\S+)")
    status = _field(info, r"小说状态：\s*(\S+)")
    category = _field(info, r"小说分类：\s*(\S+)")
    size = _field(info, r"小说大小：\s*([\d.]+\s*[KMGT]?B)")
    date = _field(info, r"发布时间[:：]\s*(\d{4}-\d{2}-\d{2})")

    intro = ""
    soft = soup.select_one("div.softsay_title")
    if soft:
        t = soft.get_text(" ", strip=True)
        t = re.sub(r"^TXT小说《[^》]+》内容简介\s*", "", t)
        intro = t.split("声明：")[0].strip()

    down_url = ""
    for a in soup.select('a[href*="/down/"]'):
        if "下载" in a.get_text():
            down_url = urljoin(page_url, a["href"])
            break

    return {
        "title": title,
        "author": author,
        "status": status,
        "category": category,
        "size": size,
        "date": date,
        "intro": intro,
        "detail_url": page_url,
        "down_url": down_url,
    }


def get_detail(session, url):
    return parse_detail(_get(session, url), url)


def parse_download_links(html):
    """解析下载页，返回 [{url, filename}, ...]（下载地址1/2）。纯函数，便于测试。"""
    soup = BeautifulSoup(html, "html.parser")
    links = []
    for li in soup.select("li"):
        if "下载地址" not in li.get_text():
            continue
        a = li.select_one('a[href^="http"]')
        if not a:
            continue
        href = a.get("href", "").strip()
        if ".txt" not in href.lower():
            continue
        fname = a.get("download", "").strip() or unquote(href.rsplit("/", 1)[-1])
        if not fname.lower().endswith(".txt"):
            fname += ".txt"
        links.append({"url": href, "filename": fname})
    return links


def get_download_links(session, down_url):
    return parse_download_links(_get(session, down_url))
