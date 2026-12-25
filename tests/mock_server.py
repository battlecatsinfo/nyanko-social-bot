"""Realistic local mock HTTP server for X, Instagram, Facebook, RSS, and Discord."""

from __future__ import annotations

import json
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class MockSocialState:
    """Mutable state controlling what the mock server serves and records."""

    x_posts: list[dict[str, Any]] = field(default_factory=list)
    ig_posts: list[dict[str, Any]] = field(default_factory=list)
    fb_posts: list[dict[str, Any]] = field(default_factory=list)
    app_store_apps: dict[str, dict[str, Any]] = field(default_factory=dict)

    fail_routes: dict[str, int] = field(default_factory=dict)
    discord_429_remaining: int = 0
    discord_fail_status: int | None = None
    discord_fail_body: dict[str, Any] | None = None
    discord_messages: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def with_nyanko_samples(cls) -> MockSocialState:
        return cls(
            x_posts=[
                {
                    "id": "1900000000000000002",
                    "text": "【にゃんこ大戦争】期間限定レアガチャ「超ネコ祭」開催中！ #にゃんこ大戦争",
                    "created_at": "Mon Dec 21 06:00:00 +0000 2026",
                    "iso": "2026-12-21T06:00:00Z",
                    "rfc2822": "Mon, 21 Dec 2026 06:00:00 GMT",
                    "image": "https://pbs.twimg.com/media/nyanko_jp_2.jpg",
                },
                {
                    "id": "1900000000000000001",
                    "text": "【にゃんこ大戦争】Ver.14.0 アップデートのお知らせ！",
                    "created_at": "Sun Dec 20 09:00:00 +0000 2026",
                    "iso": "2026-12-20T09:00:00Z",
                    "rfc2822": "Sun, 20 Dec 2026 09:00:00 GMT",
                    "image": "https://pbs.twimg.com/media/nyanko_jp_1.jpg",
                },
            ],
            ig_posts=[
                {
                    "shortcode": "C_nyanko_zh_02",
                    "caption": "【貓咪大戰爭】繁體中文版限定活動開跑！快來領取貓罐頭🐾",
                    "timestamp": 1797832800,
                    "iso": "2026-12-21T06:00:00Z",
                    "image": "https://cdn.example.com/ig/nyanko_zh_02.jpg",
                },
                {
                    "shortcode": "C_nyanko_zh_01",
                    "caption": "【貓咪大戰爭】週末經驗值關卡開放中！",
                    "timestamp": 1797746400,
                    "iso": "2026-12-20T06:00:00Z",
                    "image": "https://cdn.example.com/ig/nyanko_zh_01.jpg",
                },
            ],
            fb_posts=[
                {
                    "id": "100064000_999002",
                    "message": "《貓咪大戰爭》繁中版 12 月特別登入獎勵開始啦！每天登入拿好禮！",
                    "iso": "2026-12-21T05:30:00+0000",
                    "rfc2822": "Mon, 21 Dec 2026 05:30:00 GMT",
                    "url": "https://www.facebook.com/NyankoTW/posts/pfbid02nyanko",
                    "image": "https://cdn.example.com/fb/nyanko_tw_02.jpg",
                },
                {
                    "id": "100064000_999001",
                    "message": "《貓咪大戰爭》新傳奇關卡實裝預告！",
                    "iso": "2026-12-20T05:30:00+0000",
                    "rfc2822": "Sun, 20 Dec 2026 05:30:00 GMT",
                    "url": "https://www.facebook.com/NyankoTW/posts/pfbid01nyanko",
                    "image": "https://cdn.example.com/fb/nyanko_tw_01.jpg",
                },
            ],
        )


