"""Instagram fetcher supporting RSS, web_profile_info JSON, and HTML fallback."""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Callable
from typing import Any

from ..models import AccountConfig, Platform, Post
from ..parsers import parse_datetime
from .base import BaseFetcher

IG_WEB_APP_ID = "936619743392459"
_LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)


def parse_ig_web_profile_info(
    payload: dict[str, Any],
    *,
    handle: str,
    author_name: str,
) -> list[Post]:
    """Parse posts from Instagram /api/v1/users/web_profile_info/ JSON response."""
    user = (payload.get("data") or {}).get("user") or {}
    if not user:
        raise ValueError("Instagram web_profile_info response missing data.user")

    full_name = str(user.get("full_name") or author_name)
    username = str(user.get("username") or handle)
    edges = (user.get("edge_owner_to_timeline_media") or {}).get("edges") or []

    posts: list[Post] = []
    for edge in edges:
        node = edge.get("node") or {}
        shortcode = str(node.get("shortcode") or "").strip()
        post_id = shortcode or str(node.get("id") or "").strip()
        if not post_id:
            continue

        caption_edges = (node.get("edge_media_to_caption") or {}).get("edges") or []
        caption = ""
        if caption_edges:
            caption = str((caption_edges[0].get("node") or {}).get("text") or "").strip()

        is_video = bool(node.get("is_video"))
        path_kind = "reel" if is_video and node.get("product_type") == "clips" else "p"
        post_url = (
            f"https://www.instagram.com/{path_kind}/{shortcode}/"
            if shortcode
            else f"https://www.instagram.com/{username}/"
        )

        media_urls: list[str] = []
        display_url = node.get("display_url") or node.get("thumbnail_src")
        if display_url:
            media_urls.append(str(display_url))

        sidecar = (node.get("edge_sidecar_to_children") or {}).get("edges") or []
        for child in sidecar:
            c_url = (child.get("node") or {}).get("display_url")
            if c_url and c_url not in media_urls:
                media_urls.append(str(c_url))

        posts.append(
            Post(
                platform=Platform.INSTAGRAM,
                account=handle,
                post_id=post_id,
                url=post_url,
                text=caption,
                author_name=f"{full_name} (@{username})",
                published_at=parse_datetime(node.get("taken_at_timestamp")),
                image_url=media_urls[0] if media_urls else None,
                media_urls=tuple(media_urls),
                source_strategy="web_profile_info",
            )
        )
    return posts


def parse_ig_html(
    html_text: str,
    *,
    handle: str,
    author_name: str,
) -> list[Post]:
    """Extract Instagram posts from embedded JSON-LD in public profile HTML."""
    posts: list[Post] = []
    for raw_json in _LD_JSON_RE.findall(html_text):
        try:
            data = json.loads(raw_json.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else [data]
        for obj in items:
            if not isinstance(obj, dict):
                continue
            # Support ItemList or SocialMediaPosting/ImageObject structures
            candidates = (
                obj.get("itemListElement")
                if isinstance(obj.get("itemListElement"), list)
                else [obj]
            )
            for cand in candidates:
                if not isinstance(cand, dict):
                    continue
                item = cand.get("item") if isinstance(cand.get("item"), dict) else cand
                url = str(item.get("url") or item.get("@id") or "").strip()
                m = re.search(r"/(?:p|reel)/([A-Za-z0-9_-]+)", url)
                if not m:
                    continue
                shortcode = m.group(1)
                text = str(
                    item.get("caption") or item.get("description") or item.get("name") or ""
                ).strip()
                image = item.get("image")
                if isinstance(image, list) and image:
                    image = image[0]
                if isinstance(image, dict):
                    image = image.get("url")
                img_url = str(image) if image else None
                posts.append(
                    Post(
                        platform=Platform.INSTAGRAM,
                        account=handle,
                        post_id=shortcode,
                        url=url,
                        text=text,
                        author_name=f"{author_name} (@{handle})",
                        published_at=parse_datetime(
                            item.get("datePublished") or item.get("uploadDate")
                        ),
                        image_url=img_url,
                        media_urls=(img_url,) if img_url else (),
                        source_strategy="html",
                    )
                )
    if not posts:
        raise ValueError("No Instagram posts found in HTML response (login wall or changed markup)")
    return posts


class InstagramFetcher(BaseFetcher):
    """Fetches recent posts from a public Instagram account."""

    default_strategies = ("rss", "web_profile_info", "html")

    def get_strategy_handlers(self) -> dict[str, Callable[[AccountConfig], list[Post] | None]]:
        return {
            "rss": self._fetch_from_rss,
            "web_profile_info": self._fetch_web_profile_info,
            "html": self._fetch_html,
        }

    def _fetch_web_profile_info(self, account: AccountConfig) -> list[Post]:
        base = (account.api_base_url or "https://www.instagram.com").rstrip("/")
        url = f"{base}/api/v1/users/web_profile_info/?username={urllib.parse.quote(account.handle)}"
        headers = {
            "Accept": "application/json",
            "x-ig-app-id": IG_WEB_APP_ID,
            "Referer": f"https://www.instagram.com/{account.handle}/",
        }
        if self.config.ig_session_id:
            headers["Cookie"] = f"sessionid={self.config.ig_session_id}"
        payload = self.http.get(url, headers=headers).json()
        return parse_ig_web_profile_info(payload, handle=account.handle, author_name=account.name)

    def _fetch_html(self, account: AccountConfig) -> list[Post]:
        base = (account.web_base_url or "https://www.instagram.com").rstrip("/")
        url = f"{base}/{urllib.parse.quote(account.handle)}/"
        headers = {"Accept": "text/html,application/xhtml+xml"}
        if self.config.ig_session_id:
            headers["Cookie"] = f"sessionid={self.config.ig_session_id}"
        resp = self.http.get(url, headers=headers)
        return parse_ig_html(resp.text, handle=account.handle, author_name=account.name)
