"""抖音爬虫 - 关键词搜索 + 提取视频链接"""
import asyncio
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx
from playwright.async_api import async_playwright

from ._signing import get_a_bogus

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

SEARCH_API = "https://www.douyin.com/aweme/v1/web/general/search/single/"

PROFILE_DIR = Path(__file__).parent.parent.parent / "data" / "profiles" / "douyin"
COOKIE_FILE = PROFILE_DIR / "cookies.json"
TOKEN_FILE = PROFILE_DIR / "ms_token.txt"


def _random_webid() -> str:
    return "".join(
        str(int(1e7)) + str(int(1e3)) + str(int(4e3)) + str(int(8e3)) + str(int(1e11))
    ).replace("-", "")[:19]


async def _save_session(context, page) -> None:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cookies = await context.cookies()
    COOKIE_FILE.write_text(json.dumps(cookies, ensure_ascii=False), encoding="utf-8")
    ms_token = await page.evaluate("() => localStorage.getItem('xmst')")
    if ms_token:
        TOKEN_FILE.write_text(ms_token, encoding="utf-8")


async def _load_session(context: dict):
    """加载 cookie 和 msToken"""
    ms_token = ""
    if COOKIE_FILE.exists():
        try:
            cookies = json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
            await context.add_cookies(cookies)
        except Exception:
            pass
    else:
        return False, ""
    if TOKEN_FILE.exists():
        ms_token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    return True, ms_token


async def login() -> dict:
    """登录抖音，返回 {'cookies': dict, 'ms_token': str}"""
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1920, "height": 1080},
        )

        page = await context.new_page()
        has_session, ms_token = await _load_session(context)
        await page.goto("https://www.douyin.com", wait_until="domcontentloaded")

        if has_session:
            await page.reload()
            await asyncio.sleep(3)
            current_url = page.url
            if "/user/" in current_url or "login" not in current_url.lower():
                print("  [抖音] 已登录（cookie 有效）")
                if not ms_token:
                    ms_token = await page.evaluate("() => localStorage.getItem('xmst')") or ""
                    if ms_token:
                        TOKEN_FILE.write_text(ms_token, encoding="utf-8")
                cookies = await context.cookies()
                await browser.close()
                return {"cookies": {c["name"]: c["value"] for c in cookies}, "ms_token": ms_token}

        print("  [抖音] 请在弹出的浏览器中扫码登录...")
        for _ in range(120):
            await asyncio.sleep(1)
            current_url = page.url
            if "/user/" in current_url or "recommend" in current_url:
                print("  [抖音] 登录成功")
                break

        await _save_session(context, page)
        cookies = await context.cookies()
        ms_token = await page.evaluate("() => localStorage.getItem('xmst')") or ""
        await browser.close()
        return {"cookies": {c["name"]: c["value"] for c in cookies}, "ms_token": ms_token}


def _cookies_to_header(cookies: dict) -> str:
    return "; ".join(f"{k}={v}" for k, v in cookies.items())


def _build_headers(cookies: dict) -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Origin": "https://www.douyin.com",
    }


