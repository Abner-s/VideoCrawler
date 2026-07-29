"""小红书爬虫 - 关键词搜索 + 提取视频链接"""
import asyncio
import json
import re
from pathlib import Path

import httpx
from playwright.async_api import async_playwright
from xhshow import Xhshow

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

SEARCH_API = "https://edith.xiaohongshu.com/api/sns/web/v1/search/notes"

PROFILE_DIR = Path(__file__).parent.parent.parent / "data" / "profiles" / "xhs"
COOKIE_FILE = PROFILE_DIR / "cookies.json"


async def _save_cookies(context) -> None:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    cookies = await context.cookies()
    COOKIE_FILE.write_text(json.dumps(cookies, ensure_ascii=False), encoding="utf-8")


async def _load_cookies(context) -> bool:
    if not COOKIE_FILE.exists():
        return False
    try:
        cookies = json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
        await context.add_cookies(cookies)
        return True
    except Exception:
        return False


async def login() -> dict:
    """扫码登录小红书"""
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = await browser.new_context(
            user_agent=USER_AGENT,
            viewport={"width": 1280, "height": 720},
        )

        has_cookies = await _load_cookies(context)
        page = await context.new_page()
        await page.goto("https://www.xiaohongshu.com/explore", wait_until="domcontentloaded")

        if has_cookies:
            await page.reload()
            await asyncio.sleep(3)
            if "login" not in page.url.lower():
                print("  [小红书] 已登录（cookie 有效）")
                cookies = await context.cookies()
                await browser.close()
                return {c["name"]: c["value"] for c in cookies}

        print("  [小红书] 请在弹出的浏览器中扫码登录...")
        for _ in range(120):
            await asyncio.sleep(1)
            if "login" not in page.url.lower():
                print("  [小红书] 登录成功")
                break

        await _save_cookies(context)
        cookies = await context.cookies()
        await browser.close()
        return {c["name"]: c["value"] for c in cookies}


_xhshow = Xhshow()

def _sign_headers(cookies: dict) -> dict:
    cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
    return _xhshow.sign_headers_post(
        uri="/api/sns/web/v1/search/notes",
        data={},
        cookie=cookie_str,
        user_agent=USER_AGENT,
    )


async def search(keywords: str, count: int = 20, session: dict | None = None, logs: list | None = None) -> list[dict]:
    """搜索小红书笔记，session 为 login() 返回的 cookies dict"""
    cookies = session or await login()

    results = []
    page_num = 1

    async with httpx.AsyncClient(timeout=30) as client:
        while len(results) < count:
            payload = {
                "keyword": keywords,
                "page": page_num,
                "page_size": min(20, count - len(results)),
                "search_id": "",
                "sort": "general",
                "note_type": 0,
                "ext_flags": [],
                "geo": {},
            }
            sign_headers = _sign_headers(cookies)
            headers = {
                "User-Agent": USER_AGENT,
                "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
                "Content-Type": "application/json;charset=UTF-8",
                "Referer": "https://www.xiaohongshu.com/",
                "Origin": "https://www.xiaohongshu.com",
                **sign_headers,
            }

            try:
                resp = await client.post(SEARCH_API, json=payload, headers=headers)
                data = resp.json()
                if logs is not None:
                    code = data.get("code") if isinstance(data, dict) else None
                    msg = data.get("msg", data.get("message", ""))
                    logs.append(f"第{page_num}页 API: HTTP {resp.status_code}, code={code}, msg={msg}")
                items = data.get("data", {}).get("items", []) if data.get("data") else []

                for item in items:
                    note = item.get("note_card") or item
                    note_id = note.get("note_id", "")

                    # Get video URL
                    video_url = ""
                    if note.get("type") == "video":
                        video_info = note.get("video", {})
                        consumer = video_info.get("consumer", {})
                        origin_key = consumer.get("origin_video_key") or consumer.get("originVideoKey", "")
                        if origin_key:
                            video_url = f"http://sns-video-bd.xhscdn.com/{origin_key}"
                        else:
                            media = video_info.get("media", {})
                            streams = media.get("stream", {}).get("h264", [])
                            if streams:
                                video_url = streams[0].get("master_url", "")

                    # Get image URLs
                    images = []
                    for img in note.get("image_list", []):
                        url = img.get("url_default", "") or img.get("url", "")
                        if url:
                            images.append(url)

                    interact = note.get("interact_info", {})
                    author = note.get("user", {})

                    results.append({
                        "note_id": note_id,
                        "title": note.get("title", "") or note.get("desc", ""),
                        "author": author.get("nickname", ""),
                        "page_url": f"https://www.xiaohongshu.com/explore/{note_id}",
                        "video_url": video_url,
                        "image_urls": images,
                        "cover_url": note.get("cover", {}).get("url_default", ""),
                        "likes": interact.get("liked_count", 0),
                        "platform": "xhs",
                        "type": note.get("type", "normal"),
                    })

                print(f"  [小红书] 第{page_num}页 获取{len(items)}条 (累计{len(results)}条)")
                if len(items) < 20:
                    break
                page_num += 1
                await asyncio.sleep(1.5)

            except Exception as e:
                print(f"  [小红书] 搜索错误: {e}")
                break

    return results[:count]
