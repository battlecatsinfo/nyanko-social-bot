"""iOS App Store version update fetcher using the public iTunes Lookup API."""

from __future__ import annotations

import time
import urllib.parse
from collections.abc import Callable
from typing import Any

from ..models import AccountConfig, Platform, Post
from ..parsers import parse_datetime
from .base import BaseFetcher

DEFAULT_PREVIEW_MAX_LEN = 220


def extract_release_notes_preview(
    release_notes: str,
    *,
    version: str | None = None,
    max_len: int = DEFAULT_PREVIEW_MAX_LEN,
) -> str:
    """Build a compact single-line release notes preview suitable for Discord content.

    Example: ``[16.0.1] ■修正部分程式錯誤``.
    """
    lines = [line.strip() for line in release_notes.splitlines() if line.strip()]
    if not lines:
        return f"[{version}] （無更新說明）" if version else "（無更新說明）"

    # Combine up to the first 2 non-empty lines when the first line is just a version header
    # such as "[16.0.1]" so the preview always contains useful text.
    if len(lines) >= 2 and lines[0].startswith("[") and lines[0].endswith("]"):
        preview = f"{lines[0]} {lines[1]}"
    else:
        preview = " ".join(lines[:2]) if len(lines) >= 2 and len(lines[0]) < 16 else lines[0]

    if len(preview) > max_len:
        preview = preview[: max_len - 1].rstrip() + "…"
    return preview


def parse_app_store_lookup(
    payload: dict[str, Any],
    *,
    bundle_id: str,
    author_name: str,
    country: str = "tw",
) -> list[Post]:
    """Parse app version info from an iTunes Lookup API JSON response."""
    results = payload.get("results") or []
    if not results:
        raise ValueError(f"No App Store results found for bundleId={bundle_id} (country={country})")

    item = results[0]
    version = str(item.get("version") or "").strip()
    if not version:
        raise ValueError(f"App Store response missing version for bundleId={bundle_id}")

    release_notes = str(item.get("releaseNotes") or "").strip()
    track_id = item.get("trackId")
    default_url = (
        f"https://apps.apple.com/{country}/app/id{track_id}"
        if track_id
        else f"https://apps.apple.com/{country}/"
    )
    track_url = str(item.get("trackViewUrl") or default_url).strip()
    artwork = item.get("artworkUrl512") or item.get("artworkUrl100")
    img_url = str(artwork).strip() if artwork else None

    return [
        Post(
            platform=Platform.APP_STORE,
            account=bundle_id,
            post_id=f"{bundle_id}:{version}",
            url=track_url,
            text=release_notes,
            author_name=author_name,
            published_at=parse_datetime(item.get("currentVersionReleaseDate")),
            image_url=img_url,
            media_urls=(img_url,) if img_url else (),
            source_strategy="itunes_lookup",
            version=version,
        )
    ]


class AppStoreFetcher(BaseFetcher):
    """Fetches current app version and release notes from the iTunes Lookup API."""

    default_strategies = ("itunes_lookup",)

    def get_strategy_handlers(self) -> dict[str, Callable[[AccountConfig], list[Post] | None]]:
        return {
            "itunes_lookup": self._fetch_itunes_lookup,
        }

    def _fetch_itunes_lookup(self, account: AccountConfig) -> list[Post]:
        base = (account.api_base_url or "https://itunes.apple.com").rstrip("/")
        country = (account.country or "tw").lower()
        params = urllib.parse.urlencode(
            {
                "bundleId": account.handle,
                "country": country,
                "_": str(int(time.time())),
            }
        )
        url = f"{base}/lookup?{params}"
        payload = self.http.get(url, headers={"Accept": "application/json"}).json()
        return parse_app_store_lookup(
            payload,
            bundle_id=account.handle,
            author_name=account.name,
            country=country,
        )
