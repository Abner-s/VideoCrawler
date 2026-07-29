"""视频下载模块 - 基于 yt-dlp"""
import asyncio
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

import yt_dlp


def clean_filename(name: str) -> str:
    """清理文件名中的非法字符"""
    return re.sub(r'[\\/:*?"<>|]', '_', name)[:100]


class VideoDownloader:
    def __init__(self, output_dir: str = "./downloads", max_concurrent: int = 3):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.semaphore = asyncio.Semaphore(max_concurrent)
        self._progress_callback = None

    def on_progress(self, callback):
        self._progress_callback = callback
        return self

    def _progress_hook(self, d: dict):
        if self._progress_callback:
            status = d.get("status", "")
            if status == "downloading":
                pct_str = d.get("_percent_str", "0%").strip("%").strip()
                try:
                    pct = float(pct_str)
                except ValueError:
                    pct = 0
                self._progress_callback({
                    "filename": d.get("filename", ""),
                    "percent": pct,
                    "speed": d.get("_speed_str", ""),
                    "eta": d.get("_eta_str", ""),
                    "status": "downloading",
                })
            elif status == "finished":
                self._progress_callback({
                    "filename": d.get("filename", ""),
                    "percent": 100,
                    "status": "finished",
                })

    async def download(self, url: str, title: str = "", platform: str = "") -> dict:
        """下载单个视频"""
        async with self.semaphore:
            return await asyncio.to_thread(self._download_sync, url, title, platform)

    def _download_sync(self, url: str, title: str = "", platform: str = "") -> dict:
        safe_title = clean_filename(title) if title else "video"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        outtmpl = str(self.output_dir / f"{safe_title}_{timestamp}" / "%(title).100s.%(ext)s")

        options = {
            "outtmpl": outtmpl,
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [self._progress_hook],
            "socket_timeout": 60,
            "retries": 3,
            "fragment_retries": 3,
            "concurrent_fragment_downloads": 4,
            "merge_output_format": "mp4",
            "windowsfilenames": True,
            "http_headers": {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "zh-CN,zh;q=0.9",
            },
        }

        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
                final_path = ydl.prepare_filename(info)

                # Find the actual output files
                job_dir = Path(final_path).parent
                files = []
                if job_dir.exists():
                    files = [
                        {"name": f.name, "size": f.stat().st_size}
                        for f in job_dir.iterdir() if f.is_file()
                    ]

                return {
                    "ok": True,
                    "url": url,
                    "title": info.get("title", title),
                    "duration": info.get("duration", 0),
                    "platform": platform,
                    "files": files,
                    "output_dir": str(job_dir),
                }
        except Exception as e:
            msg = str(e).replace("\n", " ")[:200]
            return {"ok": False, "url": url, "error": msg, "platform": platform}

    async def download_batch(self, videos: list[dict]) -> list[dict]:
        """批量下载视频"""
        tasks = [
            self.download(
                url=v.get("video_url") or v.get("page_url", ""),
                title=v.get("title", ""),
                platform=v.get("platform", ""),
            )
            for v in videos
        ]
        return await asyncio.gather(*tasks)


async def download_videos(videos: list[dict], output_dir: str = "./downloads", on_progress=None) -> list[dict]:
    """便捷函数：批量下载视频列表"""
    downloader = VideoDownloader(output_dir=output_dir)
    if on_progress:
        downloader.on_progress(on_progress)

    # Filter for videos that have actual URLs
    valid = []
    skipped = []
    for v in videos:
        url = v.get("video_url") or v.get("page_url")
        if url:
            valid.append(v)
        else:
            skipped.append({**v, "error": "no video URL", "ok": False})

    results = []
    for i, v in enumerate(valid):
        print(f"  [{i+1}/{len(valid)}] 下载: {v.get('title', v.get('page_url', ''))[:50]}...")
        r = await downloader.download(
            url=v.get("video_url") or v.get("page_url", ""),
            title=v.get("title", ""),
            platform=v.get("platform", ""),
        )
        if r["ok"]:
            print(f"        完成 -> {r.get('output_dir', '')}")
        else:
            print(f"        失败: {r.get('error', 'unknown')}")
        results.append(r)

    return results + skipped
