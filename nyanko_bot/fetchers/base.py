"""Base fetcher interface with multi-strategy fallback execution."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable

from ..config import BotConfig
from ..http_client import HttpClient
from ..models import AccountConfig, FetchResult, Post
from ..parsers import parse_rss_or_atom

logger = logging.getLogger(__name__)


class BaseFetcher(ABC):
    """Abstract social platform fetcher with ordered strategy fallback."""

    default_strategies: tuple[str, ...] = ("rss",)

    def __init__(self, http: HttpClient, config: BotConfig) -> None:
        self.http = http
        self.config = config

    @abstractmethod
    def get_strategy_handlers(self) -> dict[str, Callable[[AccountConfig], list[Post]]]:
        """Return mapping of strategy name -> callable(account) -> list[Post]."""

    def fetch(self, account: AccountConfig) -> FetchResult:
        """Try configured strategies in order until one succeeds."""
        handlers = self.get_strategy_handlers()
        strategies = account.strategies or list(self.default_strategies)
        result = FetchResult(account=account)

        for strategy in strategies:
            handler = handlers.get(strategy)
            if handler is None:
                result.errors.append(f"{strategy}: unknown strategy")
                continue
            try:
                posts = handler(account)
                if posts is None:
                    result.errors.append(f"{strategy}: skipped (not configured)")
                    continue
                result.posts = posts
                result.strategy_used = strategy
                logger.info(
                    "Fetched %d posts for %s (@%s) via strategy '%s'",
                    len(posts),
                    account.platform.value,
                    account.handle,
                    strategy,
                )
                return result
            except Exception as exc:
                msg = f"{strategy}: {exc}"
                result.errors.append(msg)
                logger.warning(
                    "Strategy '%s' failed for %s (@%s): %s",
                    strategy,
                    account.platform.value,
                    account.handle,
                    exc,
                )

        return result

    def _fetch_from_rss(self, account: AccountConfig) -> list[Post] | None:
        """Shared RSS/Atom fetcher used when account.rss_urls is configured."""
        if not account.rss_urls:
            return None

        last_err: Exception | None = None
        for url in account.rss_urls:
            try:
                resp = self.http.get(
                    url,
                    headers={
                        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8"
                    },
                )
                posts = parse_rss_or_atom(
                    resp.text,
                    platform=account.platform,
                    account=account.handle,
                    author_name=account.name,
                    source_strategy=f"rss:{url}",
                )
                return posts
            except Exception as exc:
                last_err = exc
                logger.debug("RSS URL %s failed: %s", url, exc)

        if last_err is not None:
            raise last_err
        return None
