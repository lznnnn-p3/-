#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""书海阁小说爬虫 - 加速稳定版

从 m.shuhaige.net 抓取小说全部章节，合并为单个 UTF-8 TXT 文件。
目录多线程抓取 + 章节多线程下载，具备目录完整性校验、断点续爬、
失败章节重跑能力。
"""

import argparse
import json
import os
import random
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from threading import Lock

import requests
from bs4 import BeautifulSoup

# Windows 终端编码修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    except Exception:
        pass

# ======================== 配置 ========================
def _resolve_base_dir():
    """确定数据根目录。

    - 源码运行：脚本所在目录
    - PyInstaller exe 运行：exe 所在目录（__file__ 指向临时解压目录，退出即删，不能用）
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = _resolve_base_dir()
BOOK_ID = "85814"
BASE_URL = f"https://m.shuhaige.net/{BOOK_ID}/"
DIR_WORKERS = 2
CH_WORKERS = 2              # 默认并发 2（实测 QPS≈2 稳定）
DIR_DELAY = 0.5
CH_DELAY = 0.5              # 全局请求间隔（所有线程共用）；实测 QPS 2 连续 300 请求稳定
MIN_DELAY = 0.2             # 间隔硬下限，防止设置过于激进（理论 QPS≤10）
MAX_WORKERS = 8             # 并发硬上限
MAX_RETRIES = 6
REQUEST_TIMEOUT = 25
MAX_PAGE_PER_CHAPTER = 20
BAN_COOLDOWN = 45           # 判定 IP 级封禁后的冷却秒数
MAX_DELAY = 15.0            # 动态间隔上限
BAN_GIVE_UP = 12            # 连续封禁达到此数即中止，避免长时间空转
TEST_FIRST = False


class SiteBannedError(Exception):
    """站点持续封禁，主动中止以便下次续跑"""


class CrawlStopped(Exception):
    """用户主动停止爬取"""


def interruptible_sleep(seconds, chunk=0.2, respect_stop=True):
    """可被 stop_flag 中断的休眠，避免停止时卡在长 sleep 上。

    respect_stop=False 供在线阅读使用：用户在下载里点"停止"不应影响阅读。
    """
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if respect_stop and stop_flag:
            raise CrawlStopped()
        time.sleep(min(chunk, max(0, end - time.monotonic())))

# 请求头池：轮换 UA 降低被识别为固定客户端的概率
# 注意：IP 级封禁时换 UA 无效，此处仅降低触发概率
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 13; SM-S901B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
]
OUTPUT_DIR = BASE_DIR / "output"
CACHE_DIR = BASE_DIR / "cache"

# GUI 进度回调钩子：set_notifier(fn) 后，fn(event, **data) 会被调用。
# 事件：status / progress / done / error。CLI 模式下为 None，行为不变。
notifier = None
stop_flag = False


def set_notifier(fn):
    """设置进度回调（GUI 调用）；fn(event, **kwargs)"""
    global notifier
    notifier = fn


def request_stop():
    """请求停止爬取（GUI 调用），在当前章节下载完后停下"""
    global stop_flag
    stop_flag = True


def _notify(event, **data):
    if notifier:
        try:
            notifier(event, **data)
        except Exception:
            pass  # 回调异常不影响爬取
AD_WORDS = [
    "小主，这个章节后面还有哦，请点击下一页继续阅读，后面更精彩！",
    "这章没有结束，请点击下一页继续阅读！",
    "本小章还未完，请点击下一页继续阅读后面精彩内容！",
    "请点击下一页继续阅读后面精彩内容！",
    "请点击下一页继续阅读",
    "更新速度全网最快。",
    "记住手机版网址：",
    "手机站全新改版升级地址：",
    "一秒記住『书海阁』",
    "【书海阁】",
    "一秒记住书海阁",
    "一秒记住",
    "书海阁小说网",
]
# ======================================================

