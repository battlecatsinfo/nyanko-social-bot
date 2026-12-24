"""Facebook Page fetcher supporting RSS, Meta Graph API, and public HTML/JSON-LD."""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Callable
from typing import Any

from ..models import AccountConfig, Platform, Post
from ..parsers import parse_datetime
from .base import BaseFetcher

_LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)


def parse_fb_graph_api(
    payload: dict[str, Any],
    *,
    handle: str,
    author_name: str,
) -> list[Post]:
    """Parse posts from Meta Graph API /{page}/posts response."""
    posts: list[Post] = []
    for item in payload.get("data") or []:
        post_id = str(item.get("id") or "").strip()
        if not post_id:
            continue
        text = str(item.get("message") or item.get("story") or "").strip()
        url = str(item.get("permalink_url") or f"https://www.facebook.com/{post_id}")
        img = item.get("full_picture")
        img_url = str(img) if img else None
        posts.append(
            Post(
                platform=Platform.FACEBOOK,
                account=handle,
                post_id=post_id,
                url=url,
                text=text,
                author_name=f"{author_name} (@{handle})",
                published_at=parse_datetime(item.get("created_time")),
                image_url=img_url,
                media_urls=(img_url,) if img_url else (),
                source_strategy="graph_api",
            )
        )
    return posts


def parse_fb_html(
    html_text: str,
    *,
    handle: str,
    author_name: str,
) -> list[Post]:
    """Extract Facebook Page posts from JSON-LD or embedded page JSON."""
    posts: list[Post] = []
    seen_ids: set[str] = set()

    # 1. Try JSON-LD SocialMediaPosting blocks
    for raw_json in _LD_JSON_RE.findall(html_text):
        try:
            data = json.loads(raw_json.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for obj in items:
            if not isinstance(obj, dict):
                continue
            candidates = (
                obj.get("itemListElement")
                if isinstance(obj.get("itemListElement"), list)
                else [obj]
            )
            for cand in candidates:
                if not isinstance(cand, dict):
                    continue
                item = cand.get("item") if isinstance(cand.get("item"), dict) else cand
                otype = str(item.get("@type") or "")
                url = str(item.get("url") or item.get("@id") or "").strip()
                if (
                    "SocialMediaPosting" not in otype
                    and "/posts/" not in url
                    and "story_fbid=" not in url
                ):
                    continue
                post_id = str(item.get("identifier") or "").strip()
                if not post_id:
                    m = re.search(r"/posts/([A-Za-z0-9_.-]+)|story_fbid=(\d+)", url)
                    post_id = (m.group(1) or m.group(2)) if m else url
                if not post_id or post_id in seen_ids:
                    continue
                seen_ids.add(post_id)

                text = str(
                    item.get("articleBody") or item.get("headline") or item.get("description") or ""
                ).strip()
                image = item.get("image")
                if isinstance(image, list) and image:
                    image = image[0]
                if isinstance(image, dict):
                    image = image.get("url")
                img_url = str(image) if image else None

                posts.append(
                    Post(
                        platform=Platform.FACEBOOK,
                        account=handle,
                        post_id=post_id,
                        url=url or f"https://www.facebook.com/{handle}",
                        text=text,
                        author_name=f"{author_name} (@{handle})",
                        published_at=parse_datetime(item.get("datePublished")),
                        image_url=img_url,
                        media_urls=(img_url,) if img_url else (),
                        source_strategy="html",
                    )
                )

    if not posts:
        raise ValueError(
            "No Facebook posts found in HTML response (configure FB_RSS_URL or FB_ACCESS_TOKEN)"
        )
    return posts


class FacebookFetcher(BaseFetcher):
    """Fetches recent posts from a public Facebook Page."""

    default_strategies = ("rss", "graph_api", "html")

    def get_strategy_handlers(self) -> dict[str, Callable[[AccountConfig], list[Post] | None]]:
        return {
            "rss": self._fetch_from_rss,
            "graph_api": self._fetch_graph_api,
            "html": self._fetch_html,
        }

    def _fetch_graph_api(self, account: AccountConfig) -> list[Post] | None:
        token = self.config.fb_access_token
        if not token:
            return None
        base = (account.api_base_url or "https://graph.facebook.com").rstrip("/")
        params = urllib.parse.urlencode(
            {
                "fields": "id,message,story,created_time,permalink_url,full_picture",
                "limit": "10",
                "access_token": token,
            }
        )
        url = f"{base}/v21.0/{urllib.parse.quote(account.handle)}/posts?{params}"
        payload = self.http.get(url, headers={"Accept": "application/json"}).json()
        return parse_fb_graph_api(payload, handle=account.handle, author_name=account.name)

    def _fetch_html(self, account: AccountConfig) -> list[Post]:
        base = (account.web_base_url or "https://www.facebook.com").rstrip("/")
        url = f"{base}/{urllib.parse.quote(account.handle)}"
        resp = self.http.get(url, headers={"Accept": "text/html,application/xhtml+xml"})
        return parse_fb_html(resp.text, handle=account.handle, author_name=account.name)
