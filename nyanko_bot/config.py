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


def _env_str(name: str) -> str | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    val = raw.strip()
    return val or None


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
    app_update_accounts: list[AccountConfig] = field(default_factory=list)
    discord_channel_id_update: str | None = None
    discord_webhook_url_update: str | None = None

    def resolve_discord_target(self, account: AccountConfig) -> tuple[str | None, str | None]:
        """Return (webhook_url, channel_id) for an account, preferring account-level overrides."""
        if account.webhook_url:
            return account.webhook_url, None
        if account.channel_id:
            return None, account.channel_id
        if account.platform == Platform.APP_STORE:
            if self.discord_webhook_url_update:
                return self.discord_webhook_url_update, None
            if self.discord_channel_id_update:
                return None, self.discord_channel_id_update
        if self.discord_webhook_url:
            return self.discord_webhook_url, None
        return None, self.discord_channel_id

    def describe_discord_target(self, account: AccountConfig) -> str:
        """Return a safe, human-readable target summary without exposing secrets."""
        webhook, channel_id = self.resolve_discord_target(account)
        if webhook:
            return "webhook"
        if channel_id:
            if self.discord_bot_token:
                return f"channel:{channel_id}"
            return f"channel:{channel_id} (missing DISCORD_BOT_TOKEN)"
        return "unconfigured"

    def has_discord_credentials(self, *, include_updates: bool = False) -> bool:
        if self.discord_webhook_url:
            return True
        if self.discord_bot_token and self.discord_channel_id:
            return True
        if include_updates:
            if self.discord_webhook_url_update:
                return True
            if self.discord_bot_token and self.discord_channel_id_update:
                return True
        targets = self.app_update_accounts if include_updates else self.accounts
        for acc in targets:
            if not acc.enabled:
                continue
            webhook, channel_id = self.resolve_discord_target(acc)
            if webhook or (self.discord_bot_token and channel_id):
                return True
        return False


def default_accounts() -> list[AccountConfig]:
    """Return the three default Nyanko (Battle Cats) accounts."""
    return [
        AccountConfig(
            name="貓咪大戰爭 日文版 X",
            platform=Platform.X,
            handle="PONOS_GAME",
            enabled=_env_bool("X_ENABLED", True),
            channel_id=_env_str("DISCORD_CHANNEL_ID_X"),
            webhook_url=_env_str("DISCORD_WEBHOOK_URL_X"),
            rss_urls=_split_urls(os.environ.get("X_RSS_URL")),
            strategies=["rss", "api_v2", "syndication"],
        ),
        AccountConfig(
            name="貓咪大戰爭 繁體中文版 Instagram",
            platform=Platform.INSTAGRAM,
            handle="insta_nyanko_zh",
            enabled=_env_bool("IG_ENABLED", True),
            channel_id=_env_str("DISCORD_CHANNEL_ID_IG"),
            webhook_url=_env_str("DISCORD_WEBHOOK_URL_IG"),
            rss_urls=_split_urls(os.environ.get("IG_RSS_URL")),
            strategies=["rss", "web_profile_info", "html"],
        ),
        AccountConfig(
            name="貓咪大戰爭 繁體中文版 Facebook",
            platform=Platform.FACEBOOK,
            handle="NyankoTW",
            enabled=_env_bool("FB_ENABLED", True),
            channel_id=_env_str("DISCORD_CHANNEL_ID_FB"),
            webhook_url=_env_str("DISCORD_WEBHOOK_URL_FB"),
            rss_urls=_split_urls(os.environ.get("FB_RSS_URL")),
            strategies=["rss", "graph_api", "html"],
        ),
    ]


def default_app_update_accounts() -> list[AccountConfig]:
    """Return the four regional iOS App Store Battle Cats apps."""
    specs = [
        ("TW", "繁體中文版", "jp.co.ponos.battlecatstw", "tw", "nyanko_update_tw"),
        ("JP", "日文版", "jp.co.ponos.battlecats", "jp", "nyanko_update_jp"),
        ("EN", "英文版", "jp.co.ponos.battlecatsen", "us", "nyanko_update_en"),
        ("KR", "韓文版", "jp.co.ponos.battlecatskr", "kr", "nyanko_update_kr"),
    ]
    accounts: list[AccountConfig] = []
    for region, label, bundle_id, country, default_role in specs:
        accounts.append(
            AccountConfig(
                name=f"《貓咪大戰爭》{label}",
                platform=Platform.APP_STORE,
                handle=bundle_id,
                enabled=True,
                channel_id=_env_str(f"DISCORD_CHANNEL_ID_UPDATE_{region}"),
                webhook_url=_env_str(f"DISCORD_WEBHOOK_URL_UPDATE_{region}"),
                strategies=["itunes_lookup"],
                country=country,
                region=region,
                role_id=_env_str(f"DISCORD_ROLE_ID_UPDATE_{region}"),
                role_name=_env_str(f"DISCORD_ROLE_NAME_UPDATE_{region}") or default_role,
            )
        )
    return accounts


def load_config(env_path: str | Path | None = ".env") -> BotConfig:
    """Load BotConfig from optional .env file and environment variables."""
    if env_path is not None:
        load_dotenv(env_path)

    return BotConfig(
        discord_bot_token=_env_str("DISCORD_BOT_TOKEN"),
        discord_channel_id=_env_str("DISCORD_CHANNEL_ID"),
        discord_webhook_url=_env_str("DISCORD_WEBHOOK_URL"),
        discord_channel_id_update=_env_str("DISCORD_CHANNEL_ID_UPDATE"),
        discord_webhook_url_update=_env_str("DISCORD_WEBHOOK_URL_UPDATE"),
        discord_api_base=_env_str("DISCORD_API_BASE") or "https://discord.com/api/v10",
        poll_interval_seconds=int(os.environ.get("POLL_INTERVAL_SECONDS") or 7200),
        state_db_path=_env_str("STATE_DB_PATH") or "data/state.db",
        seed_on_first_run=_env_bool("SEED_ON_FIRST_RUN", True),
        max_posts_per_cycle=int(os.environ.get("MAX_POSTS_PER_CYCLE") or 5),
        http_timeout=float(os.environ.get("HTTP_TIMEOUT") or 15.0),
        http_max_retries=int(os.environ.get("HTTP_MAX_RETRIES") or 2),
        x_bearer_token=_env_str("X_BEARER_TOKEN"),
        ig_session_id=_env_str("IG_SESSION_ID"),
        fb_access_token=_env_str("FB_ACCESS_TOKEN"),
        accounts=default_accounts(),
        app_update_accounts=default_app_update_accounts(),
    )
