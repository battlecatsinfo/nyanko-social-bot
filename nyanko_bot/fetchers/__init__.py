"""Fetcher factory mapping platforms to their fetcher implementations."""

from __future__ import annotations

from ..config import BotConfig
from ..http_client import HttpClient
from ..models import Platform
from .app_store_fetcher import AppStoreFetcher
from .base import BaseFetcher
from .fb_fetcher import FacebookFetcher
from .ig_fetcher import InstagramFetcher
from .x_fetcher import XFetcher


def build_fetchers(http: HttpClient, config: BotConfig) -> dict[Platform, BaseFetcher]:
    """Instantiate fetchers for all supported social platforms and app stores."""
    return {
        Platform.X: XFetcher(http, config),
        Platform.INSTAGRAM: InstagramFetcher(http, config),
        Platform.FACEBOOK: FacebookFetcher(http, config),
        Platform.APP_STORE: AppStoreFetcher(http, config),
    }


__all__ = [
    "AppStoreFetcher",
    "BaseFetcher",
    "FacebookFetcher",
    "InstagramFetcher",
    "XFetcher",
    "build_fetchers",
]
