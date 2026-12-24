"""Configuration loader supporting .env files and environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .models import AccountConfig, Platform


def load_dotenv(env_path: str | Path = ".env") -> None:
    """Load key=value pairs from a .env file into os.environ (without overwriting existing vars)."""
    path = Path(env_path)
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _split_urls(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [u.strip() for u in raw.split(",") if u.strip()]


@dataclass
class BotConfig:
    """Top-level bot configuration."""

    discord_bot_token: str | None = None
    discord_channel_id: str | None = None
    discord_webhook_url: str | None = None
    discord_api_base: str = "https://discord.com/api/v10"

    poll_interval_seconds: int = 7200
    state_db_path: str = "data/state.db"
    seed_on_first_run: bool = True
    max_posts_per_cycle: int = 5
    http_timeout: float = 15.0
    http_max_retries: int = 2

    # Optional platform credentials
    x_bearer_token: str | None = None
    ig_session_id: str | None = None
    fb_access_token: str | None = None

    accounts: list[AccountConfig] = field(default_factory=list)

    def resolve_discord_target(self, account: AccountConfig) -> tuple[str | None, str | None]:
        """Return (webhook_url, channel_id) for an account, preferring account-level overrides."""
        webhook = account.webhook_url or self.discord_webhook_url
        channel_id = account.channel_id or self.discord_channel_id
        return webhook, channel_id

    def has_discord_credentials(self) -> bool:
        if self.discord_webhook_url:
            return True
        if self.discord_bot_token and self.discord_channel_id:
            return True
        for acc in self.accounts:
            if acc.webhook_url or (self.discord_bot_token and acc.channel_id):
                return True
        return False


def default_accounts() -> list[AccountConfig]:
    """Return the three default Nyanko (Battle Cats) accounts."""
    return [
        AccountConfig(
            name="貓咪大戰爭 日文版 X",
            platform=Platform.X,
            handle="PONOS_GAME",
            enabled=True,
            channel_id=os.environ.get("DISCORD_CHANNEL_ID_X") or None,
            webhook_url=os.environ.get("DISCORD_WEBHOOK_URL_X") or None,
            rss_urls=_split_urls(os.environ.get("X_RSS_URL")),
            strategies=["rss", "api_v2", "syndication"],
        ),
        AccountConfig(
            name="貓咪大戰爭 繁體中文版 Instagram",
            platform=Platform.INSTAGRAM,
            handle="insta_nyanko_zh",
            enabled=True,
            channel_id=os.environ.get("DISCORD_CHANNEL_ID_IG") or None,
            webhook_url=os.environ.get("DISCORD_WEBHOOK_URL_IG") or None,
            rss_urls=_split_urls(os.environ.get("IG_RSS_URL")),
            strategies=["rss", "web_profile_info", "html"],
        ),
        AccountConfig(
            name="貓咪大戰爭 繁體中文版 Facebook",
            platform=Platform.FACEBOOK,
            handle="NyankoTW",
            enabled=True,
            channel_id=os.environ.get("DISCORD_CHANNEL_ID_FB") or None,
            webhook_url=os.environ.get("DISCORD_WEBHOOK_URL_FB") or None,
            rss_urls=_split_urls(os.environ.get("FB_RSS_URL")),
            strategies=["rss", "graph_api", "html"],
        ),
    ]


def load_config(env_path: str | Path | None = ".env") -> BotConfig:
    """Load BotConfig from optional .env file and environment variables."""
    if env_path is not None:
        load_dotenv(env_path)

    return BotConfig(
        discord_bot_token=os.environ.get("DISCORD_BOT_TOKEN") or None,
        discord_channel_id=os.environ.get("DISCORD_CHANNEL_ID") or None,
        discord_webhook_url=os.environ.get("DISCORD_WEBHOOK_URL") or None,
        discord_api_base=os.environ.get("DISCORD_API_BASE") or "https://discord.com/api/v10",
        poll_interval_seconds=int(os.environ.get("POLL_INTERVAL_SECONDS") or 7200),
        state_db_path=os.environ.get("STATE_DB_PATH") or "data/state.db",
        seed_on_first_run=_env_bool("SEED_ON_FIRST_RUN", True),
        max_posts_per_cycle=int(os.environ.get("MAX_POSTS_PER_CYCLE") or 5),
        http_timeout=float(os.environ.get("HTTP_TIMEOUT") or 15.0),
        http_max_retries=int(os.environ.get("HTTP_MAX_RETRIES") or 2),
        x_bearer_token=os.environ.get("X_BEARER_TOKEN") or None,
        ig_session_id=os.environ.get("IG_SESSION_ID") or None,
        fb_access_token=os.environ.get("FB_ACCESS_TOKEN") or None,
        accounts=default_accounts(),
    )
