"""X (Twitter) fetcher supporting RSS, official X API v2, and Syndication timeline."""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Callable
from typing import Any

from ..models import AccountConfig, Platform, Post
from ..parsers import parse_datetime
from .base import BaseFetcher

_NEXT_DATA_RE = re.compile(
    r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)


def parse_x_syndication_html(
    html_text: str,
    *,
    handle: str,
    author_name: str,
) -> list[Post]:
    """Parse tweets from X syndication timeline HTML (__NEXT_DATA__ JSON)."""
    match = _NEXT_DATA_RE.search(html_text)
    if not match:
        raise ValueError("Could not find __NEXT_DATA__ payload in X syndication response")

    payload = json.loads(match.group(1))
    entries = payload.get("props", {}).get("pageProps", {}).get("timeline", {}).get("entries", [])

    posts: list[Post] = []
    for entry in entries:
        if entry.get("type") != "tweet":
            continue
        tweet = (entry.get("content") or {}).get("tweet") or {}
        tweet_id = str(tweet.get("id_str") or tweet.get("id") or "").strip()
        if not tweet_id:
            continue

        user = tweet.get("user") or {}
        screen_name = str(user.get("screen_name") or handle)
        display_name = str(user.get("name") or author_name)
        text = str(tweet.get("full_text") or tweet.get("text") or "").strip()
        created_at = parse_datetime(tweet.get("created_at"))

        # Collect image/media URLs
        media_urls: list[str] = []
        ext_media = (tweet.get("extended_entities") or {}).get("media") or []
        ent_media = (tweet.get("entities") or {}).get("media") or []
        for m in [*ext_media, *ent_media]:
            u = m.get("media_url_https") or m.get("media_url")
            if u and u not in media_urls:
                media_urls.append(str(u))

        url = f"https://x.com/{screen_name}/status/{tweet_id}"
        posts.append(
            Post(
                platform=Platform.X,
                account=handle,
                post_id=tweet_id,
                url=url,
                text=text,
                author_name=f"{display_name} (@{screen_name})",
                published_at=created_at,
                image_url=media_urls[0] if media_urls else None,
                media_urls=tuple(media_urls),
                source_strategy="syndication",
            )
        )

    return posts


def parse_x_api_v2_response(
    payload: dict[str, Any],
    *,
    handle: str,
    author_name: str,
) -> list[Post]:
    """Parse tweets from official X API v2 /2/users/{id}/tweets response."""
    media_by_key: dict[str, str] = {}
    for media in (payload.get("includes") or {}).get("media") or []:
        key = media.get("media_key")
        url = media.get("url") or media.get("preview_image_url")
        if key and url:
            media_by_key[str(key)] = str(url)

    posts: list[Post] = []
    for item in payload.get("data") or []:
        tweet_id = str(item.get("id") or "").strip()
        if not tweet_id:
            continue
        text = str(item.get("text") or "").strip()
        created_at = parse_datetime(item.get("created_at"))
        media_keys = (item.get("attachments") or {}).get("media_keys") or []
        media_urls = [media_by_key[k] for k in media_keys if k in media_by_key]

        posts.append(
            Post(
                platform=Platform.X,
                account=handle,
                post_id=tweet_id,
                url=f"https://x.com/{handle}/status/{tweet_id}",
                text=text,
                author_name=f"{author_name} (@{handle})",
                published_at=created_at,
                image_url=media_urls[0] if media_urls else None,
                media_urls=tuple(media_urls),
                source_strategy="api_v2",
            )
        )
    return posts


class XFetcher(BaseFetcher):
    """Fetches recent posts from an X (Twitter) account."""

    default_strategies = ("rss", "api_v2", "syndication")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._user_id_cache: dict[str, str] = {}

    def get_strategy_handlers(self) -> dict[str, Callable[[AccountConfig], list[Post] | None]]:
        return {
            "rss": self._fetch_from_rss,
            "api_v2": self._fetch_api_v2,
            "syndication": self._fetch_syndication,
        }

    def _fetch_api_v2(self, account: AccountConfig) -> list[Post] | None:
        token = self.config.x_bearer_token
        if not token:
            return None

        api_base = (account.api_base_url or "https://api.x.com").rstrip("/")
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        user_id = self._user_id_cache.get(account.handle.lower())
        if not user_id:
            user_url = f"{api_base}/2/users/by/username/{urllib.parse.quote(account.handle)}"
            user_resp = self.http.get(user_url, headers=headers).json()
            user_id = str((user_resp.get("data") or {}).get("id") or "")
            if not user_id:
                raise ValueError(f"X API v2 did not return user id for @{account.handle}")
            self._user_id_cache[account.handle.lower()] = user_id

        params = urllib.parse.urlencode(
            {
                "max_results": "10",
                "exclude": "retweets,replies",
                "tweet.fields": "created_at,attachments",
                "expansions": "attachments.media_keys",
                "media.fields": "url,preview_image_url",
            }
        )
        tweets_url = f"{api_base}/2/users/{user_id}/tweets?{params}"
        payload = self.http.get(tweets_url, headers=headers).json()
        return parse_x_api_v2_response(payload, handle=account.handle, author_name=account.name)

    def _fetch_syndication(self, account: AccountConfig) -> list[Post]:
        base = (account.web_base_url or "https://syndication.twitter.com").rstrip("/")
        url = f"{base}/srv/timeline-profile/screen-name/{urllib.parse.quote(account.handle)}"
        resp = self.http.get(url, headers={"Accept": "text/html,application/xhtml+xml"})
        return parse_x_syndication_html(resp.text, handle=account.handle, author_name=account.name)
