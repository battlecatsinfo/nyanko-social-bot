# AGENTS.md

本文件提供 AI Coding Agent 與開發者在此專案（`nyanko-social-bot`）工作時所需架構資訊、指令與開發規範。

## 專案概要

`nyanko-social-bot` 是一個使用 Python 3.10+ 標準函式庫實作、透過 `uv` 管理的輕量級 Bot，用於定期追蹤《貓咪大戰爭》官方社群帳號的新貼文，並以 Discord Rich Embed 推播至指定頻道。

### 預設追蹤帳號

| 平台 | 語言／區域 | 帳號 | 連結 |
| --- | --- | --- | --- |
| **X (Twitter)** | 日文版 | `@PONOS_GAME` | https://x.com/PONOS_GAME |
| **Instagram** | 繁體中文版 | `@insta_nyanko_zh` | https://www.instagram.com/insta_nyanko_zh/ |
| **Facebook 粉專** | 繁體中文版 | `@NyankoTW` | https://www.facebook.com/NyankoTW |

> 預設帳號定義於 `nyanko_bot/config.py` 的 `default_accounts()`。

---

## 專案結構與模組職責

```text
nyanko_bot/
├── __main__.py           # CLI 進入點（python -m nyanko_bot）
├── config.py             # 載入 .env 與環境變數（環境變數優先）
├── models.py             # 核心資料模型：Platform、Post、AccountConfig、FetchResult
├── runner.py             # SocialBotRunner：輪詢排程、首次 Seed 防洗版、舊→新排序、錯誤隔離
├── storage.py            # StateStore：SQLite (data/state.db) 去重與帳號健康狀態紀錄
├── http_client.py        # 零依賴 urllib HTTP 客戶端（支援 429/5xx 重試與 URL Token 遮罩）
├── parsers.py            # RSS 2.0 / Atom XML 解析、HTML 轉純文字、日期格式解析
├── discord_client.py     # DiscordPublisher：支援 Webhook URL 與 Bot REST API v10（含 Embed 截斷）
└── fetchers/
    ├── __init__.py       # build_fetchers() 工廠函式
    ├── base.py           # BaseFetcher 基底類別、策略依序 Fallback 與共用 RSS 擷取
    ├── x_fetcher.py      # XFetcher：rss → api_v2 → syndication
    ├── ig_fetcher.py     # InstagramFetcher：rss → web_profile_info → html
    └── fb_fetcher.py     # FacebookFetcher：rss → graph_api → html

tests/
├── mock_server.py               # 本機 127.0.0.1 Mock 社群與 Discord HTTP 伺服器
├── test_parsers_and_storage.py  # 解析器與 SQLite StateStore 單元測試
└── test_e2e.py                  # 端對端整合測試（Seed、去重、Fallback、429 重試、CLI）

scripts/
├── start-rsshub.sh              # 啟動本機自架 RSSHub（選用；支援 RSSHUB_DIR / RSSHUB_NODE_VERSION）
└── run-once-with-rsshub.sh      # 自動啟動本機 RSSHub、執行 python -m nyanko_bot 並在結束後關閉

assets/
└── bot-icon.png                 # Bot 圖示素材

.github/workflows/ci.yml         # GitHub Actions CI（Python 3.10–3.13）
```

---

## 常用指令

本專案統一使用 **`uv`** 管理虛擬環境與執行指令（Python 版本見 `.python-version`）：

```bash
# 同步環境（核心零外部依賴）
uv sync

# 執行完整單元與端對端測試（CI 對應 Python 3.10–3.13）
uv run python -m unittest discover -s tests -v

# 驗證 CLI 進入點
uv run python -m nyanko_bot --help

# 健康檢查：實測三個社群帳號擷取狀態（不發送 Discord、不寫入 DB）
uv run python -m nyanko_bot --check
uv run python -m nyanko_bot --check --json

# 乾跑單次輪詢（不發送 Discord、不寫入 DB）
uv run python -m nyanko_bot --dry-run

# 單次輪詢 / 常駐執行（會實際推播至 Discord 並寫入 data/state.db）
uv run python -m nyanko_bot --once
uv run python -m nyanko_bot

# 發送測試訊息至 Discord（會實際發文到設定的頻道）
uv run python -m nyanko_bot --test-discord

# 搭配本機自架 RSSHub 單次執行（選用）
./scripts/run-once-with-rsshub.sh --dry-run
./scripts/run-once-with-rsshub.sh --once

# Shell 腳本語法檢查
bash -n scripts/start-rsshub.sh && bash -n scripts/run-once-with-rsshub.sh

# Lint 與格式檢查（Ruff，設定於 pyproject.toml）
uv run ruff check .
uv run ruff format --check .
```

