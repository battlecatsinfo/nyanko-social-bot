"""Discord publisher supporting both Bot Token (REST API v10) and Webhook URLs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from . import __version__
from .config import BotConfig
from .fetchers.app_store_fetcher import extract_release_notes_preview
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
    Platform.APP_STORE: {
        "label": "App Store",
        "color": 0x0D96F6,
        "profile_url": "https://apps.apple.com/",
    },
}

PLATFORM_ENV_SUFFIX: dict[Platform, str] = {
    Platform.X: "X",
    Platform.INSTAGRAM: "IG",
    Platform.FACEBOOK: "FB",
    Platform.APP_STORE: "UPDATE",
}

MAX_EMBED_DESCRIPTION = 3900


def build_post_payload(post: Post, account: AccountConfig) -> dict[str, Any]:
    """Build a Discord message JSON payload with a rich Embed for a social post or app update."""
    style = PLATFORM_STYLE[post.platform]

    if post.platform == Platform.APP_STORE:
        return _build_app_update_payload(post, account, style)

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


def _build_app_update_payload(
    post: Post,
    account: AccountConfig,
    style: dict[str, Any],
) -> dict[str, Any]:
    version = post.version or "unknown"
    region = (account.region or account.country or "").upper()
    preview = extract_release_notes_preview(post.text, version=version)

    description = post.text.strip()
    if len(description) > MAX_EMBED_DESCRIPTION:
        description = description[: MAX_EMBED_DESCRIPTION - 1].rstrip() + "…"
    if not description:
        description = "（此版本未提供更新說明，請點擊連結查看）"

    allowed_mentions: dict[str, Any] = {}
    if account.role_id:
        mention = f"<@&{account.role_id}>"
        allowed_mentions = {"roles": [account.role_id]}
    else:
        role_label = account.role_name or f"nyanko_update_{region.lower() or 'app'}"
        mention = f"@{role_label}"

    embed: dict[str, Any] = {
        "title": f"{account.name} v{version}",
        "url": post.url,
        "description": description,
        "color": style["color"],
        "footer": {
            "text": f"{style['label']} ({region}) • {account.handle}"
            if region
            else f"{style['label']} • {account.handle}",
        },
    }

    ts = post.published_iso()
    if ts:
        embed["timestamp"] = ts

    if post.image_url:
        embed["thumbnail"] = {"url": post.image_url}

    payload: dict[str, Any] = {
        "content": f"{mention} {account.name}更新啦！（`{version}`）\n更新內容預覽：{preview}",
        "embeds": [embed],
    }
    if allowed_mentions:
        payload["allowed_mentions"] = allowed_mentions
    return payload


class DiscordPublisher:
    """Publishes formatted embeds to Discord via Webhook or Bot REST API."""

    def __init__(self, http: HttpClient, config: BotConfig) -> None:
        self.http = http
        self.config = config

    def publish_post(self, post: Post, account: AccountConfig) -> dict[str, Any]:
        """Send a social media Post to the Discord target configured for the account."""
        payload = build_post_payload(post, account)
        return self._send_payload(payload, account=account)

    def group_accounts_by_target(
        self,
    ) -> list[tuple[list[AccountConfig], str | None, str | None]]:
        """Group enabled accounts that share the same resolved Discord target."""
        enabled = [acc for acc in self.config.accounts if acc.enabled]
        if not enabled:
            return [([], self.config.discord_webhook_url, self.config.discord_channel_id)]

        groups: dict[tuple[str | None, str | None], list[AccountConfig]] = {}
        for acc in enabled:
            key = self.config.resolve_discord_target(acc)
            groups.setdefault(key, []).append(acc)

        return [(accs, webhook, channel_id) for (webhook, channel_id), accs in groups.items()]

    def send_test_message(
        self,
        account: AccountConfig | None = None,
        *,
        target_accounts: list[AccountConfig] | None = None,
    ) -> dict[str, Any]:
        """Send a test embed to verify Discord Bot Token / Webhook connectivity."""
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        listed = target_accounts if target_accounts is not None else ([account] if account else [])
        if listed:
            lines = [
                f"• {PLATFORM_STYLE[acc.platform]['label']}：`@{acc.handle}`" for acc in listed
            ]
            description = "此頻道追蹤目標：\n" + "\n".join(lines)
            if len(listed) == 1:
                only = listed[0]
                title = f"Nyanko Social Bot — {only.name} 連線測試"
                color = PLATFORM_STYLE[only.platform]["color"]
            else:
                title = "Nyanko Social Bot — 連線測試"
                color = 0xF5A623
        else:
            title = "Nyanko Social Bot — 連線測試"
            description = (
                "目前追蹤目標：\n"
                "• X：`@PONOS_GAME`\n"
                "• Instagram：`@insta_nyanko_zh`\n"
                "• Facebook：`@NyankoTW`"
            )
            color = 0xF5A623

        payload = {
            "content": "✅ 貓咪大戰爭社群通知 Bot 連線測試成功！",
            "embeds": [
                {
                    "title": title,
                    "description": description,
                    "color": color,
                    "timestamp": now_iso,
                    "footer": {"text": "Nyanko Social Bot"},
                }
            ],
        }
        send_account = account or (listed[0] if listed else None)
        return self._send_payload(payload, account=send_account)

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

        if account is not None:
            suffix = PLATFORM_ENV_SUFFIX[account.platform]
            raise ValueError(
                f"Discord target not configured for {account.name} (@{account.handle}). "
                f"Set DISCORD_WEBHOOK_URL_{suffix} / DISCORD_WEBHOOK_URL, or "
                f"DISCORD_BOT_TOKEN with DISCORD_CHANNEL_ID_{suffix} / DISCORD_CHANNEL_ID."
            )

        raise ValueError(
            "Discord target not configured. Set DISCORD_WEBHOOK_URL or both "
            "DISCORD_BOT_TOKEN and DISCORD_CHANNEL_ID (or DISCORD_CHANNEL_ID_{X,IG,FB})."
        )
