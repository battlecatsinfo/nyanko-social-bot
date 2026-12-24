#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
RSSHUB_PORT="${RSSHUB_PORT:-1200}"
RSSHUB_HOST="${RSSHUB_HOST:-127.0.0.1}"
RSSHUB_HEALTH_URL="http://${RSSHUB_HOST}:${RSSHUB_PORT}/healthz"
RSSHUB_LOG="${PROJECT_DIR}/data/rsshub.log"
STARTUP_TIMEOUT="${RSSHUB_STARTUP_TIMEOUT:-30}"

# 預設執行 --once；若傳入參數（例如 --dry-run、--check）則直接轉交給 python -m nyanko_bot
if [ "$#" -eq 0 ]; then
    BOT_ARGS=("--once")
else
    BOT_ARGS=("$@")
fi

RSSHUB_PID=""
STARTED_BY_SCRIPT=0

is_rsshub_ready() {
    curl -fsS --max-time 2 "$RSSHUB_HEALTH_URL" >/dev/null 2>&1
}

cleanup() {
    local exit_code=$?
    if [ "$STARTED_BY_SCRIPT" -eq 1 ] && [ -n "$RSSHUB_PID" ]; then
        echo "[3/3] 正在中止本機 RSSHub 伺服器 (PID: ${RSSHUB_PID})..."
        # 先通知子行程與主行程優雅結束
        pkill -TERM -P "$RSSHUB_PID" 2>/dev/null || true
        kill -TERM "$RSSHUB_PID" 2>/dev/null || true

        # 最多等待 5 秒讓行程正常結束
        for _ in $(seq 1 10); do
            if ! kill -0 "$RSSHUB_PID" 2>/dev/null; then
                break
            fi
            sleep 0.5
        done

        # 若仍存活則強制結束
        if kill -0 "$RSSHUB_PID" 2>/dev/null; then
            pkill -KILL -P "$RSSHUB_PID" 2>/dev/null || true
            kill -KILL "$RSSHUB_PID" 2>/dev/null || true
        fi
        wait "$RSSHUB_PID" 2>/dev/null || true
        echo "[3/3] 本機 RSSHub 伺服器已中止。"
    fi
    exit "$exit_code"
}

trap cleanup EXIT INT TERM

cd "$PROJECT_DIR"
mkdir -p "${PROJECT_DIR}/data"

# 1. 啟動本機 RSSHub
if is_rsshub_ready; then
    echo "[1/3] 偵測到本機 RSSHub 已在 ${RSSHUB_HOST}:${RSSHUB_PORT} 運行，直接使用現有服務。"
else
    echo "[1/3] 正在啟動本機 RSSHub (${RSSHUB_HOST}:${RSSHUB_PORT})..."
    "${SCRIPT_DIR}/start-rsshub.sh" >"$RSSHUB_LOG" 2>&1 &
    RSSHUB_PID=$!
    STARTED_BY_SCRIPT=1

    elapsed=0
    until is_rsshub_ready; do
        if ! kill -0 "$RSSHUB_PID" 2>/dev/null; then
            echo "[ERROR] RSSHub 啟動失敗，請查看日誌：${RSSHUB_LOG}" >&2
            tail -n 30 "$RSSHUB_LOG" >&2 || true
            exit 1
        fi
        if [ "$elapsed" -ge "$STARTUP_TIMEOUT" ]; then
            echo "[ERROR] 等待 RSSHub 啟動逾時 (${STARTUP_TIMEOUT}s)，請查看日誌：${RSSHUB_LOG}" >&2
            tail -n 30 "$RSSHUB_LOG" >&2 || true
            exit 1
        fi
        sleep 1
        elapsed=$((elapsed + 1))
    done
    echo "[1/3] RSSHub 已就緒 (PID: ${RSSHUB_PID})。"
fi

# 2. 執行 Discord Bot 擷取並推播新貼文
echo "[2/3] 正在執行 python -m nyanko_bot ${BOT_ARGS[*]}..."
uv run python -m nyanko_bot "${BOT_ARGS[@]}"
echo "[2/3] nyanko_bot 任務完成。"

# 3. 結束時會自動觸發 trap cleanup 中止 RSSHub
