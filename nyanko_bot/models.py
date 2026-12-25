"""Core data models for the Nyanko Social-to-Discord bot."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class Platform(str, Enum):
    X = "x"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"
    APP_STORE = "app_store"


@dataclass(frozen=True)
class Post:
    """Normalized social media post or app update entry."""

    platform: Platform
    account: str
    post_id: str
    url: str
    text: str
    author_name: str
    published_at: datetime | None = None
    image_url: str | None = None
    media_urls: tuple[str, ...] = ()
    source_strategy: str = ""
    version: str | None = None

    @property
    def unique_key(self) -> str:
        return f"{self.platform.value}:{self.account.lower()}:{self.post_id}"

    def published_iso(self) -> str | None:
        if self.published_at is None:
            return None
        dt = self.published_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass
class AccountConfig:
    """Configuration for a single tracked social media account or app."""

    name: str
    platform: Platform
    handle: str
    enabled: bool = True
    channel_id: str | None = None
    webhook_url: str | None = None
    rss_urls: list[str] = field(default_factory=list)
    strategies: list[str] = field(default_factory=list)
    # Optional custom endpoints (also used for testing/self-hosted bridges)
    api_base_url: str | None = None
    web_base_url: str | None = None
    # Optional App Store / release update metadata
    country: str | None = None
    region: str | None = None
    role_id: str | None = None
    role_name: str | None = None


@dataclass
class FetchResult:
    """Result returned by a platform fetcher, including diagnostics."""

    account: AccountConfig
    posts: list[Post] = field(default_factory=list)
    strategy_used: str | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.strategy_used is not None
