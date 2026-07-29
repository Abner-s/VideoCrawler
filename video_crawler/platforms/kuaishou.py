"""快手爬虫 - 关键词搜索 + 提取视频链接"""
import asyncio
import json
import re
from pathlib import Path

import httpx
from playwright.async_api import async_playwright

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

GRAPHQL_API = "https://www.kuaishou.com/graphql"

PROFILE_DIR = Path(__file__).parent.parent.parent / "data" / "profiles" / "kuaishou"
COOKIE_FILE = PROFILE_DIR / "cookies.json"

_SEARCH_QUERY = """
query visionSearchPhoto($keyword: String, $pcursor: String, $searchSessionId: String) {
  visionSearchPhoto(keyword: $keyword, pcursor: $pcursor, searchSessionId: $searchSessionId) {
    result
    feeds {
      type
      photo {
        id
        caption
        photoUrl
        coverUrl
        timestamp
        viewCount
        realLikeCount
      }
      author {
        id
        name
      }
    }
    pcursor
    searchSessionId
  }
}
"""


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
    """扫码登录快手"""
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
        await page.goto("https://www.kuaishou.com", wait_until="domcontentloaded")

        if has_cookies:
            await page.reload()
            await asyncio.sleep(3)
            if "login" not in page.url.lower():
                print("  [快手] 已登录（cookie 有效）")
                cookies = await context.cookies()
                await browser.close()
                return {c["name"]: c["value"] for c in cookies}

        print("  [快手] 请在弹出的浏览器中扫码登录...")
        for _ in range(120):
            await asyncio.sleep(1)
            if "login" not in page.url.lower():
                print("  [快手] 登录成功")
                break

        await _save_cookies(context)
        cookies = await context.cookies()
        await browser.close()
        return {c["name"]: c["value"] for c in cookies}


async def search(keywords: str, count: int = 20, session: dict | None = None, logs: list | None = None) -> list[dict]:
    """搜索快手视频，session 为 login() 返回的 cookies dict"""
    cookies = session or await login()

    results = []
    pcursor = ""
    search_session_id = ""

    async with httpx.AsyncClient(timeout=30) as client:
        while len(results) < count:
            variables = {
                "keyword": keywords,
                "pcursor": pcursor,
                "searchSessionId": search_session_id,
            }

            try:
                resp = await client.post(
                    GRAPHQL_API,
                    json={
                        "operationName": "visionSearchPhoto",
                        "query": _SEARCH_QUERY,
                        "variables": variables,
                    },
                    headers={
                        "User-Agent": USER_AGENT,
                        "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
                        "Referer": "https://www.kuaishou.com/",
                        "Content-Type": "application/json",
                    },
                )
                body = resp.json()
                if logs is not None:
                    logs.append(f"第{len(results)//20+1}页 快手 API: HTTP {resp.status_code}")
                search_data = body.get("data", {}).get("visionSearchPhoto", {})
                feeds = search_data.get("feeds", [])

                for feed in feeds:
                    photo = feed.get("photo", {})
                    photo_id = photo.get("id", "")
                    if not photo_id:
                        continue

                    results.append({
                        "video_id": photo_id,
                        "title": photo.get("caption", ""),
                        "author": feed.get("author", {}).get("name", ""),
                        "page_url": f"https://www.kuaishou.com/short-video/{photo_id}",
                        "video_url": photo.get("photoUrl", ""),
                        "cover_url": photo.get("coverUrl", ""),
                        "likes": photo.get("realLikeCount", 0),
                        "views": photo.get("viewCount", 0),
                        "platform": "kuaishou",
                    })

                pcursor = search_data.get("pcursor", "")
                search_session_id = search_data.get("searchSessionId", "")
                print(f"  [快手] 获取{len(feeds)}条 (累计{len(results)}条)")

                if not pcursor or len(feeds) == 0:
                    break
                await asyncio.sleep(1.5)

            except Exception as e:
                print(f"  [快手] 搜索错误: {e}")
                break

    return results[:count]
