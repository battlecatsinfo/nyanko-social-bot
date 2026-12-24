"""Discord publisher supporting both Bot Token (REST API v10) and Webhook URLs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from . import __version__
from .config import BotConfig
from .http_client import HttpClient
from .models import AccountConfig, Platform, Post

DISCORD_BOT_USER_AGENT = (
    f"DiscordBot (https://github.com/battlecatsinfo/nyanko-social-bot, {__version__})"
)

PLATFORM_STYLE: dict[Platform, dict[str, Any]] = {
    Platform.X: {
        "label": "X (Twitter)",
        "color": 0x1DA1F2,
        "profile_url": "https://x.com/{handle}",
    },
    Platform.INSTAGRAM: {
        "label": "Instagram",
        "color": 0xE1306C,
        "profile_url": "https://www.instagram.com/{handle}/",
    },
    Platform.FACEBOOK: {
        "label": "Facebook",
        "color": 0x1877F2,
        "profile_url": "https://www.facebook.com/{handle}",
    },
}

MAX_EMBED_DESCRIPTION = 3900


def build_post_payload(post: Post, account: AccountConfig) -> dict[str, Any]:
    """Build a Discord message JSON payload with a rich Embed for a social post."""
    style = PLATFORM_STYLE[post.platform]

    description = post.text.strip()
    if len(description) > MAX_EMBED_DESCRIPTION:
        description = description[: MAX_EMBED_DESCRIPTION - 1].rstrip() + "…"
    if not description:
        description = "（此貼文無文字內容，請點擊連結查看）"

    embed: dict[str, Any] = {
        "title": f"@{account.handle} 新貼文！",
        "url": post.url,
        "description": description,
        "color": style["color"],
        "footer": {
            "text": f"{style['label']} • @{account.handle}",
        },
    }

    ts = post.published_iso()
    if ts:
        embed["timestamp"] = ts

    if post.image_url:
        embed["image"] = {"url": post.image_url}

    return {
        "content": f"📢 **{account.name}** 有新貼文！\n{post.url}",
        "embeds": [embed],
    }


class DiscordPublisher:
    """Publishes formatted embeds to Discord via Webhook or Bot REST API."""

    def __init__(self, http: HttpClient, config: BotConfig) -> None:
        self.http = http
        self.config = config

    def publish_post(self, post: Post, account: AccountConfig) -> dict[str, Any]:
        """Send a social media Post to the Discord target configured for the account."""
        payload = build_post_payload(post, account)
        return self._send_payload(payload, account=account)

    def send_test_message(self, account: AccountConfig | None = None) -> dict[str, Any]:
        """Send a test embed to verify Discord Bot Token / Webhook connectivity."""
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        payload = {
            "content": "✅ 貓咪大戰爭社群通知 Bot 連線測試成功！",
            "embeds": [
                {
                    "title": "Nyanko Social Bot — 連線測試",
                    "description": (
                        "目前追蹤目標：\n"
                        "• X：`@PONOS_GAME`\n"
                        "• Instagram：`@insta_nyanko_zh`\n"
                        "• Facebook：`@NyankoTW`"
                    ),
                    "color": 0xF5A623,
                    "timestamp": now_iso,
                    "footer": {"text": "Nyanko Social Bot"},
                }
            ],
        }
        return self._send_payload(payload, account=account)

    def _send_payload(
        self,
        payload: dict[str, Any],
        *,
        account: AccountConfig | None = None,
    ) -> dict[str, Any]:
        if account is not None:
            webhook_url, channel_id = self.config.resolve_discord_target(account)
        else:
            webhook_url = self.config.discord_webhook_url
            channel_id = self.config.discord_channel_id

        # Prefer Bot Token + Channel ID when explicitly configured, or Webhook when provided
        if webhook_url:
            sep = "&" if "?" in webhook_url else "?"
            url = f"{webhook_url}{sep}wait=true"
            resp = self.http.post_json(url, payload)
            return resp.json() if resp.body else {"status": resp.status}

        if self.config.discord_bot_token and channel_id:
            api_base = self.config.discord_api_base.rstrip("/")
            url = f"{api_base}/channels/{channel_id}/messages"
            headers = {
                "Authorization": f"Bot {self.config.discord_bot_token}",
                "User-Agent": DISCORD_BOT_USER_AGENT,
            }
            resp = self.http.post_json(url, payload, headers=headers)
            return resp.json() if resp.body else {"status": resp.status}

        raise ValueError(
            "Discord target not configured. Set DISCORD_WEBHOOK_URL or both "
            "DISCORD_BOT_TOKEN and DISCORD_CHANNEL_ID."
        )
