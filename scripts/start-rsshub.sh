#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
RSSHUB_DIR="${RSSHUB_DIR:-$PROJECT_DIR/rsshub}"

if [ ! -d "$RSSHUB_DIR" ] || [ ! -x "$RSSHUB_DIR/node_modules/.bin/tsx" ]; then
    echo "[ERROR] 找不到本機 RSSHub 或相依套件：${RSSHUB_DIR}" >&2
    echo "        請先於 rsshub/ 安裝 RSSHub，或設定 RSSHUB_DIR 環境變數。" >&2
    exit 1
fi

cd "$RSSHUB_DIR"

export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
if [ -s "$NVM_DIR/nvm.sh" ]; then
    # nvm.sh 與部分 nvm 子指令在 set -u / set -e 下可能回傳非零，故暫時關閉
    set +eu
    # shellcheck disable=SC1091
    . "$NVM_DIR/nvm.sh"
    if [ -n "${RSSHUB_NODE_VERSION:-}" ]; then
        nvm use "$RSSHUB_NODE_VERSION" >/dev/null
        nvm_rc=$?
        if [ "$nvm_rc" -ne 0 ]; then
            echo "[ERROR] nvm 無法切換至 Node.js ${RSSHUB_NODE_VERSION}" >&2
            exit "$nvm_rc"
        fi
    elif [ -f "$RSSHUB_DIR/.nvmrc" ]; then
        nvm use >/dev/null
    fi
    set -eu
fi

exec env NODE_ENV=dev NODE_OPTIONS="--max-http-header-size=32768" ./node_modules/.bin/tsx lib/index.ts