async def search(keywords: str, count: int = 20, session: dict | None = None, logs: list | None = None) -> list[dict]:
    """搜索抖音视频，session = {'cookies': {...}, 'ms_token': '...'}"""
    if session is None:
        session = await login()
    cookies = session["cookies"]
    ms_token = session.get("ms_token", "")

    results = []
    search_id = ""

    async with httpx.AsyncClient(timeout=30) as client:
        for page in range(max(1, count // 15 + 2)):
            offset = page * 15
            keyword_encoded = quote(keywords)

            common = {
                "device_platform": "webapp",
                "aid": "6383",
                "channel": "channel_pc_web",
                "version_code": "190600",
                "version_name": "19.6.0",
                "update_version_code": "170400",
                "pc_client_type": "1",
                "cookie_enabled": "true",
                "browser_language": "zh-CN",
                "browser_platform": "MacIntel",
                "browser_name": "Chrome",
                "browser_version": "125.0.0.0",
                "browser_online": "true",
                "engine_name": "Blink",
                "os_name": "Mac OS",
                "os_version": "10.15.7",
                "cpu_core_num": "8",
                "device_memory": "8",
                "platform": "PC",
                "downlink": "10",
                "effective_type": "4g",
                "round_trip_time": "50",
                "webid": _random_webid(),
            }
            if ms_token:
                common["msToken"] = ms_token

            query_params = {
                **common,
                "search_channel": "aweme_general",
                "enable_history": "1",
                "keyword": keywords,
                "search_source": "tab_search",
                "query_correct_type": "1",
                "is_filter_search": "0",
                "from_group_id": "7378810571505847586",
                "offset": offset,
                "count": min(15, count - len(results)),
                "need_filter_settings": "1",
                "list_type": "multi",
                "search_id": search_id,
            }

            # a_bogus is NOT needed for search (MediaCrawler explicitly skips it)
            referer = f"https://www.douyin.com/search/{keyword_encoded}?aid=f594bbd9-a0e2-4651-9319-ebe3cb6298c1&type=general"
            import urllib.parse
            headers = {
                **_build_headers(cookies),
                "Referer": urllib.parse.quote(referer, safe=":/"),
                "Host": "www.douyin.com",
            }

            try:
                resp = await client.get(
                    SEARCH_API,
                    params=query_params,
                    headers=headers,
                )
                data = resp.json()
                status_code = data.get("status_code") if isinstance(data, dict) else None
                status_msg = data.get("status_msg", "") if isinstance(data, dict) else ""

                if logs is not None:
                    logs.append(f"第{page+1}页 API: HTTP {resp.status_code}, code={status_code}, msg={status_msg}")

                if resp.status_code != 200 or status_code != 0:
                    msg = f"API异常: HTTP={resp.status_code}, code={status_code}, msg={status_msg}"
                    if logs is not None:
                        logs.append(msg)
                    print(f"  [抖音] {msg}")
                    break

                # 获取下一页的 search_id
                search_id = data.get("extra", {}).get("logid", "") if isinstance(data, dict) else ""
                items = data.get("data", []) if isinstance(data, dict) else []
                if logs is not None:
                    logs.append(f"第{page+1}页 获取 {len(items)} 条原始数据")

                for item in items:
                    aweme = item.get("aweme_info") or item.get("aweme_mix_info", {}).get("mix_items", [{}])[0]
                    if not aweme.get("aweme_id"):
                        continue

                    video_urls = []
                    video_info = aweme.get("video", {})
                    for key in ["play_addr_h264", "play_addr", "play_addr_256"]:
                        addr = video_info.get(key, {})
                        urls = addr.get("url_list", [])
                        if urls:
                            video_urls = urls
                            break

                    author = aweme.get("author", {})
                    stats = aweme.get("statistics", {})

                    results.append({
                        "aweme_id": str(aweme["aweme_id"]),
                        "title": aweme.get("desc", "") or aweme.get("preview_title", ""),
                        "author": author.get("nickname", ""),
                        "page_url": f"https://www.douyin.com/video/{aweme['aweme_id']}",
                        "video_url": video_urls[-1] if video_urls else "",
                        "cover_url": aweme.get("video", {}).get("cover", {}).get("url_list", [""])[0],
                        "likes": stats.get("digg_count", 0),
                        "duration": aweme.get("duration", 0),
                        "platform": "douyin",
                    })

                print(f"  [抖音] 第{page+1}页 获取{len(items)}条 (累计{len(results)}条)")
                if len(results) >= count:
                    break
                await asyncio.sleep(1.5)

            except Exception as e:
                msg = f"搜索异常: {e}"
                if logs is not None:
                    logs.append(msg)
                print(f"  [抖音] {msg}")
                break

    return results[:count]


async def get_videos_by_creator(creator_url: str, count: int = 20, session: dict | None = None) -> list[dict]:
    """根据创作者主页URL获取视频列表"""
    if session is None:
        session = await login()
    cookies = session["cookies"]
    ms_token = session.get("ms_token", "")

    sec_match = re.search(r"/user/([A-Za-z0-9_]+)", creator_url)
    if not sec_match:
        print("  [抖音] 无法从URL解析创作者ID")
        return []
    sec_user_id = sec_match.group(1)

    results = []
    cursor = 0
    api_url = "https://www.douyin.com/aweme/v1/web/aweme/post/"

    async with httpx.AsyncClient(timeout=30) as client:
        while len(results) < count:
            params = {
                "sec_user_id": sec_user_id,
                "count": min(18, count - len(results)),
                "max_cursor": cursor,
                "aid": "6383",
                "cookie_enabled": "true",
                "screen_width": "1920",
                "screen_height": "1080",
                "browser_language": "zh-CN",
                "browser_platform": "Win32",
                "browser_name": "Chrome",
                "browser_version": "130.0.0.0",
                "engine_name": "Blink",
                "engine_version": "130.0.0.0",
                "os_name": "Windows",
                "os_version": "10",
                "cpu_core_num": "8",
                "device_memory": "8",
                "platform": "PC",
                "downlink": "10",
                "effective_type": "4g",
                "round_trip_time": "50",
                "webid": _random_webid(),
            }
            a_bogus = get_a_bogus(urlencode(params), USER_AGENT)
            params["a_bogus"] = a_bogus

            try:
                resp = await client.get(
                    api_url,
                    params=params,
                    headers=_build_headers(cookies),
                )
                data = resp.json()
                aweme_list = data.get("aweme_list", [])
                if not aweme_list:
                    break

                for aweme in aweme_list:
                    video_urls = []
                    video_info = aweme.get("video", {})
                    for key in ["play_addr_h264", "play_addr", "play_addr_256"]:
                        addr = video_info.get(key, {})
                        urls = addr.get("url_list", [])
                        if urls:
                            video_urls = urls
                            break

                    results.append({
                        "aweme_id": str(aweme["aweme_id"]),
                        "title": aweme.get("desc", ""),
                        "author": aweme.get("author", {}).get("nickname", ""),
                        "page_url": f"https://www.douyin.com/video/{aweme['aweme_id']}",
                        "video_url": video_urls[-1] if video_urls else "",
                        "cover_url": aweme.get("video", {}).get("cover", {}).get("url_list", [""])[0],
                        "likes": aweme.get("statistics", {}).get("digg_count", 0),
                        "duration": aweme.get("duration", 0),
                        "platform": "douyin",
                    })

                cursor = data.get("max_cursor", 0)
                if cursor == 0:
                    break
                print(f"  [抖音] 获取{len(aweme_list)}条 (累计{len(results)}条)")
                await asyncio.sleep(1.2)

            except Exception as e:
                print(f"  [抖音] 创作者抓取错误: {e}")
                break

    return results[:count]