def _build_handler(state: MockSocialState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return  # Keep test output clean

        def _send(
            self,
            status: int,
            body: bytes,
            content_type: str,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(
            self, status: int, data: Any, extra_headers: dict[str, str] | None = None
        ) -> None:
            self._send(
                status,
                json.dumps(data, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
                extra_headers,
            )

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path in state.fail_routes:
                code = state.fail_routes[path]
                self._send(code, f"Simulated failure {code}".encode(), "text/plain")
                return

            # --- X (Twitter) routes ---
            if path == "/rss/x/PONOS_GAME":
                items = []
                for p in state.x_posts:
                    items.append(
                        f"""
                        <item>
                            <title>{p["text"][:40]}</title>
                            <link>https://x.com/PONOS_GAME/status/{p["id"]}</link>
                            <guid>https://x.com/PONOS_GAME/status/{p["id"]}</guid>
                            <pubDate>{p["rfc2822"]}</pubDate>
                            <description><![CDATA[<p>{p["text"]}</p>]]></description>
                            <media:content url="{p["image"]}" type="image/jpeg" />
                        </item>
                        """
                    )
                xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">'
                    "<channel><title>PONOS_GAME</title>" + "".join(items) + "</channel></rss>"
                )
                self._send(200, xml.encode("utf-8"), "application/rss+xml; charset=utf-8")
                return

            if path == "/srv/timeline-profile/screen-name/PONOS_GAME":
                entries = [
                    {
                        "type": "tweet",
                        "content": {
                            "tweet": {
                                "id_str": p["id"],
                                "full_text": p["text"],
                                "created_at": p["created_at"],
                                "user": {
                                    "name": "にゃんこ大戦争ついったー担当",
                                    "screen_name": "PONOS_GAME",
                                },
                                "extended_entities": {"media": [{"media_url_https": p["image"]}]},
                            }
                        },
                    }
                    for p in state.x_posts
                ]
                next_data = json.dumps(
                    {"props": {"pageProps": {"timeline": {"entries": entries}}}}, ensure_ascii=False
                )
                html = f'<html><body><script id="__NEXT_DATA__" type="application/json">{next_data}</script></body></html>'
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                return

            if path == "/2/users/by/username/PONOS_GAME":
                if self.headers.get("Authorization") != "Bearer test-x-token":
                    self._send_json(401, {"title": "Unauthorized"})
                    return
                self._send_json(200, {"data": {"id": "12345678", "username": "PONOS_GAME"}})
                return

            if path == "/2/users/12345678/tweets":
                if self.headers.get("Authorization") != "Bearer test-x-token":
                    self._send_json(401, {"title": "Unauthorized"})
                    return
                data = []
                media = []
                for idx, p in enumerate(state.x_posts):
                    mkey = f"3_{idx}"
                    data.append(
                        {
                            "id": p["id"],
                            "text": p["text"],
                            "created_at": p["iso"],
                            "attachments": {"media_keys": [mkey]},
                        }
                    )
                    media.append({"media_key": mkey, "type": "photo", "url": p["image"]})
                self._send_json(200, {"data": data, "includes": {"media": media}})
                return

            # --- Instagram routes ---
            if path == "/rss/ig/insta_nyanko_zh":
                entries = []
                for p in state.ig_posts:
                    entries.append(
                        f"""
                        <entry>
                            <id>https://www.instagram.com/p/{p["shortcode"]}/</id>
                            <title>{p["caption"][:30]}</title>
                            <link rel="alternate" href="https://www.instagram.com/p/{p["shortcode"]}/" />
                            <link rel="enclosure" type="image/jpeg" href="{p["image"]}" />
                            <published>{p["iso"]}</published>
                            <content type="html"><![CDATA[<p>{p["caption"]}</p>]]></content>
                        </entry>
                        """
                    )
                atom = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<feed xmlns="http://www.w3.org/2005/Atom">'
                    "<title>insta_nyanko_zh</title>" + "".join(entries) + "</feed>"
                )
                self._send(200, atom.encode("utf-8"), "application/atom+xml; charset=utf-8")
                return

            if path == "/api/v1/users/web_profile_info/":
                if self.headers.get("x-ig-app-id") != "936619743392459":
                    self._send_json(400, {"message": "missing x-ig-app-id"})
                    return
                username = (qs.get("username") or [""])[0]
                if username != "insta_nyanko_zh":
                    self._send_json(404, {"message": "not found"})
                    return
                edges = [
                    {
                        "node": {
                            "shortcode": p["shortcode"],
                            "taken_at_timestamp": p["timestamp"],
                            "display_url": p["image"],
                            "is_video": False,
                            "edge_media_to_caption": {"edges": [{"node": {"text": p["caption"]}}]},
                        }
                    }
                    for p in state.ig_posts
                ]
                self._send_json(
                    200,
                    {
                        "data": {
                            "user": {
                                "username": "insta_nyanko_zh",
                                "full_name": "貓咪大戰爭官方IG",
                                "edge_owner_to_timeline_media": {"edges": edges},
                            }
                        }
                    },
                )
                return

            if path == "/insta_nyanko_zh/":
                ld = {
                    "@context": "https://schema.org",
                    "@type": "ItemList",
                    "itemListElement": [
                        {
                            "@type": "ListItem",
                            "item": {
                                "@type": "ImageObject",
                                "url": f"https://www.instagram.com/p/{p['shortcode']}/",
                                "caption": p["caption"],
                                "image": p["image"],
                                "datePublished": p["iso"],
                            },
                        }
                        for p in state.ig_posts
                    ],
                }
                html = f'<html><head><script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script></head></html>'
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                return

            # --- Facebook routes ---
            if path == "/rss/fb/NyankoTW":
                items = []
                for p in state.fb_posts:
                    items.append(
                        f"""
                        <item>
                            <title>{p["message"][:30]}</title>
                            <link>{p["url"]}</link>
                            <guid>{p["url"]}</guid>
                            <pubDate>{p["rfc2822"]}</pubDate>
                            <description><![CDATA[<p>{p["message"]}</p><img src="{p["image"]}" />]]></description>
                        </item>
                        """
                    )
                xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<rss version="2.0"><channel><title>NyankoTW</title>'
                    + "".join(items)
                    + "</channel></rss>"
                )
                self._send(200, xml.encode("utf-8"), "application/rss+xml; charset=utf-8")
                return

            if path == "/v21.0/NyankoTW/posts":
                if (qs.get("access_token") or [""])[0] != "test-fb-token":
                    self._send_json(401, {"error": {"message": "Invalid token"}})
                    return
                data = [
                    {
                        "id": p["id"],
                        "message": p["message"],
                        "created_time": p["iso"],
                        "permalink_url": p["url"],
                        "full_picture": p["image"],
                    }
                    for p in state.fb_posts
                ]
                self._send_json(200, {"data": data})
                return

            if path == "/NyankoTW":
                ld = [
                    {
                        "@context": "https://schema.org",
                        "@type": "SocialMediaPosting",
                        "identifier": p["id"],
                        "url": p["url"],
                        "articleBody": p["message"],
                        "image": p["image"],
                        "datePublished": p["iso"],
                    }
                    for p in state.fb_posts
                ]
                html = f'<html><head><script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script></head></html>'
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
                return

            # --- iOS App Store Lookup API ---
            if path == "/lookup":
                bundle_id = (qs.get("bundleId") or [""])[0]
                country = (qs.get("country") or ["tw"])[0].lower()
                app = state.app_store_apps.get(
                    f"{bundle_id}:{country}"
                ) or state.app_store_apps.get(bundle_id)
                if not app:
                    self._send_json(200, {"resultCount": 0, "results": []})
                    return
                self._send_json(200, {"resultCount": 1, "results": [app]})
                return

            self._send(404, b"Not Found", "text/plain")

        def do_POST(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8")) if raw else {}

            if state.discord_429_remaining > 0:
                state.discord_429_remaining -= 1
                self._send_json(
                    429,
                    {"message": "You are being rate limited.", "retry_after": 0.05},
                    extra_headers={"Retry-After": "0.05"},
                )
                return

            if state.discord_fail_status is not None:
                self._send_json(
                    state.discord_fail_status,
                    state.discord_fail_body or {"message": "Simulated Discord error"},
                )
                return

            if path.startswith("/api/v10/channels/") and path.endswith("/messages"):
                auth = self.headers.get("Authorization")
                if not auth or not auth.startswith("Bot "):
                    self._send_json(401, {"message": "401: Unauthorized"})
                    return
                channel_id = path.split("/")[4]
                record = {
                    "mode": "bot_api",
                    "channel_id": channel_id,
                    "auth": auth,
                    "user_agent": self.headers.get("User-Agent"),
                    "payload": payload,
                }
                state.discord_messages.append(record)
                self._send_json(
                    200, {"id": str(len(state.discord_messages)), "channel_id": channel_id}
                )
                return

            if path.startswith("/api/webhooks/"):
                record = {"mode": "webhook", "path": path, "payload": payload}
                state.discord_messages.append(record)
                self._send_json(200, {"id": str(len(state.discord_messages))})
                return

            self._send(404, b"Not Found", "text/plain")

    return Handler


class MockSocialServer:
    """Context manager running the mock HTTP server on an ephemeral localhost port."""

    def __init__(self, state: MockSocialState | None = None) -> None:
        self.state = state or MockSocialState.with_nyanko_samples()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _build_handler(self.state))
        self.port = self._server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> MockSocialServer:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3)

    def __enter__(self) -> MockSocialServer:
        return self.start()

    def __exit__(self, *args: object) -> None:
        self.stop()
