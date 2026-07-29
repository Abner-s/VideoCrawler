"""VideoCrawler - 多平台视频搜索 + 批量下载"""
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer

from .downloader import download_videos
from .platforms import douyin, xhs, kuaishou, bilibili

app = typer.Typer(help="多平台视频搜索 + 批量下载工具")

PLATFORMS = {
    "douyin": ("抖音", douyin),
    "dy": ("抖音", douyin),
    "xhs": ("小红书", xhs),
    "kuaishou": ("快手", kuaishou),
    "ks": ("快手", kuaishou),
    "bilibili": ("B站", bilibili),
    "bili": ("B站", bilibili),
}

OUTPUT_ROOT = Path(__file__).parent.parent / "downloads"
DATA_ROOT = Path(__file__).parent.parent / "data"


@app.command()
def login(
    platform: str = typer.Option("douyin", "--platform", "-p", help="平台: douyin/dy, xhs, kuaishou/ks, bilibili/bili"),
):
    """登录指定平台，保存 cookie 供后续使用"""
    if platform not in PLATFORMS:
        typer.echo(f"不支持的平台: {platform}，可选: {', '.join(PLATFORMS.keys())}")
        raise typer.Exit(1)

    name, mod = PLATFORMS[platform]
    typer.echo(f"正在登录 {name}...")
    asyncio.run(mod.login())
    typer.echo(f"{name} 登录完成，cookie 已保存")


@app.command()
def search(
    keywords: str = typer.Option(..., "--keywords", "-k", help="搜索关键词，多个用逗号分隔"),
    platform: str = typer.Option("douyin", "--platform", "-p", help="平台: douyin/dy, xhs, kuaishou/ks, bilibili/bili"),
    count: int = typer.Option(20, "--count", "-c", help="要爬取的视频数量"),
    download: bool = typer.Option(False, "--download", "-d", help="爬取后自动下载"),
    output: str = typer.Option("./downloads", "--output", "-o", help="下载目录"),
):
    """关键词搜索视频，可选择自动下载"""
    if platform not in PLATFORMS:
        typer.echo(f"不支持的平台: {platform}，可选: {', '.join(PLATFORMS.keys())}")
        raise typer.Exit(1)

    name, mod = PLATFORMS[platform]
    typer.echo(f"=" * 50)
    typer.echo(f"  {name} 关键词搜索: {keywords}")
    typer.echo(f"  目标数量: {count}")
    typer.echo(f"=" * 50)

    async def _run():
        results = await mod.search(keywords, count=count)
        typer.echo(f"\n--- 共获取 {len(results)} 条 ---")

        # Save metadata
        meta_dir = DATA_ROOT / "results"
        meta_dir.mkdir(parents=True, exist_ok=True)
        meta_file = meta_dir / f"{platform}_search_{keywords}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        meta_file.write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        typer.echo(f"元数据已保存: {meta_file}")

        for i, v in enumerate(results):
            typer.echo(f"  [{i+1}] {v.get('title', '')[:60]}")

        if download and results:
            typer.echo(f"\n开始批量下载...")
            await download_videos(results, output_dir=output)
            typer.echo("下载完成")
        elif download:
            typer.echo("没有可下载的内容")

    asyncio.run(_run())


@app.command()
def crawl(
    platform: str = typer.Option(..., "--platform", "-p", help="平台: douyin/dy, xhs, kuaishou/ks, bilibili/bili"),
    keywords: Optional[str] = typer.Option(None, "--keywords", "-k", help="搜索关键词"),
    creator: Optional[str] = typer.Option(None, "--creator", "-u", help="创作者主页URL"),
    count: int = typer.Option(20, "--count", "-c", help="要爬取的视频数量"),
    output: str = typer.Option("./downloads", "--output", "-o", help="下载目录"),
    no_download: bool = typer.Option(False, "--no-download", help="只爬取，不下载"),
):
    """爬取视频链接并批量下载（一步到位）"""
    if platform not in PLATFORMS:
        typer.echo(f"不支持的平台: {platform}，可选: {', '.join(PLATFORMS.keys())}")
        raise typer.Exit(1)

    if not keywords and not creator:
        typer.echo("请指定 --keywords 或 --creator")
        raise typer.Exit(1)

    name, mod = PLATFORMS[platform]

    async def _run():
        typer.echo(f"=" * 50)
        typer.echo(f"  平台: {name}")
        if keywords:
            typer.echo(f"  关键词: {keywords}")
        if creator:
            typer.echo(f"  创作者: {creator}")
        typer.echo(f"  目标数量: {count}")
        typer.echo(f"=" * 50)

        # Step 1: Login and crawl
        typer.echo("\n[1/2] 登录并爬取视频链接...")
        cookies = await mod.login()

        if keywords:
            results = await mod.search(keywords, count=count, cookies=cookies)
        else:
            # Creator mode
            if hasattr(mod, "get_videos_by_creator"):
                results = await mod.get_videos_by_creator(creator, count=count, cookies=cookies)
            else:
                typer.echo(f"{name} 暂不支持创作者模式，使用搜索代替")
                results = await mod.search(creator, count=count, cookies=cookies)

        typer.echo(f"\n  共获取 {len(results)} 个视频")

        if not results:
            typer.echo("没有找到视频")
            return

        # Print results
        for i, v in enumerate(results):
            title = v.get("title", "")[:50]
            author = v.get("author", "")
            typer.echo(f"  [{i+1}] {title} - {author}")

        # Save metadata
        meta_dir = DATA_ROOT / "results"
        meta_dir.mkdir(parents=True, exist_ok=True)
        tag = keywords or creator.replace("/", "_")[:30]
        meta_file = meta_dir / f"{platform}_{tag}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        meta_file.write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        typer.echo(f"\n  元数据已保存: {meta_file}")

        if no_download:
            return

        # Step 2: Download
        typer.echo(f"\n[2/2] 开始批量下载...")
        dl_results = await download_videos(results, output_dir=output)

        ok_count = sum(1 for r in dl_results if r.get("ok"))
        fail_count = len(dl_results) - ok_count
        typer.echo(f"\n  下载完成: 成功 {ok_count}, 失败 {fail_count}")

    asyncio.run(_run())


@app.command()
def batch(
    platform: str = typer.Option(..., "--platform", "-p", help="平台: douyin/dy, xhs, kuaishou/ks, bilibili/bili"),
    keywords_file: str = typer.Option(..., "--file", "-f", help="关键词文件，每行一个关键词"),
    count_per_keyword: int = typer.Option(10, "--count", "-c", help="每个关键词爬取数量"),
    output: str = typer.Option("./downloads", "--output", "-o", help="下载目录"),
):
    """批量关键词爬取+下载"""
    kw_path = Path(keywords_file)
    if not kw_path.exists():
        typer.echo(f"文件不存在: {keywords_file}")
        raise typer.Exit(1)

    keywords_list = [
        line.strip()
        for line in kw_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    typer.echo(f"共 {len(keywords_list)} 个关键词")

    name, mod = PLATFORMS[platform]

    async def _run():
        cookies = await mod.login()
        all_results = []

        for kw in keywords_list:
            typer.echo(f"\n>>> 搜索: {kw}")
            results = await mod.search(kw, count=count_per_keyword, cookies=cookies)
            all_results.extend(results)
            await asyncio.sleep(2)

        typer.echo(f"\n总计获取 {len(all_results)} 个视频，开始下载...")
        await download_videos(all_results, output_dir=output)
        typer.echo("全部完成")

    asyncio.run(_run())


if __name__ == "__main__":
    app()
