"""Unit tests for RSS/Atom, X, Instagram, and Facebook parsers and SQLite storage."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from nyanko_bot.fetchers.fb_fetcher import parse_fb_graph_api, parse_fb_html
from nyanko_bot.fetchers.ig_fetcher import parse_ig_html, parse_ig_web_profile_info
from nyanko_bot.fetchers.x_fetcher import parse_x_api_v2_response, parse_x_syndication_html
from nyanko_bot.models import Platform, Post
from nyanko_bot.parsers import html_to_text, parse_datetime, parse_rss_or_atom
from nyanko_bot.storage import StateStore


class TestParsers(unittest.TestCase):
    def test_html_to_text_preserves_breaks_and_unescapes(self) -> None:
        raw = "<p>貓咪大戰爭 &amp; 活動開始！<br/>快來登入</p><p>第二段</p>"
        self.assertEqual(html_to_text(raw), "貓咪大戰爭 & 活動開始！\n快來登入\n第二段")

    def test_parse_datetime_formats(self) -> None:
        dt_iso = parse_datetime("2026-12-21T06:00:00Z")
        dt_rfc = parse_datetime("Mon, 21 Dec 2026 06:00:00 GMT")
        dt_tw = parse_datetime("Mon Dec 21 06:00:00 +0000 2026")
        dt_ts = parse_datetime(1797832800)
        expected = datetime(2026, 12, 21, 6, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(dt_iso, expected)
        self.assertEqual(dt_rfc, expected)
        self.assertEqual(dt_tw, expected)
        self.assertEqual(dt_ts, expected)

    def test_parse_rss_and_atom(self) -> None:
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
          <channel>
            <item>
              <guid>https://x.com/PONOS_GAME/status/123456789</guid>
              <link>https://x.com/PONOS_GAME/status/123456789</link>
              <pubDate>Mon, 21 Dec 2026 06:00:00 GMT</pubDate>
              <description><![CDATA[<p>新活動登場！</p><img src="https://img.example.com/a.jpg"/>]]></description>
            </item>
          </channel>
        </rss>"""
        posts = parse_rss_or_atom(
            rss, platform=Platform.X, account="PONOS_GAME", author_name="貓咪日版"
        )
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0].post_id, "123456789")
        self.assertEqual(posts[0].text, "新活動登場！")
        self.assertEqual(posts[0].image_url, "https://img.example.com/a.jpg")

    def test_parse_x_syndication_and_api_v2(self) -> None:
        html = """<script id="__NEXT_DATA__" type="application/json">{
            "props":{"pageProps":{"timeline":{"entries":[{
                "type":"tweet",
                "content":{"tweet":{
                    "id_str":"998877",
                    "full_text":"にゃんこテスト",
                    "created_at":"Mon Dec 21 06:00:00 +0000 2026",
                    "user":{"name":"PONOS","screen_name":"PONOS_GAME"},
                    "extended_entities":{"media":[{"media_url_https":"https://pbs.twimg.com/1.jpg"}]}
                }}
            }]}}}
        }</script>"""
        posts = parse_x_syndication_html(html, handle="PONOS_GAME", author_name="貓咪日版")
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0].post_id, "998877")
        self.assertEqual(posts[0].image_url, "https://pbs.twimg.com/1.jpg")

        v2 = parse_x_api_v2_response(
            {
                "data": [
                    {
                        "id": "555",
                        "text": "v2 tweet",
                        "created_at": "2026-12-21T06:00:00Z",
                        "attachments": {"media_keys": ["m1"]},
                    }
                ],
                "includes": {"media": [{"media_key": "m1", "url": "https://pbs.twimg.com/v2.jpg"}]},
            },
            handle="PONOS_GAME",
            author_name="貓咪日版",
        )
        self.assertEqual(v2[0].post_id, "555")
        self.assertEqual(v2[0].image_url, "https://pbs.twimg.com/v2.jpg")

    def test_parse_ig_and_fb(self) -> None:
        ig_posts = parse_ig_web_profile_info(
            {
                "data": {
                    "user": {
                        "username": "insta_nyanko_zh",
                        "full_name": "貓咪IG",
                        "edge_owner_to_timeline_media": {
                            "edges": [
                                {
                                    "node": {
                                        "shortcode": "ABC123",
                                        "taken_at_timestamp": 1797832800,
                                        "display_url": "https://ig.example.com/1.jpg",
                                        "edge_media_to_caption": {
                                            "edges": [{"node": {"text": "IG貼文"}}]
                                        },
                                    }
                                }
                            ]
                        },
                    }
                }
            },
            handle="insta_nyanko_zh",
            author_name="貓咪IG",
        )
        self.assertEqual(ig_posts[0].post_id, "ABC123")
        self.assertEqual(ig_posts[0].url, "https://www.instagram.com/p/ABC123/")

        ig_html = '<script type="application/ld+json">{"@type":"ImageObject","url":"https://www.instagram.com/reel/REEL99/","caption":"Reels測試"}</script>'
        self.assertEqual(
            parse_ig_html(ig_html, handle="insta_nyanko_zh", author_name="貓咪IG")[0].post_id,
            "REEL99",
        )

        fb_posts = parse_fb_graph_api(
            {
                "data": [
                    {
                        "id": "1_2",
                        "message": "FB活動",
                        "permalink_url": "https://www.facebook.com/NyankoTW/posts/123",
                        "full_picture": "https://fb.example.com/1.jpg",
                    }
                ]
            },
            handle="NyankoTW",
            author_name="貓咪FB",
        )
        self.assertEqual(fb_posts[0].post_id, "1_2")

        fb_html = '<script type="application/ld+json">{"@type":"SocialMediaPosting","identifier":"fb99","url":"https://www.facebook.com/NyankoTW/posts/fb99","articleBody":"FB HTML測試"}</script>'
        self.assertEqual(
            parse_fb_html(fb_html, handle="NyankoTW", author_name="貓咪FB")[0].post_id, "fb99"
        )


class TestStateStore(unittest.TestCase):
    def test_deduplication_and_account_state(self) -> None:
        with StateStore(":memory:") as store:
            p1 = Post(
                Platform.X,
                "PONOS_GAME",
                "100",
                "https://x.com/PONOS_GAME/status/100",
                "hello",
                "PONOS",
            )
            p2 = Post(
                Platform.X,
                "PONOS_GAME",
                "101",
                "https://x.com/PONOS_GAME/status/101",
                "world",
                "PONOS",
            )

            self.assertFalse(store.is_account_initialized("x", "PONOS_GAME"))
            self.assertEqual(len(store.filter_new_posts([p1, p2])), 2)

            store.mark_seen(p1)
            self.assertTrue(store.is_seen(p1))
            self.assertFalse(store.is_seen(p2))
            self.assertEqual([p.post_id for p in store.filter_new_posts([p1, p2])], ["101"])

            store.record_fetch_success("x", "PONOS_GAME", "rss")
            self.assertTrue(store.is_account_initialized("x", "PONOS_GAME"))
            state = store.get_account_state("x", "PONOS_GAME")
            assert state is not None
            self.assertEqual(state["last_strategy"], "rss")
            self.assertIsNone(state["last_error"])


if __name__ == "__main__":
    unittest.main()
