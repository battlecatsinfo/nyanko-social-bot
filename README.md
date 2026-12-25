# nyanko-social-bot

[![CI](https://github.com/battlecatsinfo/nyanko-social-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/battlecatsinfo/nyanko-social-bot/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Discord](https://img.shields.io/badge/Discord-%E5%8A%A0%E5%85%A5%E4%BC%BA%E6%9C%8D%E5%99%A8-5865F2?logo=discord&logoColor=white)](https://discord.gg/A9gZeDu2mv)

追蹤《貓咪大戰爭》官方社群帳號的新貼文，並以 Discord Embed 推播到指定頻道。

### 預設追蹤帳號

- **X (Twitter)**（日文版）：[@PONOS_GAME](https://x.com/PONOS_GAME)
- **Instagram**（繁體中文版）：[@insta_nyanko_zh](https://www.instagram.com/insta_nyanko_zh/)
- **Facebook**（繁體中文版）：[@NyankoTW](https://www.facebook.com/NyankoTW)

## 快速開始

需要 [uv](https://docs.astral.sh/uv/) 與 Node.js。

### 1. 下載與安裝

```bash
git clone https://github.com/battlecatsinfo/nyanko-social-bot.git
cd nyanko-social-bot
uv sync
```

### 2. 安裝本機 RSSHub

安裝方式可參考 [RSSHub 官方文件](https://docs.rsshub.app/joinus/new-rss/before-start)，需要 Node.js 與 `pnpm`：

```bash
git clone --depth 1 https://github.com/DIYgod/RSSHub.git rsshub
cd rsshub
pnpm install
cd ..
```

- `rsshub/` 已加入 `.gitignore`，不會被提交到版本庫。
- 若將 RSSHub 放在其他位置，執行時可透過 `RSSHUB_DIR=/path/to/rsshub` 指定路徑。
- 如需設定 Twitter/Instagram/Facebook 等平台的 Cookie 或帳號憑證，請依 [RSSHub 文件](https://docs.rsshub.app/) 在 `rsshub/.env` 中設定。
  - **Instagram**：建議另行建立一個 **Instagram 小號（備用帳號）** 登入取得 Cookie，並於 `rsshub/.env` 設定 `INSTAGRAM_COOKIE`（僅需 `sessionid` 與 `ds_user_id`），避免使用主帳號觸發風控或遭到限制。
  - **Facebook**：公開粉專通常免登入即可抓取；若遇到限流或登入牆，可於 `rsshub/.env` 設定 `FACEBOOK_COOKIE`（僅需 `c_user` 與 `xs`）。

### 3. 設定 `.env`

```bash
cp .env.example .env
```

編輯 `.env`，填入 Discord 憑證（二選一）：

- **Webhook**（最簡單）：填入 `DISCORD_WEBHOOK_URL`（或個別填入 `DISCORD_WEBHOOK_URL_X`、`DISCORD_WEBHOOK_URL_IG`、`DISCORD_WEBHOOK_URL_FB`）
- **Bot**：填入 `DISCORD_BOT_TOKEN` 與頻道 ID（Bot 需具備目標頻道的 `Send Messages` 與 `Embed Links` 權限）
  - 全部推播到同一頻道：填入 `DISCORD_CHANNEL_ID`
  - 三個平台分別推播到不同頻道：填入 `DISCORD_CHANNEL_ID_X`、`DISCORD_CHANNEL_ID_IG`、`DISCORD_CHANNEL_ID_FB`（此時 `DISCORD_CHANNEL_ID` 可留空）：

```env
DISCORD_BOT_TOKEN=your-bot-token
DISCORD_CHANNEL_ID_X=111111111111111111
DISCORD_CHANNEL_ID_IG=222222222222222222
DISCORD_CHANNEL_ID_FB=333333333333333333
```

> 目標選擇優先順序為：平台專屬 Webhook → 平台專屬 Channel ID → 預設 Webhook → 預設 Channel ID。執行 `--test-discord` 會自動針對所有已設定的不重複頻道各發送一則測試訊息。

並設定各平台的 RSS 來源（支援逗號分隔多個備援網址）。搭配本機 RSSHub 時，預設端點為 `http://127.0.0.1:1200`，例如：

```env
X_RSS_URL=http://127.0.0.1:1200/twitter/user/PONOS_GAME
IG_RSS_URL=http://127.0.0.1:1200/instagram/user/insta_nyanko_zh
FB_RSS_URL=http://127.0.0.1:1200/facebook/page/NyankoTW
```

> 使用 RSSHub 抓取 Instagram 時，建議另開一個 **Instagram 小號** 來取得 `INSTAGRAM_COOKIE`（填入 `rsshub/.env`），避免主帳號因頻繁自動請求而被登出、要求驗證或遭到停權。

### 4. 執行

```bash
# 啟動本機 RSSHub、執行單次抓取並推播、結束後自動關閉 RSSHub
./scripts/run-once-with-rsshub.sh
```

傳入參數會直接轉交給 `python -m nyanko_bot`：

```bash
./scripts/run-once-with-rsshub.sh --check          # 測試各帳號是否能正常抓取（不發送 Discord）
./scripts/run-once-with-rsshub.sh --dry-run        # 試跑一次，查看會記錄或推播幾篇貼文
./scripts/run-once-with-rsshub.sh --test-discord   # 發送測試訊息確認 Discord 連線
```

> 首次執行預設只會記錄現有貼文（`SEED_ON_FIRST_RUN=true`）避免洗版，之後有新貼文才會依舊到新推播。

## 設定說明

### 常用環境變數（`.env`）

| 變數 | 說明 |
| --- | --- |
| `DISCORD_WEBHOOK_URL` | 預設 Discord Webhook URL |
| `DISCORD_BOT_TOKEN` / `DISCORD_CHANNEL_ID` | Bot 模式用的 Token 與預設頻道 ID |
| `DISCORD_WEBHOOK_URL_{X,IG,FB}` / `DISCORD_CHANNEL_ID_{X,IG,FB}` | （選填）各平台各自推播到不同頻道 |
| `X_RSS_URL` / `IG_RSS_URL` / `FB_RSS_URL` | 各平台 RSS/Atom 來源網址 |
| `X_BEARER_TOKEN` / `IG_SESSION_ID` / `FB_ACCESS_TOKEN` | （選填）官方 API 或登入憑證 |
| `SEED_ON_FIRST_RUN` | 首次執行是否僅記錄不推播（預設 `true`） |
| `MAX_POSTS_PER_CYCLE` | 單次輪詢每個帳號最多推播數（預設 `5`） |
| `STATE_DB_PATH` | SQLite 去重資料庫路徑（預設 `data/state.db`） |

本機 RSSHub 腳本另有 `RSSHUB_DIR`、`RSSHUB_HOST`（預設 `127.0.0.1`）、`RSSHUB_PORT`（預設 `1200`）與 `RSSHUB_NODE_VERSION` 可依環境調整。

> 請勿將 `.env` 或 `data/state.db` 提交到版本庫（已在 `.gitignore` 排除）。

## 部署

### 使用 `cron` 定時執行（推薦）

例如每 2 小時抓取一次：

```cron
0 */2 * * * cd /path/to/nyanko-social-bot && ./scripts/run-once-with-rsshub.sh >> /var/log/nyanko-bot.log 2>&1
```

如果已經有獨立運行的外部 RSS 服務（不需要腳本幫忙開關本機 RSSHub），也可以直接常駐執行：

```bash
uv run python -m nyanko_bot
```

### iOS App Store 版本更新通知（TW / JP / EN / KR）

透過官方免金鑰的 iTunes Lookup API 偵測《貓咪大戰爭》四個語言版本（不需啟動 RSSHub）：

```bash
uv run python -m nyanko_bot --check-updates      # 查看目前四個版本與更新預覽（不寫入 DB、不發送 Discord）
uv run python -m nyanko_bot --updates-dry-run    # 乾跑檢查（對照 state.db）
uv run python -m nyanko_bot --updates-once       # 檢查並推播新版本至 Discord
```

建議於 `.env` 設定 `DISCORD_CHANNEL_ID_UPDATE`（或 `DISCORD_WEBHOOK_URL_UPDATE`）以及各區身分組 ID（`DISCORD_ROLE_ID_UPDATE_TW` / `JP` / `EN` / `KR`）。

通知範例：

```text
<@&ROLE_ID> 《貓咪大戰爭》繁體中文版更新啦！（`16.0.1`）
更新內容預覽：[16.0.1] ■修正部分程式錯誤
```

若要配合週一至週五 **UTC+8 09:58–10:10** 每 2 分鐘檢查一次（以主機時區 UTC 為例：`01:58`、`02:00–02:10`），可加入 `cron`：

```cron
# 週一至週五 09:58–10:10 (UTC+8) 每 2 分鐘檢查一次（UTC: 01:58, 02:00, 02:02, 02:04, 02:06, 02:08, 02:10）
58 1 * * 1-5 cd /path/to/nyanko-social-bot && uv run python -m nyanko_bot --updates-once >> /var/log/nyanko-updates.log 2>&1
0,2,4,6,8,10 2 * * 1-5 cd /path/to/nyanko-social-bot && uv run python -m nyanko_bot --updates-once >> /var/log/nyanko-updates.log 2>&1
```

## 開發與測試

專案核心只使用 Python 標準函式庫，並內建本機 Mock Server，無需連網即可執行完整測試：

```bash
uv run python -m unittest discover -s tests -v
```

### 目錄結構

```text
nyanko_bot/   # 主程式（CLI、設定、Discord 發布器、各平台 fetcher、SQLite 儲存）
scripts/      # 搭配本機 RSSHub 的執行腳本
tests/        # 單元測試與本機 Mock 端對端測試
assets/       # Bot 圖示素材
```

## Discord Server

[![](https://dcbadge.limes.pink/api/server/https://discord.gg/A9gZeDu2mv)](https://discord.gg/A9gZeDu2mv)

## 授權

[MIT License](LICENSE)