stats_lock = Lock()
rate_lock = Lock()
last_request_time = 0.0
current_delay = CH_DELAY       # 动态请求间隔：限流时增大，成功后缓慢回落
consecutive_bans = 0           # 连续封禁计数，用于判定 IP 级封禁
total_chapters = 0
completed_count = 0
fail_count = 0
book_title = ""
session = None
temp_dir = None
log_lines = []
last_log_time = 0.0
progress_lock = Lock()


def create_session():
    """创建网络会话（UA 每次请求轮换，重试交给 safe_request）"""
    global session
    session = requests.Session()
    session.headers.update({
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "keep-alive",
        "Referer": "https://m.shuhaige.net/",
    })
    return session


def safe_request(url, use_session=None, respect_stop=True, fixed_delay=None):
    """全局限速 + UA 轮换 + 封禁感知退避的 HTTP GET 请求。

    站点对高速/固定客户端做 IP 级封禁。应对策略：
    1. 每次请求轮换 UA（降低被识别概率）
    2. 动态间隔：限流后增大、成功后缓慢回落
    3. 连续连接失败判定为 IP 级封禁，执行长冷却

    use_session: 传入独立 Session 时不使用全局 session（供在线阅读隔离）
    respect_stop: False 时不受"停止下载"的 stop_flag 影响（供在线阅读）
    fixed_delay: 指定时使用该固定间隔而非全局 current_delay（避免被下载限流拖慢）
    """
    global last_request_time, current_delay, consecutive_bans

    http = use_session if use_session is not None else session
    for attempt in range(1, MAX_RETRIES + 1):
        # 每次请求轮换 UA 和基础请求头
        headers = {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept-Language": random.choice([
                "zh-CN,zh;q=0.9,en;q=0.8",
                "zh-CN,zh;q=0.8",
                "zh;q=0.9,en;q=0.7",
            ]),
        }
        with rate_lock:
            now = time.monotonic()
            base_delay = fixed_delay if fixed_delay is not None else current_delay
            wait = max(0.0, base_delay + random.uniform(0, 0.3) - (now - last_request_time))
            if wait > 0:
                interruptible_sleep(wait, respect_stop=respect_stop)
            last_request_time = time.monotonic()
        try:
            resp = http.get(url, headers=headers, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            # 成功：连续封禁清零，动态间隔缓慢回落（但不低于基础值）
            consecutive_bans = 0
            current_delay = max(CH_DELAY, current_delay - 0.1)
            enc = resp.encoding
            if not enc or enc.lower() in ("iso-8859-1", "latin-1"):
                enc = resp.apparent_encoding or "utf-8"
            resp.encoding = enc
            text = resp.text
            if text.count("\ufffd") > max(5, len(text) // 1000):
                resp.encoding = "utf-8"
                text = resp.text
            return text
        except Exception as e:
            if attempt == MAX_RETRIES:
                raise
            is_conn = any(k in str(e).lower() for k in ("ssl", "connection", "timeout", "remote"))
            with rate_lock:
                consecutive_bans += 1 if is_conn else 0
                # 连续封禁过多：站点长时间封禁，主动中止而非无限空转
                if consecutive_bans >= BAN_GIVE_UP:
                    raise SiteBannedError(
                        f"站点持续封禁（连续 {consecutive_bans} 次），已中止以便下次续跑"
                    )
                # 动态间隔翻倍（有上限）
                current_delay = min(current_delay * 1.5, MAX_DELAY)
                # 连续 2 次以上连接失败 => 判定 IP 级封禁，长冷却
                if consecutive_bans >= 2:
                    wait = BAN_COOLDOWN + random.uniform(0, 10)
                    label = "IP级封禁冷却"
                else:
                    wait = min(attempt * 5, 30) + random.uniform(0, 3)
                    label = "限流" if is_conn else "错误"
            msg = f"{label}：{wait:.0f}s后重试({attempt}/{MAX_RETRIES})，间隔→{current_delay:.1f}s"
            with progress_lock:
                print(f"\n  [WARN] {msg} 连续封禁={consecutive_bans}", flush=True)
            _notify("rate_limit", text=msg, attempt=attempt, wait=wait,
                    bans=consecutive_bans, delay=current_delay)
            interruptible_sleep(wait, respect_stop=respect_stop)


def log_line(message):
    """线程安全的单行日志（不与进度条 \r 混用）"""
    with progress_lock:
        print(f"\n{message}", flush=True)


def clean_content(text):
    """清理广告和水印。

    保守原则（完整性优先）：只做精确字面替换，绝不用模糊正则吞掉正文。
    宁可留下个别广告，也不能误删一个字的正文。
    """
    for ad in AD_WORDS:
        text = text.replace(ad, "")
    # 只清理明确的书海阁水印网址（含中文-data 的书站域名），其余一律保留
    text = re.sub(r"https?://(m\.)?shuhaige\.net[^\s\u4e00-\u9fff]*", "", text, flags=re.I)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return text.strip()


# ========== 目录抓取 ==========

def parse_directory_page(html, base_url):
    """解析目录页 HTML，返回章节列表。纯函数，便于离线测试。"""
    soup = BeautifulSoup(html, "html.parser")
    chapters = []
    for a in soup.select("ul.read li a"):
        href = a.get("href", "")
        if href and href != "#":
            chapters.append({
                "title": a.get_text(strip=True),
                "url": base_url + href,
            })
    return chapters


def get_page_count(html):
    """从首页 HTML 提取目录总页数"""
    soup = BeautifulSoup(html, "html.parser")
    options = soup.select("span.pagenum select option")
    return len(options) if options else 1


def fetch_directory_page(page_url, page_idx):
    """抓取单页目录，失败时抛异常由主流程处理"""
    html = safe_request(page_url)
    return page_idx, parse_directory_page(html, "https://m.shuhaige.net")


def cache_dir(book_id):
    """同一个 book_id 只用一份缓存目录，统一放在 cache/ 下"""
    return CACHE_DIR / f"temp_{book_id}"


def directory_cache_path(book_id):
    return cache_dir(book_id) / "directory.json"


def save_directory_cache(book_id, chapters, title):
    """缓存目录，供 IP 封禁期续爬时复用，避免重复请求目录页"""
    path = directory_cache_path(book_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"title": title, "chapters": chapters}, f, ensure_ascii=False)


def load_directory_cache(book_id):
    """读取目录缓存；返回 (title, chapters) 或 None"""
    path = directory_cache_path(book_id)
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("chapters"):
            return data.get("title", ""), data["chapters"]
    except Exception:
        pass
    return None


def get_unfinished_books():
    """扫描 cache/ 返回未完成书籍列表。

    每本书从 cache/temp_<id>/ 反推：
    - 已缓存章节文件数 = 进度
    - directory.json 提供书名和总章节数
    返回字典列表，按最近修改时间倒序。
    """
    result = []
    if not CACHE_DIR.exists():
        return result
    for d in CACHE_DIR.iterdir():
        if not d.is_dir() or not d.name.startswith("temp_"):
            continue
        book_id = d.name[len("temp_"):]
        cached_files = sorted(
            f for f in d.glob("*.txt") if re.fullmatch(r"\d{6}\.txt", f.name)
            and f.stat().st_size > 0
        )
        count = len(cached_files)
        if count == 0:
            continue  # 空缓存不算未完成
        cached = load_directory_cache(book_id)
        if cached:
            title, chapters = cached
            total = len(chapters)
        else:
            title, total = f"book_id={book_id}", 0
        # 最后缓存的章节标题
        last_title = ""
        if cached_files:
            try:
                last = cached_files[-1].read_text(encoding="utf-8").split("\n")[0]
                last_title = last
            except Exception:
                pass
        mtime = max((f.stat().st_mtime for f in cached_files), default=d.stat().st_mtime)
        result.append({
            "book_id": book_id,
            "title": title,
            "done": count,
            "total": total,
            "last_chapter": last_title,
            "mtime": mtime,
        })
    result.sort(key=lambda x: x["mtime"], reverse=True)
    return result


def fetch_all_directory_pages(book_id):
    """抓取全部目录页，任何一页失败立即中止（防止静默丢章）"""
    global book_title, total_chapters
    base_url = f"https://m.shuhaige.net/{book_id}/"

    print(f"[目录] 抓取章节目录: {base_url}")
    html = safe_request(base_url)
    soup = BeautifulSoup(html, "html.parser")

    # 书名：三级回退
    for sel in ("p.name strong", "div.detail p.name strong", "div.detail p.name"):
        tag = soup.select_one(sel)
        if tag:
            book_title = tag.get_text(strip=True)
            break
    if not book_title:
        title_tag = soup.select_one("title")
        if title_tag:
            book_title = title_tag.get_text(strip=True).split("(")[0].split("_")[0].strip()
    if not book_title:
        book_title = "未知书名"
    print(f"[书名] {book_title}")

    total_pages = get_page_count(html)
    print(f"[分页] 共 {total_pages} 页，{DIR_WORKERS} 线程并行抓取...")

    options = soup.select("span.pagenum select option")
    page_urls = [
        ("https://m.shuhaige.net" + opt["value"], i + 1)
        for i, opt in enumerate(options)
    ] or [(base_url, 1)]

    # 首页已获取，直接解析复用
    results = {1: parse_directory_page(html, "https://m.shuhaige.net")}
    remaining = [(u, i) for u, i in page_urls if i > 1]

    if remaining:
        with ThreadPoolExecutor(max_workers=DIR_WORKERS) as executor:
            futures = {
                executor.submit(fetch_directory_page, u, i): (u, i)
                for u, i in remaining
            }
            for future in as_completed(futures):
                url, idx = futures[future]
                try:
                    page_idx, chapters = future.result()
                    results[page_idx] = chapters
                except Exception as e:
                    # 关键修复：目录页失败不再静默跳过
                    raise RuntimeError(f"目录第{idx}页抓取失败，已中止以防缺章: {url} -> {e}") from e
                done = len(results)
                pct = done * 100 // total_pages
                bar = "█" * (pct // 4) + "░" * (25 - pct // 4)
                print(f"\r  [{bar}] {pct}%  {done}/{total_pages}页", end="", flush=True)
        print()

    all_chapters = []
    for i in sorted(results):
        all_chapters.extend(results[i])

    total_chapters = len(all_chapters)
    print(f"[统计] 共 {total_chapters} 章\n")
    save_directory_cache(book_id, all_chapters, book_title)
    return all_chapters


# ========== 章节下载 ==========

def get_next_page_url(soup):
    """按文本语义查找同章下一页链接，返回 URL 或 None"""
    for pager in soup.select("div.pager"):
        for a in pager.select("a"):
            text = a.get_text(strip=True)
            href = a.get("href", "")
            if text == "下一页" and "_" in href:
                return "https://m.shuhaige.net" + href
    return None


def download_chapter(chapter, temp_dir):
    """下载单个章节（含多页），返回 (index, title, ok)"""
    global completed_count, fail_count, last_log_time
    idx = chapter["index"]
    title = chapter["title"]
    current_url = chapter["url"]

    if stop_flag:
        return (idx, title, None)  # None = 用户停止，不计入失败

    try:
        all_paragraphs = []
        page_count = 0
        current_url = chapter["url"]
        while current_url and page_count < MAX_PAGE_PER_CHAPTER:
            html = safe_request(current_url)
            soup = BeautifulSoup(html, "html.parser")
            for p in soup.select("div.content p"):
                text = p.get_text(strip=True)
                if text:
                    all_paragraphs.append(text)
            next_url = get_next_page_url(soup)
            if next_url:
                page_count += 1
            current_url = next_url

        if current_url:
            log_line(f"[WARN] [{idx}] {title} 超过 {MAX_PAGE_PER_CHAPTER} 页上限，内容可能截断")

        content = clean_content("\n".join(all_paragraphs))
        temp_path = os.path.join(temp_dir, f"{idx:06d}.txt")
        with open(temp_path, "w", encoding="utf-8") as f:
            f.write(f"{title}\n")
            f.write("─" * 40 + "\n")
            f.write(content)

        with stats_lock:
            completed_count += 1
            done = completed_count
        now = time.time()
        with progress_lock:
            if now - last_log_time > 0.5 or done == total_chapters:
                last_log_time = now
                bar_len = 30
                filled = int(bar_len * done / total_chapters) if total_chapters else 0
                bar = "█" * filled + "░" * (bar_len - filled)
                extra = f" +{page_count}页" if page_count else ""
                pct = done * 100 // total_chapters if total_chapters else 0
                print(f"\r[{bar}] {pct}% {done}/{total_chapters}{extra}  {title}", end="", flush=True)
        _notify("progress", done=done, total=total_chapters, title=title, pages=page_count)
        return (idx, title, True)
    except (SiteBannedError, CrawlStopped):
        raise  # 封禁/停止，透传给主入口
    except Exception as e:
        with stats_lock:
            fail_count += 1
            completed_count += 1
        log_line(f"[FAIL] [{idx}] {title}: {e}")
        return (idx, title, False)


# ========== 合并 ==========

def safe_filename(title):
    """Windows 安全文件名（含结尾点号/空格处理）"""
    name = re.sub(r'[\\/*?:"<>|]', "", title)
    return name.rstrip(". ")


def merge_temp_files(title, output_file=None):
    """按文件名序号合并临时目录下所有章节文件，返回实际写入章节数"""
    if output_file is None:
        output_file = OUTPUT_DIR / f"{safe_filename(title)}.txt"
    output_file = Path(output_file)
    # 若传入的是目录（GUI 的输出目录），自动拼上书名文件名
    if output_file.is_dir():
        output_file = output_file / f"{safe_filename(title)}.txt"
    output_file.parent.mkdir(parents=True, exist_ok=True)

    files = sorted(
        f for f in os.listdir(temp_dir)
        if re.fullmatch(r"\d{6}\.txt", f) and os.path.getsize(os.path.join(temp_dir, f)) > 0
    )
    print(f"\n[合并] 正在按序合并 {len(files)} 章...")
    written = 0
    with open(output_file, "w", encoding="utf-8") as out:
        out.write(f"{title}\n")
        out.write("=" * 60 + "\n")
        first = True
        for name in files:
            if not first:
                out.write("\n\n")
            with open(os.path.join(temp_dir, name), "r", encoding="utf-8") as tf:
                out.write(tf.read())
            first = False
            written += 1
    return written, output_file


def write_failed_list(failed, title):
    """失败章节写入独立文件，供 --retry-failed 使用"""
    if not failed:
        return None
    path = OUTPUT_DIR / f"{safe_filename(title)}.failed.txt"
    with open(path, "w", encoding="utf-8") as f:
        for idx, item in failed:
            f.write(f"{idx}\t{item['title']}\t{item['url']}\n")
    return path


def read_failed_list(title):
    path = OUTPUT_DIR / f"{safe_filename(title)}.failed.txt"
    if not path.exists():
        return []
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) == 3:
                items.append({
                    "index": int(parts[0]),
                    "title": parts[1],
                    "url": parts[2],
                })
    return items


# ========== 主流程 ==========

def parse_args():
    p = argparse.ArgumentParser(description="书海阁小说爬虫 - 加速稳定版")
    p.add_argument("book_id", nargs="?", default=BOOK_ID, help="书籍 ID（默认从网址中提取）")
    p.add_argument("--workers", type=int, default=CH_WORKERS, help=f"章节下载并发数（默认 {CH_WORKERS}）")
    p.add_argument("--dir-workers", type=int, default=DIR_WORKERS, help=f"目录抓取并发数（默认 {DIR_WORKERS}）")
    p.add_argument("--delay", type=float, default=CH_DELAY, help=f"全局请求间隔秒（默认 {CH_DELAY}，限流时会自动增大）")
    p.add_argument("--test", action="store_true", help="仅下载前 5 章测试")
    p.add_argument("--retry-failed", action="store_true", help="只重跑上次失败的章节")
    p.add_argument("--output", help="自定义输出 TXT 路径")
    return p.parse_args()


def crawl(book_id, workers=None, dir_workers=None, delay=None,
          test=False, retry_failed=False, output=None):
    """可编程爬取入口（GUI 调用）。返回输出文件路径。

    进度通过 set_notifier() 注册的回调上报。
    """
    global temp_dir, total_chapters, CH_WORKERS, DIR_WORKERS, current_delay, stop_flag, completed_count
    global notifier
    stop_flag = False
    completed_count = 0
    # 硬性上限：防止设置过于激进触发站点封禁
    CH_WORKERS = min(MAX_WORKERS, max(1, workers if workers is not None else CH_WORKERS))
    DIR_WORKERS = min(MAX_WORKERS, max(1, dir_workers if dir_workers is not None else DIR_WORKERS))
    current_delay = max(MIN_DELAY, delay if delay is not None else CH_DELAY)

    print("=" * 60)
    print("  书海阁小说爬虫 - 加速稳定版")
    print(f"  URL: https://m.shuhaige.net/{book_id}/")
    print(f"  目录: {DIR_WORKERS}线程 | 章节: {CH_WORKERS}线程 | 全局间隔: {current_delay}s（限流自动增大）")
    print("=" * 60)
    print()
    _notify("status", text=f"正在初始化《{book_id}》...")

    create_session()
    print("[网络] Session 就绪\n")

    global book_title
    if retry_failed:
        # 重跑模式：先取书名（失败列表以书名为 key），再读取待重跑章节
        html = safe_request(f"https://m.shuhaige.net/{book_id}/")
        soup = BeautifulSoup(html, "html.parser")
        tag = soup.select_one("p.name strong") or soup.select_one("title")
        book_title = tag.get_text(strip=True).split("(")[0] if tag else "未知书名"
        chapters = read_failed_list(book_title)
        if not chapters:
            print(f"[提示] 《{book_title}》没有待重跑的失败章节")
            session.close()
            return
        print(f"[重跑] 《{book_title}》读取 {len(chapters)} 个失败章节")
    else:
        # 优先用目录缓存：IP 封禁期也能从断点续爬，无需重复请求目录页
        cached = load_directory_cache(book_id) if not test else None
        if cached:
            book_title, chapters = cached
            print(f"[目录缓存] 《{book_title}》读取 {len(chapters)} 章（跳过网络请求）")
        else:
            chapters = fetch_all_directory_pages(book_id)
        if not chapters:
            print("[FAIL] 未找到任何章节")
            session.close()
            return

    # 测试模式
    if test:
        chapters = chapters[:5]
        total_chapters = len(chapters)
        print(f"[测试] 仅下载前 {total_chapters} 章")

    # 缓存目录：同一个 book_id 只用一份 temp_{book_id}，全量/续爬共用。
    # --test 用独立临时目录且用完即删，不落地到缓存，避免污染全量进度。
    if test:
        import tempfile
        temp_dir = tempfile.mkdtemp(prefix=f"temp_{book_id}_test_")
    else:
        cache_path = cache_dir(book_id)
        cache_path.mkdir(parents=True, exist_ok=True)
        temp_dir = str(cache_path)

    if not retry_failed:
        for i, ch in enumerate(chapters):
            ch["index"] = i

    # 断点续爬：已完成且非空的章节直接跳过
    pending = []
    for ch in chapters:
        tp = os.path.join(temp_dir, f"{ch['index']:06d}.txt")
        if os.path.exists(tp) and os.path.getsize(tp) > 0:
            continue
        pending.append(ch)
    skipped = len(chapters) - len(pending)
    if skipped:
        print(f"[续爬] 检测到 {skipped} 个已完成章节，跳过；只下载剩余 {len(pending)} 章")
    else:
        print("[新任务] 无未完成缓存，开始完整下载")

    total_chapters = len(chapters)
    # 续传时把已跳过的章节计入进度，GUI 进度条从 skipped 处继续
    completed_count = skipped
    if skipped:
        _notify("progress", done=skipped, total=total_chapters,
                title="（续传，跳过已完成章节）", pages=0)
    print(f"[下载] 开始下载 {len(pending)} / {total_chapters} 章...\n")
    start_time = time.time()
    failed_list = []
    stopped = False

    if pending:
        with ThreadPoolExecutor(max_workers=CH_WORKERS) as executor:
            futures = {executor.submit(download_chapter, ch, temp_dir): ch for ch in pending}
            try:
                for future in as_completed(futures):
                    idx, title, ok = future.result()
                    if ok is None:
                        continue  # 用户主动停止，不计失败
                    if not ok:
                        failed_list.append((idx, futures[future]))
            except CrawlStopped:
                # 用户停止：取消所有未开始的任务，不再等待
                stopped = True
                for f in futures:
                    f.cancel()
                print("\n[停止] 用户中止，已取消剩余任务")

    elapsed = time.time() - start_time
    success = total_chapters - len(failed_list)
    if stopped:
        success = sum(1 for i in range(total_chapters)
                      if os.path.exists(os.path.join(temp_dir, f"{i:06d}.txt")))
        print(f"\n[停止] 已完成 {success}/{total_chapters} 章，缓存已保留")
        session.close()
        _notify("stopped", done=success, total=total_chapters, title=book_title)
        # 重置停止标志，避免影响后续在线阅读（在线阅读也走 safe_request）
        stop_flag = False
        notifier = None
        return ""
    print(f"\n[OK] {success}/{total_chapters} 章成功, {len(failed_list)} 失败")
    print(f"[耗时] {elapsed:.1f} 秒 ({elapsed / 60:.1f} 分钟)")

    # 合并（仅非测试模式输出正式文件）
    _notify("status", text="正在合并章节...")
    if not test:
        written, out_path = merge_temp_files(book_title, output)
        print(f"[合并] 写入 {written} 章")
        if not retry_failed and written < total_chapters:
            print(f"[WARN] 合并写入 {written} 章，少于目录 {total_chapters} 章！")
        failed_path = write_failed_list(failed_list, book_title)
        if failed_path:
            print(f"[失败列表] {failed_path}（可用 --retry-failed 重跑）")
        elif retry_failed:
            # 重跑全部成功，删掉失败列表
            Path(OUTPUT_DIR / f"{safe_filename(book_title)}.failed.txt").unlink(missing_ok=True)
        size = os.path.getsize(out_path)
        print(f"\n[文件] {out_path}: {size / 1024:.1f} KB")
    else:
        # 测试模式也合并，输出到测试文件
        written, out_path = merge_temp_files(book_title, output or str(BASE_DIR / "test_output.txt"))
        print(f"[测试合并] 写入 {written} 章 -> {out_path}")

    if test:
        # 测试模式：临时目录用完即删，不碰正式缓存
        shutil.rmtree(temp_dir, ignore_errors=True)
    elif not failed_list:
        # 正式模式且全部成功：清理缓存（章节文件 + 目录缓存）
        shutil.rmtree(temp_dir, ignore_errors=True)
    # 有失败时保留缓存，供下次运行同一命令自动续传
    session.close()
    print("\n[完成] 全部完成!")
    _notify("done", output=str(out_path), written=written, success=success,
            total=total_chapters, failed=len(failed_list), title=book_title)
    return str(out_path)


def main():
    """CLI 入口：解析参数后调用 crawl()"""
    args = parse_args()
    return crawl(
        book_id=args.book_id,
        workers=args.workers,
        dir_workers=args.dir_workers,
        delay=args.delay,
        test=args.test,
        retry_failed=args.retry_failed,
        output=args.output,
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[WARN] 用户中断，缓存已保留，下次运行可续传")
        sys.exit(0)
    except SiteBannedError as e:
        print(f"\n\n[中止] {e}")
        print("缓存已保留，等站点解封后运行同一命令即可续传")
        sys.exit(2)
    except Exception as e:
        print(f"\n\n[错误] {e}")
        import traceback
        traceback.print_exc()
        raise
