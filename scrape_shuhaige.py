#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
书海阁小说爬虫 - 加速版
从 m.shuhaige.net 爬取小说全部章节，保存为单个 TXT 文件。
目录多线程抓取 + 章节多线程下载，0.3s 请求间隔。
"""

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import time
import os
import re
import sys
import shutil
import random
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Windows 终端编码修复
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    except Exception:
        pass

# ======================== 配置 ========================
BOOK_ID = "117674"
BASE_URL = f"https://m.shuhaige.net/{BOOK_ID}/"
OUTPUT_FILE = "小说.txt"
DIR_WORKERS = 2             # 目录抓取并发
CH_WORKERS = 8              # 章节下载并发
DIR_DELAY = 0.8             # 目录页请求间隔
CH_DELAY = 0.6              # 章节页请求间隔
MAX_RETRIES = 5             # 最大重试次数
REQUEST_TIMEOUT = 25        # 请求超时（秒）
TEST_FIRST = True           # True: 仅下载前 5 章测试
# ======================================================

# 全局状态
stats_lock = Lock()
total_chapters = 0
completed_count = 0
fail_count = 0
book_title = ""
session = None
temp_dir = None
log_lines = []              # 收集的日志行（避免进度条覆盖）
last_log_time = 0


def create_session():
    """创建带重试适配器的 requests.Session"""
    global session
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "keep-alive",
        "Referer": "https://m.shuhaige.net/",
    })
    retry_strategy = Retry(
        total=2, backoff_factor=3,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry_strategy, pool_connections=20, pool_maxsize=50)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def safe_request(url, delay=CH_DELAY):
    """带自适应退避的 HTTP GET 请求"""
    current_delay = delay
    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            time.sleep(current_delay + random.uniform(0, 0.15))
            resp = session.get(url, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            resp.encoding = "utf-8"
            return resp.text
        except Exception as e:
            last_error = e
            is_conn = any(k in str(e).lower() for k in ["ssl", "connection", "timeout", "remote"])
            if attempt < MAX_RETRIES:
                # 连接错误 = 可能是限流，加倍等待
                wait = (attempt * 8) if is_conn else (attempt * 3)
                current_delay = min(current_delay * 2, 10.0)  # 自适应增加延迟，上限 10s
                print(f"\n  [WARN] {'限流' if is_conn else '错误'}，{wait}s后重试({attempt}/{MAX_RETRIES}) delay→{current_delay:.1f}s")
                time.sleep(wait)
    raise last_error


def clean_content(text):
    """清理广告和水印"""
    ad_lines = [
        "小主，这个章节后面还有哦，请点击下一页继续阅读，后面更精彩！",
        "这章没有结束，请点击下一页继续阅读！",
        "本小章还未完，请点击下一页继续阅读后面精彩内容！",
        "请点击下一页继续阅读后面精彩内容！",
        "请点击下一页继续阅读",
        "无错的章节将持续在书海阁小说网更新，站内无任何广告，还请大家收藏和推荐书海阁小说网！",
        "更新速度全网最快。",
        "记住手机版网址：",
        "手机站全新改版升级地址：",
        "一秒記住『书海阁』",
        "【书海阁】",
        "一秒记住书海阁",
        "一秒记住",
        "书海阁小说网",
    ]
    for ad in ad_lines:
        text = text.replace(ad, "")
    text = re.sub(r"喜欢.*?请大家收藏[：:]\s*\S*", "", text)
    text = re.sub(r"喜欢.*?请大家收藏[^。\n]*[。\n]?", "", text)
    text = re.sub(r"[\(（]?\s*[mw]+\.[shuhaige]+\.[netcom]+\s*[\)）]?", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"数据来源[：:]\s*\S*", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return text.strip()


# ========== 目录抓取（多线程）==========

def fetch_directory_page(page_url, page_idx, total_pages):
    """抓取单页目录，返回章节列表"""
    try:
        html = safe_request(page_url, delay=DIR_DELAY)
        soup = BeautifulSoup(html, "html.parser")
        chapters = []
        for a in soup.select("ul.read li a"):
            href = a.get("href", "")
            if href:
                chapters.append({
                    "title": a.get_text(strip=True),
                    "url": "https://m.shuhaige.net" + href,
                })
        return (page_idx, chapters, None)
    except Exception as e:
        return (page_idx, [], str(e))


def fetch_all_directory_pages():
    """多线程抓取所有目录页，返回有序章节列表"""
    global book_title, total_chapters

    print(f"[目录] 抓取章节目录: {BASE_URL}")

    # 先获取首页确定书名和总页数
    html = safe_request(BASE_URL, delay=DIR_DELAY)
    soup = BeautifulSoup(html, "html.parser")

    # 书名
    for sel in ["p.name strong", "div.detail p.name strong", "div.detail p.name"]:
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

    # 获取分页 URL
    page_options = soup.select("span.pagenum select option")
    if page_options:
        page_urls = [
            ("https://m.shuhaige.net" + opt["value"], i+1)
            for i, opt in enumerate(page_options)
        ]
    else:
        page_urls = [(BASE_URL, 1)]

    total_pages = len(page_urls)
    print(f"[分页] 共 {total_pages} 页，{DIR_WORKERS} 线程并行抓取...")

    # 解析首页（已经在 soup 中）
    first_page_chapters = []
    for a in soup.select("ul.read li a"):
        href = a.get("href", "")
        if href:
            first_page_chapters.append({
                "title": a.get_text(strip=True),
                "url": "https://m.shuhaige.net" + href,
            })

    results = {1: first_page_chapters}
    skipped = []

    # 多线程抓取剩余页面
    remaining = [(url, idx) for url, idx in page_urls if idx > 1]

    if remaining:
        with ThreadPoolExecutor(max_workers=DIR_WORKERS) as executor:
            futures = {
                executor.submit(fetch_directory_page, url, idx, total_pages): idx
                for url, idx in remaining
            }
            for future in as_completed(futures):
                page_idx, chapters, error = future.result()
                if error:
                    skipped.append(page_idx)
                    print(f"\r  [WARN] 第{page_idx}页跳过: {error[:60]}")
                results[page_idx] = chapters

                # 进度
                done = len(results)
                pct = done * 100 // total_pages
                bar = "█" * (pct // 4) + "░" * (25 - pct // 4)
                print(f"\r  [{bar}] {pct}%  {done}/{total_pages}页",
                      end="", flush=True)
        print()

    # 按页码排序合并
    all_chapters = []
    for i in sorted(results.keys()):
        all_chapters.extend(results[i])

    if skipped:
        print(f"[WARN] 跳过 {len(skipped)} 页: {skipped}")

    total_chapters = len(all_chapters)
    print(f"[统计] 共 {total_chapters} 章\n")
    return all_chapters


# ========== 章节下载 ==========

def download_chapter(chapter):
    """下载单个章节（含多页），返回 (index, title, content_or_None)"""
    idx = chapter["index"]
    title = chapter["title"]
    url = chapter["url"]

    try:
        all_paragraphs = []
        current_url = url
        page_count = 0

        while current_url and page_count < 20:
            html = safe_request(current_url, delay=CH_DELAY)
            soup = BeautifulSoup(html, "html.parser")

            for p in soup.select("div.content p"):
                text = p.get_text(strip=True)
                if text:
                    all_paragraphs.append(text)

            # 检查同章翻页
            first_pager = soup.select_one("div.pager")
            next_page_url = None
            if first_pager:
                links = first_pager.select("a")
                if len(links) >= 3:
                    third = links[2]
                    if "下一页" in third.get_text(strip=True) and "下一章" not in third.get_text(strip=True):
                        nh = third.get("href", "")
                        if nh and "_" in nh:
                            next_page_url = "https://m.shuhaige.net" + nh
                            page_count += 1
            current_url = next_page_url

        content = "\n".join(all_paragraphs)
        content = clean_content(content)

        # 写入临时文件
        temp_path = os.path.join(temp_dir, f"{idx:06d}.txt")
        with open(temp_path, "w", encoding="utf-8") as f:
            f.write(f"{title}\n")
            f.write("─" * 40 + "\n")
            f.write(content)

        # 更新进度（节流输出）
        with stats_lock:
            global completed_count, last_log_time
            completed_count += 1
            done = completed_count

        now = time.time()
        if now - last_log_time > 0.5 or done == total_chapters:
            last_log_time = now
            bar_len = 30
            total = total_chapters
            filled = int(bar_len * done / total) if total else 0
            bar = "█" * filled + "░" * (bar_len - filled)
            extra = f" +{page_count}页" if page_count else ""
            pct = done * 100 // total if total else 0
            print(f"\r[{bar}] {pct}% {done}/{total}{extra}  {title}", end="", flush=True)

        return (idx, title, True)

    except Exception as e:
        with stats_lock:
            global fail_count
            fail_count += 1
            completed_count += 1
        print(f"\n  [FAIL] [{idx}] {title}: {e}")
        return (idx, title, False)


# ========== 合并 ==========

def merge_temp_files(total):
    """按序号合并所有临时文件"""
    global OUTPUT_FILE
    safe_title = re.sub(r'[\\/*?:"<>|]', "", book_title)
    OUTPUT_FILE = os.path.join("output", f"{safe_title}.txt")

    # 确保 output 目录存在
    os.makedirs("output", exist_ok=True)

    print(f"\n[合并] 正在按序合并 {total} 章...")
    written = 0
    with open(OUTPUT_FILE, "w", encoding="utf-8") as out:
        out.write(f"{book_title}\n")
        out.write("=" * 60 + "\n")
        first = True
        for i in range(total):
            tp = os.path.join(temp_dir, f"{i:06d}.txt")
            if os.path.exists(tp):
                if not first:
                    out.write("\n\n")
                with open(tp, "r", encoding="utf-8") as tf:
                    out.write(tf.read())
                first = False
                written += 1
    return written


# ========== 主流程 ==========

def main():
    global OUTPUT_FILE, temp_dir, total_chapters

    print("=" * 60)
    print("  书海阁小说爬虫 - 加速版")
    print(f"  URL: {BASE_URL}")
    print(f"  目录: {DIR_WORKERS}线程×{DIR_DELAY}s | 章节: {CH_WORKERS}线程×{CH_DELAY}s")
    print("=" * 60)
    print()

    # 0. 创建网络会话
    create_session()
    print("[网络] Session 就绪\n")

    # 1. 多线程抓取目录
    chapters = fetch_all_directory_pages()
    if not chapters:
        print("[FAIL] 未找到任何章节")
        return

    # 2. 创建临时目录
    temp_dir = f"temp_{BOOK_ID}"
    os.makedirs(temp_dir, exist_ok=True)

    # 3. 添加序号
    for i, ch in enumerate(chapters):
        ch["index"] = i

    # 4. 测试模式
    if TEST_FIRST:
        chapters = chapters[:5]
        total_chapters = len(chapters)
        print(f"[测试] 仅下载前 {total_chapters} 章")

    # 5. 多线程下载章节
    print(f"[下载] 开始下载 {total_chapters} 章...\n")
    start_time = time.time()

    failed_list = []

    with ThreadPoolExecutor(max_workers=CH_WORKERS) as executor:
        futures = {executor.submit(download_chapter, ch): ch for ch in chapters}
        for future in as_completed(futures):
            idx, title, ok = future.result()
            if not ok:
                failed_list.append((idx, title))

    print("\n")

    elapsed = time.time() - start_time
    success = total_chapters - fail_count

    print(f"[OK] {success}/{total_chapters} 章成功, {fail_count} 失败")
    print(f"[耗时] {elapsed:.1f} 秒 ({elapsed/60:.1f} 分钟)")

    # 6. 合并
    written = merge_temp_files(total_chapters)
    print(f"[合并] 写入 {written} 章")

    # 7. 清理
    shutil.rmtree(temp_dir, ignore_errors=True)
    if session:
        session.close()

    file_size = os.path.getsize(OUTPUT_FILE)
    print(f"\n[文件] {OUTPUT_FILE}: {file_size/1024:.1f} KB ({file_size/1024/1024:.1f} MB)")
    print(f"[路径] {os.path.abspath(OUTPUT_FILE)}")

    if failed_list:
        print(f"\n[WARN] {len(failed_list)} 章失败")
    print("\n[完成] 全部完成!")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[WARN] 用户中断")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n[错误] {e}")
        import traceback
        traceback.print_exc()
        raise
