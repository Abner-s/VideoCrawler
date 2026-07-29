# VideoCrawler

短视频平台爬虫 · 批量无水印搜索下载

---

VideoCrawler 是一款短视频平台批量搜索下载工具，覆盖**抖音、小红书、快手、B站**四个主流平台。

核心能力：**输入关键词 → 自动搜索 → 批量无水印下载到本地**。

## 解决什么问题

做自媒体、视频搬运、素材收集的人经常遇到一个痛点：想下载视频，得复制链接 → 打开下载网站 → 粘贴 → 下载，一个个手动操作。如果 AI 想做视频二创、混剪，素材获取更是瓶颈。

VideoCrawler 把"发现视频"和"下载视频"两步合并：只告诉它搜什么，它自动在指定平台找出视频列表，批量下载。

## 和传统下载工具有什么区别

大多数下载工具是"单链接下载"——你得先有链接。VideoCrawler 多了一步搜索发现，你不需要提前知道有哪些视频，输入关键词，它自己去找。

## 功能

| 平台 | 关键词搜索 | 创作者主页 | 下载 |
|------|:---:|:---:|:---:|
| 抖音 | ✅ | ✅ | ✅ |
| 小红书 | ✅ | — | ✅ |
| 快手 | ✅ | — | ✅ |
| B站 | ✅ | — | ✅ |

## 快速开始

### 环境要求

- Python 3.11+
- Node.js 18+（仅抖音签名需要）
- Chromium（Playwright 自动下载）

### 安装

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

### Web 图形界面

```bash
python -m uvicorn video_crawler.web:app --port 8090
```

浏览器打开 **http://127.0.0.1:8090**，选平台、填关键词、点按钮即可。

首次使用会弹出浏览器扫码登录，登录态自动保存，之后不再需要重复扫码。

### 命令行

```bash
# 登录（首次使用，弹浏览器扫码）
python run.py login -p douyin

# 搜索 + 下载（一步到位）
python run.py crawl -p douyin -k "美食教程" -c 20

# 只要链接，不下载
python run.py crawl -p xhs -k "编程学习" --no-download

# 批量关键词（写个 txt 文件，一行一个关键词）
python run.py batch -p douyin -f keywords.txt -c 10
```

## 技术原理

- 通过 **Playwright** 模拟浏览器登录，保存 cookie 实现免登复用
- 拿到登录态后调用各平台内部 **API** 搜索视频列表
- 抖音：**Node.js** 运行 `a_bogus` 签名算法（JS 文件来自 MediaCrawler）
- 小红书：**xhshow** 库生成 X-S/X-T 签名头
- B站：**WBI 签名**（从浏览器 localStorage 提取密钥混入参数做 MD5）
- 快手：直接调用 **GraphQL** 无需额外签名
- 下载：**yt-dlp** 处理，自动选最高画质

VideoCrawler 从 [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler)（15000+ 行）和 CreatorHub（8000+ 行）两个开源项目中精简而来，裁掉数据库、评论爬取、词云、监控、发布、通知等所有非必要功能，只保留爬虫 + 下载这一条链路，最终 **1515 行代码**。

## 下载的在哪

下载的视频在项目目录下的 `downloads/` 文件夹，每次下载创建一个子文件夹（视频标题+时间戳）。搜索结果元数据保存在 `data/results/` 下，JSON 格式，包含标题、作者、点赞数等信息。

## 服务器部署

服务器没有图形界面无法弹窗扫码，需要先在本地登录一次，然后把 cookie 传上去：

1. 本地打开 Web 界面搜索一次，完成扫码登录
2. 打包 `data/profiles/` 目录上传到服务器
3. 各平台 cookie 一般 **7-30 天**过期，过期后需重新本地登录再上传

Linux 服务器额外安装系统依赖：

```bash
apt install libnss3 libnspr4 libatk-bridge2.0-0 libdrm2 libgbm1 libasound2 libxkbcommon0
```

## 目录结构

```
video_crawler/
  run.py                 # CLI 入口
  requirements.txt       # Python 依赖
  video_crawler/
    web.py               # FastAPI Web 界面 (端口 8090)
    main.py              # 命令行 CLI
    downloader.py        # yt-dlp 批量下载器
    platforms/
      douyin.py          # 抖音（搜索 + 创作者）
      xhs.py             # 小红书
      kuaishou.py        # 快手
      bilibili.py        # B站
      _signing.py        # a_bogus 签名调用
      douyin.js          # 签名 JS 算法
```

## 免责声明

本项目仅供个人学习爬虫技术使用，禁止商业用途。使用时请遵守各平台用户协议，合理控制请求频率，不要大规模爬取。因违规使用造成的任何后果由使用者自行承担。
