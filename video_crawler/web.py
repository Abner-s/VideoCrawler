"""VideoCrawler Web 界面"""
import asyncio
import json
import sys
import threading
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from .downloader import download_videos
from .platforms import douyin, xhs, kuaishou, bilibili

app = FastAPI(title="VideoCrawler")

DATA_ROOT = Path(__file__).parent.parent / "data"
DOWNLOAD_ROOT = Path(__file__).parent.parent / "downloads"

PLATFORM_MAP = {
    "douyin": "抖音",
    "xhs": "小红书",
    "kuaishou": "快手",
    "bilibili": "B站",
}

# 全局状态
_crawler_status = {"running": False, "progress": "", "results": [], "download_results": []}

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>VideoCrawler - 视频搜索下载</title>
<style>
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, sans-serif; background: #0f0f0f; color: #e0e0e0; min-height: 100vh; }
.container { max-width: 900px; margin: 0 auto; padding: 24px; }
h1 { font-size: 22px; color: #00d4aa; margin-bottom: 20px; text-align: center; }
.card { background: #1a1a2e; border: 1px solid #2a2a4a; border-radius: 12px; padding: 20px; margin-bottom: 16px; }
.card h2 { font-size: 14px; color: #888; margin-bottom: 12px; text-transform: uppercase; letter-spacing: 1px; }
.row { display: flex; gap: 12px; flex-wrap: wrap; }
.col { flex: 1; min-width: 150px; }
label { display: block; font-size: 12px; color: #aaa; margin-bottom: 4px; }
input, select { width: 100%; padding: 10px 12px; background: #0f0f1a; border: 1px solid #333; border-radius: 8px; color: #fff; font-size: 14px; outline: none; }
input:focus, select:focus { border-color: #00d4aa; }
.btn { padding: 10px 24px; border: none; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer; transition: .2s; }
.btn-go { background: #00d4aa; color: #000; width: 100%; padding: 14px; font-size: 16px; }
.btn-go:hover { background: #00ffcc; }
.btn-go:disabled { background: #333; color: #666; cursor: not-allowed; }
.btn-sm { padding: 5px 12px; font-size: 12px; background: #333; color: #fff; }
.btn-sm:hover { background: #555; }
.progress { background: #2a2a4a; border-radius: 8px; height: 6px; margin: 12px 0; overflow: hidden; }
.progress-bar { height: 100%; background: #00d4aa; border-radius: 8px; transition: width .3s; width: 0; }
#log { background: #0a0a14; border-radius: 8px; padding: 12px; max-height: 300px; overflow-y: auto; font-size: 12px; font-family: 'Consolas', monospace; line-height: 1.8; }
#log .info { color: #aaa; }
#log .success { color: #00d4aa; }
#log .error { color: #ff5555; }
.result-item { display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; background: #0f0f1a; border-radius: 8px; margin-top: 6px; }
.result-item .title { flex: 1; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.result-item .author { font-size: 11px; color: #888; margin: 0 12px; }
.badge { font-size: 11px; padding: 2px 8px; border-radius: 10px; }
.badge-ok { background: #00d4aa22; color: #00d4aa; }
.badge-fail { background: #ff555522; color: #ff5555; }
</style>
</head>
<body>
<div class="container">
  <h1>VideoCrawler - 多平台视频搜索下载</h1>

  <div class="card">
    <h2>搜索设置</h2>
    <div class="row">
      <div class="col">
        <label>平台</label>
        <select id="platform">
          <option value="douyin">抖音</option>
          <option value="xhs">小红书</option>
          <option value="kuaishou">快手</option>
          <option value="bilibili">B站</option>
        </select>
      </div>
      <div class="col" style="flex:2">
        <label>关键词（多个用逗号分隔）</label>
        <input id="keywords" placeholder="例如：美食教程,搞笑视频">
      </div>
      <div class="col" style="max-width:100px">
        <label>数量</label>
        <input id="count" type="number" value="20" min="1" max="100">
      </div>
    </div>
    <button class="btn btn-go" id="btnStart" onclick="startCrawl()">开始搜索并下载</button>
    <div class="progress"><div class="progress-bar" id="progressBar"></div></div>
    <div id="log"></div>
  </div>

  <div class="card">
    <h2>搜索结果 <span id="resultCount" style="color:#888"></span></h2>
    <div id="results"></div>
  </div>
</div>

<script>
let polling = null;

function log(msg, cls = 'info') {
  const el = document.getElementById('log');
  el.innerHTML += `<div class="${cls}">[${new Date().toLocaleTimeString()}] ${msg}</div>`;
  el.scrollTop = el.scrollHeight;
}

async function startCrawl() {
  const platform = document.getElementById('platform').value;
  const keywords = document.getElementById('keywords').value.trim();
  const count = parseInt(document.getElementById('count').value) || 20;

  if (!keywords) { alert('请输入关键词'); return; }

  document.getElementById('btnStart').disabled = true;
  document.getElementById('results').innerHTML = '';
  document.getElementById('log').innerHTML = '';
  log('开始搜索: ' + keywords + ' 平台: ' + platform, 'info');

  try {
    const resp = await fetch('/api/crawl', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({platform, keywords, count})
    });
    const data = await resp.json();

    // Show all debug logs from backend
    if (data.logs) {
      for (const l of data.logs) {
        log(l, l.includes('异常') || l.includes('失败') || l.includes('Error') ? 'error' : 'info');
      }
    }

    if (data.error) {
      log('错误: ' + data.error, 'error');
      document.getElementById('btnStart').disabled = false;
      return;
    }

    log('搜索完成: 找到 ' + data.results.length + ' 个视频', 'success');
    document.getElementById('resultCount').textContent = `(${data.results.length} 个)`;

    // Show results
    const resultsDiv = document.getElementById('results');
    for (const v of data.results) {
      resultsDiv.innerHTML += `
        <div class="result-item">
          <span class="title">${escapeHtml(v.title || '(无标题)')}</span>
          <span class="author">${escapeHtml(v.author || '')}</span>
          <span class="badge badge-ok">${v.platform}</span>
        </div>`;
    }

    if (data.results.length > 0) {
      // Start download
      log('开始批量下载...', 'info');
      const dlResp = await fetch('/api/download', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({videos: data.results})
      });

      const dlData = await dlResp.json();
      const ok = dlData.filter(r => r.ok).length;
      const fail = dlData.length - ok;
      log(`下载完成: 成功 ${ok}, 失败 ${fail}`, ok > 0 ? 'success' : 'error');
    }

  } catch (e) {
    log('请求失败: ' + e.message, 'error');
  }
  document.getElementById('btnStart').disabled = false;
}

function escapeHtml(s) {
  const div = document.createElement('div');
  div.textContent = s;
  return div.innerHTML;
}
</script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTML


@app.post("/api/crawl")
async def api_crawl(request: Request):
    body = await request.json()
    platform = body.get("platform", "douyin")
    keywords = body.get("keywords", "")
    count = min(int(body.get("count", 20)), 100)

    if platform == "douyin" or platform == "dy":
        mod = douyin
    elif platform == "xhs":
        mod = xhs
    elif platform == "kuaishou" or platform == "ks":
        mod = kuaishou
    elif platform == "bilibili" or platform == "bili":
        mod = bilibili
    else:
        return JSONResponse({"error": f"不支持的平台: {platform}"})

    logs = []

    try:
        logs.append(f"正在登录 {platform}...")
        session = await mod.login()
        logs.append("登录完成，开始搜索...")

        results = await mod.search(keywords, count=count, session=session, logs=logs)

        logs.append(f"搜索完成: 共 {len(results)} 条结果")

        # Save metadata
        meta_dir = DATA_ROOT / "results"
        meta_dir.mkdir(parents=True, exist_ok=True)
        meta_file = meta_dir / f"{platform}_{keywords[:20]}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        meta_file.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

        return {"results": results, "logs": logs, "meta_file": str(meta_file)}
    except Exception as e:
        import traceback
        logs.append(f"异常: {e}")
        logs.append(traceback.format_exc())
        return JSONResponse({"error": str(e), "logs": logs}, status_code=500)


@app.post("/api/download")
async def api_download(request: Request):
    body = await request.json()
    videos = body.get("videos", [])
    output = body.get("output", str(DOWNLOAD_ROOT))

    results = await download_videos(videos, output_dir=output)
    return [{"ok": r.get("ok"), "title": r.get("title", ""), "error": r.get("error", ""), "output_dir": r.get("output_dir", "")} for r in results]


def main():
    uvicorn.run(app, host="0.0.0.0", port=8090)
