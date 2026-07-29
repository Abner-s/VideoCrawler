"""B站爬虫 - 关键词搜索 + 提取视频链接"""
import asyncio
import hashlib
import json
import re
import time as time_mod
from pathlib import Path
from urllib.parse import urlencode

import httpx
from playwright.async_api import async_playwright

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

SEARCH_API = "https://api.bilibili.com/x/web-interface/wbi/search/type"

PROFILE_DIR = Path(__file__).parent.parent.parent / "data" / "profiles" / "bilibili"
COOKIE_FILE = PROFILE_DIR / "cookies.json"
WBI_FILE = PROFILE_DIR / "wbi_keys.json"

# WBI 签名用的混合表
_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]


def _wbi_sign(params: dict, img_key: str, sub_key: str) -> dict:
    """WBI 签名"""
    mixin = img_key + sub_key
    salt = "".join(mixin[i] for i in _MIXIN_KEY_ENC_TAB if i < len(mixin))[:32]
    params["wts"] = int(time_mod.time())
    sorted_params = sorted(params.items(), key=lambda x: x[0])
    query = urlencode(sorted_params)
    params["w_rid"] = hashlib.md5((query + salt).encode()).hexdigest()
    return params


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
    """扫码登录B站，同时获取 WBI 签名密钥"""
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
        await page.goto("https://www.bilibili.com", wait_until="domcontentloaded")

        if has_cookies:
            await page.reload()
            await asyncio.sleep(3)
            if "login" not in page.url.lower():
                print("  [B站] 已登录（cookie 有效）")
                cookies = await context.cookies()
                await browser.close()
                return {c["name"]: c["value"] for c in cookies}

        print("  [B站] 请在弹出的浏览器中扫码登录...")
        for _ in range(120):
            await asyncio.sleep(1)
            if "login" not in page.url.lower():
                print("  [B站] 登录成功")
                break

        await _save_cookies(context)

        # Get WBI keys from localStorage
        wbi_data = await page.evaluate("() => localStorage.getItem('wbi_img_urls')")
        if wbi_data:
            parts = wbi_data.split("-")
            if len(parts) == 2:
                keys = {
                    "img_key": parts[0].split("/")[-1].split(".")[0],
                    "sub_key": parts[1].split("/")[-1].split(".")[0],
                }
                WBI_FILE.write_text(json.dumps(keys))

        cookies = await context.cookies()
        await browser.close()
        return {c["name"]: c["value"] for c in cookies}


def _get_wbi_keys() -> tuple[str, str]:
    if WBI_FILE.exists():
        data = json.loads(WBI_FILE.read_text())
        return data.get("img_key", ""), data.get("sub_key", "")
    return "", ""


async def search(keywords: str, count: int = 20, session: dict | None = None, logs: list | None = None) -> list[dict]:
    """搜索B站视频，session 为 login() 返回的 cookies dict"""
    cookies = session or await login()

    img_key, sub_key = _get_wbi_keys()
    results = []

    async with httpx.AsyncClient(timeout=30) as client:
        for page in range(1, max(2, count // 20 + 2)):
            params = {
                "search_type": "video",
                "keyword": keywords,
                "page": page,
                "page_size": min(20, count - len(results)),
            }
            if img_key and sub_key:
                params = _wbi_sign(params, img_key, sub_key)

            try:
                resp = await client.get(
                    SEARCH_API,
                    params=params,
                    headers={
                        "User-Agent": USER_AGENT,
                        "Cookie": "; ".join(f"{k}={v}" for k, v in cookies.items()),
                        "Referer": "https://www.bilibili.com/",
                    },
                )
                data = resp.json()
                if logs is not None:
                    code = data.get("code") if isinstance(data, dict) else None
                    msg = data.get("message", "")
                    logs.append(f"第{page}页 B站 API: HTTP {resp.status_code}, code={code}, msg={msg}")
                items = data.get("data", {}).get("result", []) if data.get("data") else []

                for item in items:
                    aid = item.get("aid", 0)
                    bvid = item.get("bvid", "")
                    results.append({
                        "aid": str(aid),
                        "bvid": bvid,
                        "title": re.sub(r'<[^>]+>', '', item.get("title", "")),
                        "author": item.get("author", ""),
                        "page_url": f"https://www.bilibili.com/video/{bvid}",
                        "video_url": f"https://www.bilibili.com/video/{bvid}",
                        "cover_url": item.get("pic", ""),
                        "views": item.get("play", 0),
                        "duration": item.get("duration", ""),
                        "platform": "bilibili",
                    })

                print(f"  [B站] 第{page}页 获取{len(items)}条 (累计{len(results)}条)")
                if len(items) < 20 or len(results) >= count:
                    break
                await asyncio.sleep(1.2)

            except Exception as e:
                print(f"  [B站] 搜索错误: {e}")
                break

    return results[:count]