> 注意：`tests/test_e2e.py` 會在本機 `127.0.0.1` 綁定臨時 Port 啟動 Mock Server；若在受限沙盒或設有 HTTP Proxy 的環境中執行失敗，請允許本機 loopback 連線並加上 `NO_PROXY=127.0.0.1,localhost`（若無法連網更新套件，可搭配 `uv run --no-sync`）。

---

## 開發與修改規範

1. **維持核心零外部依賴**
   - `nyanko_bot/` 核心邏輯必須僅使用 Python 3.10+ 標準函式庫（`urllib`、`sqlite3`、`xml.etree.ElementTree`、`html.parser` 等）。
   - 若需加入選用套件，請列於 `pyproject.toml` 的 `[project.optional-dependencies]` 並於函式內延遲匯入（lazy import）。

2. **保護敏感資訊與憑證**
   - 切勿將 `.env` 或 `data/state.db` 提交至 Git（已由 `.gitignore` 排除），也不要在日誌、輸出或回應中印出真實的 `DISCORD_WEBHOOK_URL`、`DISCORD_BOT_TOKEN`、`X_BEARER_TOKEN`、`IG_SESSION_ID`、`FB_ACCESS_TOKEN`。
   - 新增帶查詢參數憑證的請求時，確保透過 `HttpClient` 發出，使 `_redact_url` 能自動遮罩敏感參數。

3. **補齊可離線執行的測試**
   - 修改 fetcher、parser、storage、discord_client 或 runner 行為後，必須在 `tests/` 補充或更新測試，並透過 `tests/mock_server.py` 確保所有測試在無對外網路下也能穩定通過。
   - 完成任何程式碼修改後，至少執行 `uv run python -m unittest discover -s tests -v` 與 `uv run python -m nyanko_bot --help` 確認無誤。

4. **避免誤發訊息至正式 Discord 頻道**
   - 進行驗證或除錯時，優先使用 `--check`、`--dry-run` 或單元／整合測試；除非使用者明確要求，否則不要執行 `--test-discord` 或 `--once` 對正式頻道發送訊息。

5. **平台擷取實務限制（已知行為）**
   - 當 `.env` 未設定 `*_RSS_URL` 或平台 API/Session 憑證時，三個平台的免登入備援策略容易遭遇官方反爬與限流：
     - **X (`@PONOS_GAME`)**：`syndication` 端點常回傳 `HTTP 429 Too Many Requests`。
     - **Instagram (`@insta_nyanko_zh`)**：未登入時 `web_profile_info` 易回傳 `HTTP 404` 或被導向登入牆，HTML 不含 JSON-LD 貼文。
     - **Facebook (`@NyankoTW`)**：未登入直接抓取粉專 HTML 易回傳 `HTTP 400 Bad Request` 或登入牆。
   - 穩定運作建議為各平台設定 `X_RSS_URL`、`IG_RSS_URL`、`FB_RSS_URL`（如 RSSHub / RSS.app / FetchRSS，支援逗號分隔多個備援 URL），或填入對應的官方 API Token / Session。
   - 若使用 `scripts/start-rsshub.sh` 啟動本機自架 RSSHub，可透過 `RSSHUB_DIR`、`RSSHUB_HOST`、`RSSHUB_PORT` 與 `RSSHUB_NODE_VERSION`（搭配 `nvm`）調整環境，切勿在腳本中硬編碼特定 Node 版本或個人絕對路徑。
