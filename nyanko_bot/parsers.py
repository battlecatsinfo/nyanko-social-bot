"""Shared RSS/Atom XML parser, HTML cleaner, and datetime utilities."""

from __future__ import annotations

import hashlib
import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from .models import Platform, Post

_IMG_SRC_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)


class _TextExtractor(HTMLParser):
    """Converts HTML fragments to clean plain text while keeping line breaks."""

    BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "br":
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self.BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()


def html_to_text(raw_html: str) -> str:
    """Strip HTML tags and normalize whitespace."""
    if not raw_html:
        return ""
    parser = _TextExtractor()
    parser.feed(raw_html)
    parser.close()
    return parser.get_text()


def extract_images_from_html(raw_html: str) -> list[str]:
    """Extract image URLs from HTML <img> tags."""
    if not raw_html:
        return []
    urls: list[str] = []
    for match in _IMG_SRC_RE.findall(raw_html):
        url = html.unescape(match).strip()
        if url.startswith(("http://", "https://")) and url not in urls:
            urls.append(url)
    return urls


def parse_datetime(value: str | int | float | None) -> datetime | None:
    """Parse common RSS, Atom, ISO-8601, Twitter, or Unix timestamp values into UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)

    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return datetime.fromtimestamp(float(text), tz=timezone.utc)

    # ISO-8601
    iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(iso_candidate)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    # RFC 2822 (RSS pubDate)
    try:
        dt = parsedate_to_datetime(text)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        pass

    # Twitter syndication format: "Mon Dec 21 06:00:00 +0000 2026"
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue

    return None


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _child_text(elem: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for child in elem:
        if _local_name(child.tag) in wanted and child.text:
            return child.text.strip()
    return ""


def _stable_id(raw_id: str, url: str, text: str) -> str:
    """Derive a clean, stable post ID from guid/link/content."""
    candidate = raw_id.strip() or url.strip()
    if candidate:
        # Extract numeric tweet/post ID if present in URL
        for pattern in (
            r"/status/(\d+)",
            r"/p/([A-Za-z0-9_-]+)",
            r"/reel/([A-Za-z0-9_-]+)",
            r"/posts/([A-Za-z0-9_.-]+)",
            r"story_fbid=(\d+)",
        ):
            m = re.search(pattern, candidate)
            if m:
                return m.group(1)
        if len(candidate) <= 128 and " " not in candidate:
            return candidate
    digest = hashlib.sha256(f"{candidate}|{text[:200]}".encode()).hexdigest()[:24]
    return digest


def parse_rss_or_atom(
    xml_text: str,
    *,
    platform: Platform,
    account: str,
    author_name: str,
    source_strategy: str = "rss",
) -> list[Post]:
    """Parse an RSS 2.0 or Atom XML feed into normalized Post objects."""
    if not xml_text or not xml_text.strip():
        return []

    root = ET.fromstring(xml_text.strip())
    root_name = _local_name(root.tag)
    posts: list[Post] = []

    if root_name == "rss" or root_name == "rdf":
        channel = next((c for c in root if _local_name(c.tag) == "channel"), root)
        items = [c for c in channel if _local_name(c.tag) == "item"]
        for item in items:
            guid = _child_text(item, "guid")
            link = _child_text(item, "link")
            title = _child_text(item, "title")
            desc = _child_text(item, "encoded", "description")
            pub = _child_text(item, "pubdate", "date", "published")

            media_urls: list[str] = []
            for child in item:
                lname = _local_name(child.tag)
                if lname in ("enclosure", "content", "thumbnail"):
                    url_attr = child.attrib.get("url")
                    media_type = child.attrib.get("type", "")
                    if url_attr and (
                        not media_type or media_type.startswith("image/") or lname == "thumbnail"
                    ):
                        if url_attr not in media_urls:
                            media_urls.append(url_attr)

            for img in extract_images_from_html(desc):
                if img not in media_urls:
                    media_urls.append(img)

            text = html_to_text(desc) or html_to_text(title)
            post_id = _stable_id(guid, link, text)
            posts.append(
                Post(
                    platform=platform,
                    account=account,
                    post_id=post_id,
                    url=link or guid,
                    text=text,
                    author_name=author_name,
                    published_at=parse_datetime(pub),
                    image_url=media_urls[0] if media_urls else None,
                    media_urls=tuple(media_urls),
                    source_strategy=source_strategy,
                )
            )
    elif root_name == "feed":
        entries = [c for c in root if _local_name(c.tag) == "entry"]
        for entry in entries:
            entry_id = _child_text(entry, "id")
            title = _child_text(entry, "title")
            content = _child_text(entry, "content", "summary")
            pub = _child_text(entry, "published", "updated")

            link = ""
            media_urls = []
            for child in entry:
                lname = _local_name(child.tag)
                if lname == "link":
                    href = child.attrib.get("href", "")
                    rel = child.attrib.get("rel", "alternate")
                    ltype = child.attrib.get("type", "")
                    if rel == "enclosure" and href and ltype.startswith("image/"):
                        if href not in media_urls:
                            media_urls.append(href)
                    elif rel in ("alternate", "") and href and not link:
                        link = href
                elif lname in ("content", "thumbnail") and child.attrib.get("url"):
                    u = child.attrib["url"]
                    if u not in media_urls:
                        media_urls.append(u)

            for img in extract_images_from_html(content):
                if img not in media_urls:
                    media_urls.append(img)

            text = html_to_text(content) or html_to_text(title)
            post_id = _stable_id(entry_id, link, text)
            posts.append(
                Post(
                    platform=platform,
                    account=account,
                    post_id=post_id,
                    url=link or entry_id,
                    text=text,
                    author_name=author_name,
                    published_at=parse_datetime(pub),
                    image_url=media_urls[0] if media_urls else None,
                    media_urls=tuple(media_urls),
                    source_strategy=source_strategy,
                )
            )

    return posts
