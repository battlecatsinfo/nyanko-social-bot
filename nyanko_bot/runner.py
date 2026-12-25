"""Polling runner that coordinates fetchers, deduplication, and Discord delivery."""

from __future__ import annotations

import logging
import signal
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .config import BotConfig
from .discord_client import DiscordPublisher
from .fetchers import BaseFetcher, build_fetchers
from .http_client import HttpClient
from .models import AccountConfig, FetchResult, Platform, Post
from .storage import StateStore

logger = logging.getLogger(__name__)


@dataclass
class AccountCycleReport:
    account: AccountConfig
    ok: bool
    strategy_used: str | None = None
    fetched_count: int = 0
    seeded_count: int = 0
    published_count: int = 0
    errors: list[str] = field(default_factory=list)
    latest_post: Post | None = None


@dataclass
class CycleReport:
    accounts: list[AccountCycleReport] = field(default_factory=list)

    @property
    def total_published(self) -> int:
        return sum(a.published_count for a in self.accounts)

    @property
    def all_ok(self) -> bool:
        return all(a.ok for a in self.accounts)


def _sort_chronological(posts: list[Post]) -> list[Post]:
    """Sort posts oldest-first so Discord receives them in natural chronological order."""
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    # Preserve reverse feed order when timestamps are missing (feeds are usually newest-first)
    indexed = list(enumerate(posts))
    if all(p.published_at is None for p in posts):
        return list(reversed(posts))
    indexed.sort(key=lambda pair: (pair[1].published_at or epoch, -pair[0]))
    return [p for _, p in indexed]


class SocialBotRunner:
    """Runs fetch -> deduplicate -> publish cycles across all configured social accounts."""

    def __init__(
        self,
        config: BotConfig,
        *,
        http: HttpClient | None = None,
        store: StateStore | None = None,
        fetchers: dict[Platform, BaseFetcher] | None = None,
        discord: DiscordPublisher | None = None,
    ) -> None:
        self.config = config
        self.http = http or HttpClient(
            timeout=config.http_timeout,
            max_retries=config.http_max_retries,
        )
        self.store = store or StateStore(config.state_db_path)
        self.fetchers = fetchers or build_fetchers(self.http, config)
        self.discord = discord or DiscordPublisher(self.http, config)
        self._stop_requested = False

    def close(self) -> None:
        self.store.close()

    def check_account(self, account: AccountConfig) -> FetchResult:
        fetcher = self.fetchers[account.platform]
        return fetcher.fetch(account)

    def check_all(self, *, accounts: list[AccountConfig] | None = None) -> list[FetchResult]:
        """Fetch from all enabled accounts without publishing or mutating state."""
        targets = self.config.accounts if accounts is None else accounts
        results: list[FetchResult] = []
        for acc in targets:
            if not acc.enabled:
                continue
            results.append(self.check_account(acc))
        return results

    def run_once(
        self,
        *,
        dry_run: bool = False,
        accounts: list[AccountConfig] | None = None,
    ) -> CycleReport:
        """Execute a single poll cycle across all enabled accounts."""
        targets = self.config.accounts if accounts is None else accounts
        report = CycleReport()

        for account in targets:
            if not account.enabled:
                continue
            acc_report = self._process_account(account, dry_run=dry_run)
            report.accounts.append(acc_report)

        return report

    def _process_account(self, account: AccountConfig, *, dry_run: bool) -> AccountCycleReport:
        result = self.check_account(account)
        if not result.ok:
            err_summary = "; ".join(result.errors) or "no strategy succeeded"
            if not dry_run:
                self.store.record_fetch_error(account.platform.value, account.handle, err_summary)
            return AccountCycleReport(
                account=account,
                ok=False,
                errors=result.errors,
            )

        posts = result.posts
        latest = posts[0] if posts else None
        initialized = self.store.is_account_initialized(account.platform.value, account.handle)

        # First-run seeding: mark existing posts seen without spamming Discord
        if not initialized and self.config.seed_on_first_run:
            if not dry_run:
                self.store.mark_many_seen(posts)
                self.store.record_fetch_success(
                    account.platform.value,
                    account.handle,
                    result.strategy_used or "",
                    mark_initialized=True,
                )
            logger.info(
                "First run for %s (@%s): seeded %d existing posts (no Discord spam).",
                account.platform.value,
                account.handle,
                len(posts),
            )
            return AccountCycleReport(
                account=account,
                ok=True,
                strategy_used=result.strategy_used,
                fetched_count=len(posts),
                seeded_count=len(posts),
                published_count=0,
                latest_post=latest,
            )

        new_posts = self.store.filter_new_posts(posts)
        ordered = _sort_chronological(new_posts)
        to_publish = (
            ordered[-self.config.max_posts_per_cycle :]
            if self.config.max_posts_per_cycle > 0
            else ordered
        )

        published = 0
        publish_errors: list[str] = []
        for post in to_publish:
            if dry_run:
                logger.info(
                    "[DRY-RUN] Would publish %s (@%s) post %s: %s",
                    account.platform.value,
                    account.handle,
                    post.post_id,
                    post.url,
                )
                published += 1
                continue

            try:
                self.discord.publish_post(post, account)
                self.store.mark_seen(post)
                published += 1
                logger.info(
                    "Published %s (@%s) post %s to Discord.",
                    account.platform.value,
                    account.handle,
                    post.post_id,
                )
            except Exception as exc:
                msg = f"Discord publish failed for {post.post_id}: {exc}"
                publish_errors.append(msg)
                logger.error(msg)

        # If more new posts existed than max_posts_per_cycle, mark skipped older ones seen
        if not dry_run and not publish_errors and len(ordered) > len(to_publish):
            skipped = ordered[: len(ordered) - len(to_publish)]
            self.store.mark_many_seen(skipped)

        if not dry_run:
            self.store.record_fetch_success(
                account.platform.value,
                account.handle,
                result.strategy_used or "",
                mark_initialized=True,
            )

        return AccountCycleReport(
            account=account,
            ok=len(publish_errors) == 0,
            strategy_used=result.strategy_used,
            fetched_count=len(posts),
            published_count=published,
            errors=publish_errors,
            latest_post=latest,
        )

    def run_forever(self) -> None:
        """Continuously poll on the configured interval until interrupted."""
        self._stop_requested = False

        def _handle_signal(signum: int, _frame: object) -> None:
            logger.info("Received signal %s, shutting down gracefully...", signum)
            self._stop_requested = True

        try:
            signal.signal(signal.SIGINT, _handle_signal)
            signal.signal(signal.SIGTERM, _handle_signal)
        except ValueError:
            pass

        logger.info(
            "Starting Nyanko Social Bot (interval=%ds, accounts=%d)",
            self.config.poll_interval_seconds,
            len([a for a in self.config.accounts if a.enabled]),
        )

        while not self._stop_requested:
            report = self.run_once(dry_run=False)
            logger.info(
                "Cycle complete: published=%d, all_ok=%s",
                report.total_published,
                report.all_ok,
            )
            # Sleep in small chunks so SIGINT/SIGTERM exits promptly
            remaining = max(1, self.config.poll_interval_seconds)
            while remaining > 0 and not self._stop_requested:
                step = min(1, remaining)
                time.sleep(step)
                remaining -= step
