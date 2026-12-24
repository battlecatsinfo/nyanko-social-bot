"""End-to-end integration tests against the local mock HTTP server."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nyanko_bot.__main__ import main as cli_main
from nyanko_bot.config import BotConfig
from nyanko_bot.discord_client import DiscordPublisher, build_post_payload
from nyanko_bot.http_client import HttpClient
from nyanko_bot.models import AccountConfig, Platform
from nyanko_bot.runner import SocialBotRunner
from tests.mock_server import MockSocialServer, MockSocialState


class TestEndToEnd(unittest.TestCase):
    def _build_config(self, base_url: str, db_path: str) -> BotConfig:
        return BotConfig(
            discord_bot_token="test-discord-bot-token",
            discord_channel_id="999000111",
            discord_api_base=f"{base_url}/api/v10",
            state_db_path=db_path,
            seed_on_first_run=True,
            max_posts_per_cycle=5,
            http_timeout=5.0,
            http_max_retries=2,
            x_bearer_token="test-x-token",
            fb_access_token="test-fb-token",
            accounts=[
                AccountConfig(
                    name="貓咪大戰爭 日文版 X",
                    platform=Platform.X,
                    handle="PONOS_GAME",
                    rss_urls=[f"{base_url}/rss/x/PONOS_GAME"],
                    strategies=["rss", "api_v2", "syndication"],
                    api_base_url=base_url,
                    web_base_url=base_url,
                ),
                AccountConfig(
                    name="貓咪大戰爭 繁體中文版 Instagram",
                    platform=Platform.INSTAGRAM,
                    handle="insta_nyanko_zh",
                    channel_id="999000222",  # Per-platform channel override test
                    rss_urls=[f"{base_url}/rss/ig/insta_nyanko_zh"],
                    strategies=["rss", "web_profile_info", "html"],
                    api_base_url=base_url,
                    web_base_url=base_url,
                ),
                AccountConfig(
                    name="貓咪大戰爭 繁體中文版 Facebook",
                    platform=Platform.FACEBOOK,
                    handle="NyankoTW",
                    webhook_url=f"{base_url}/api/webhooks/12345/secret-token",  # Webhook override test
                    rss_urls=[f"{base_url}/rss/fb/NyankoTW"],
                    strategies=["rss", "graph_api", "html"],
                    api_base_url=base_url,
                    web_base_url=base_url,
                ),
            ],
        )

    def test_full_lifecycle_seed_then_publish_new_posts(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_config(srv.base_url, str(Path(tmp) / "state.db"))
            runner = SocialBotRunner(cfg)
            try:
                # 1) First run seeds all 3 accounts without spamming Discord
                r1 = runner.run_once()
                self.assertTrue(r1.all_ok)
                self.assertEqual(r1.total_published, 0)
                self.assertEqual(len(state.discord_messages), 0)
                self.assertEqual(runner.store.count_seen(), 6)

                # 2) Second run with no new posts -> still 0 messages
                r2 = runner.run_once()
                self.assertTrue(r2.all_ok)
                self.assertEqual(r2.total_published, 0)
                self.assertEqual(len(state.discord_messages), 0)

                # 3) Inject 1 new post on each of the 3 platforms
                state.x_posts.insert(
                    0,
                    {
                        "id": "1900000000000000003",
                        "text": "【速報】新しいコラボイベント決定！",
                        "created_at": "Mon Dec 21 07:00:00 +0000 2026",
                        "iso": "2026-12-21T07:00:00Z",
                        "rfc2822": "Mon, 21 Dec 2026 07:00:00 GMT",
                        "image": "https://pbs.twimg.com/media/nyanko_jp_3.jpg",
                    },
                )
                state.ig_posts.insert(
                    0,
                    {
                        "shortcode": "C_nyanko_zh_03",
                        "caption": "【最新】貓咪大戰爭繁中版抽獎活動開始！",
                        "timestamp": 1797836400,
                        "iso": "2026-12-21T07:00:00Z",
                        "image": "https://cdn.example.com/ig/nyanko_zh_03.jpg",
                    },
                )
                state.fb_posts.insert(
                    0,
                    {
                        "id": "100064000_999003",
                        "message": "《貓咪大戰爭》FB 粉絲團抽獎活動現正進行中！",
                        "iso": "2026-12-21T07:00:00+0000",
                        "rfc2822": "Mon, 21 Dec 2026 07:00:00 GMT",
                        "url": "https://www.facebook.com/NyankoTW/posts/pfbid03nyanko",
                        "image": "https://cdn.example.com/fb/nyanko_tw_03.jpg",
                    },
                )

                r3 = runner.run_once()
                self.assertTrue(r3.all_ok)
                self.assertEqual(r3.total_published, 3)
                self.assertEqual(len(state.discord_messages), 3)

                # Verify routing: X -> default Bot channel, IG -> override Bot channel, FB -> Webhook
                x_msg, ig_msg, fb_msg = state.discord_messages
                self.assertEqual(x_msg["mode"], "bot_api")
                self.assertEqual(x_msg["channel_id"], "999000111")
                self.assertTrue(str(x_msg["user_agent"]).startswith("DiscordBot ("))
                self.assertIn("1900000000000000003", x_msg["payload"]["content"])
                self.assertNotIn("author", x_msg["payload"]["embeds"][0])
                self.assertEqual(x_msg["payload"]["embeds"][0]["title"], "@PONOS_GAME 新貼文！")
                self.assertEqual(
                    x_msg["payload"]["embeds"][0]["image"]["url"],
                    "https://pbs.twimg.com/media/nyanko_jp_3.jpg",
                )

                self.assertEqual(ig_msg["mode"], "bot_api")
                self.assertEqual(ig_msg["channel_id"], "999000222")
                self.assertIn("C_nyanko_zh_03", ig_msg["payload"]["content"])
                self.assertNotIn("author", ig_msg["payload"]["embeds"][0])
                self.assertEqual(
                    ig_msg["payload"]["embeds"][0]["title"], "@insta_nyanko_zh 新貼文！"
                )

                self.assertEqual(fb_msg["mode"], "webhook")
                self.assertIn("pfbid03nyanko", fb_msg["payload"]["content"])
                self.assertNotIn("author", fb_msg["payload"]["embeds"][0])
                self.assertEqual(fb_msg["payload"]["embeds"][0]["title"], "@NyankoTW 新貼文！")

                # 4) Fourth run -> deduplicated, 0 new messages
                r4 = runner.run_once()
                self.assertEqual(r4.total_published, 0)
                self.assertEqual(len(state.discord_messages), 3)
            finally:
                runner.close()

    def test_strategy_fallbacks_when_rss_fails(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        # Simulate RSS outage on all 3 platforms, plus X API v2 outage -> X must fall back to syndication!
        state.fail_routes = {
            "/rss/x/PONOS_GAME": 500,
            "/2/users/by/username/PONOS_GAME": 429,
            "/rss/ig/insta_nyanko_zh": 503,
            "/rss/fb/NyankoTW": 502,
        }
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_config(srv.base_url, str(Path(tmp) / "state.db"))
            cfg.http_max_retries = 0  # Fast fallback test
            runner = SocialBotRunner(cfg)
            try:
                results = runner.check_all()
                by_platform = {r.account.platform: r for r in results}

                self.assertTrue(by_platform[Platform.X].ok)
                self.assertEqual(by_platform[Platform.X].strategy_used, "syndication")
                self.assertEqual(len(by_platform[Platform.X].posts), 2)

                self.assertTrue(by_platform[Platform.INSTAGRAM].ok)
                self.assertEqual(by_platform[Platform.INSTAGRAM].strategy_used, "web_profile_info")
                self.assertEqual(len(by_platform[Platform.INSTAGRAM].posts), 2)

                self.assertTrue(by_platform[Platform.FACEBOOK].ok)
                self.assertEqual(by_platform[Platform.FACEBOOK].strategy_used, "graph_api")
                self.assertEqual(len(by_platform[Platform.FACEBOOK].posts), 2)
            finally:
                runner.close()

    def test_discord_429_rate_limit_retry_and_embed_truncation(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        state.discord_429_remaining = 1  # First Discord request returns 429 Retry-After: 0.05
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_config(srv.base_url, str(Path(tmp) / "state.db"))
            http = HttpClient(timeout=5.0, max_retries=2, backoff_seconds=0.05)
            pub = DiscordPublisher(http, cfg)
            resp = pub.send_test_message()
            self.assertEqual(resp["channel_id"], "999000111")
            self.assertEqual(len(state.discord_messages), 1)
            self.assertEqual(state.discord_429_remaining, 0)

            # Verify long post text is cleanly truncated for Discord embed limits
            from nyanko_bot.models import Post

            long_post = Post(
                platform=Platform.X,
                account="PONOS_GAME",
                post_id="long1",
                url="https://x.com/PONOS_GAME/status/long1",
                text="貓" * 5000,
                author_name="PONOS",
            )
            payload = build_post_payload(long_post, cfg.accounts[0])
            self.assertLessEqual(len(payload["embeds"][0]["description"]), 3900)
            self.assertTrue(payload["embeds"][0]["description"].endswith("…"))

    def test_partial_failure_isolation(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        # Break every Facebook route; X and IG should still succeed!
        state.fail_routes = {
            "/rss/fb/NyankoTW": 500,
            "/v21.0/NyankoTW/posts": 500,
            "/NyankoTW": 500,
        }
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_config(srv.base_url, str(Path(tmp) / "state.db"))
            cfg.seed_on_first_run = False
            cfg.http_max_retries = 0
            runner = SocialBotRunner(cfg)
            try:
                report = runner.run_once()
                self.assertFalse(report.all_ok)
                # X (2 posts) + IG (2 posts) = 4 published despite FB failing
                self.assertEqual(report.total_published, 4)
                fb_state = runner.store.get_account_state("facebook", "NyankoTW")
                assert fb_state is not None
                self.assertIsNotNone(fb_state["last_error"])
                self.assertNotIn("test-fb-token", str(fb_state["last_error"]))
                self.assertIn("access_token=***", str(fb_state["last_error"]))
            finally:
                runner.close()

    def test_cli_check_and_test_discord(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "test.env"
            env_path.write_text(
                "\n".join(
                    [
                        "DISCORD_BOT_TOKEN=test-discord-bot-token",
                        "DISCORD_CHANNEL_ID=999000111",
                        f"DISCORD_API_BASE={srv.base_url}/api/v10",
                        f"STATE_DB_PATH={Path(tmp) / 'cli.db'}",
                        f"X_RSS_URL={srv.base_url}/rss/x/PONOS_GAME",
                        f"IG_RSS_URL={srv.base_url}/rss/ig/insta_nyanko_zh",
                        f"FB_RSS_URL={srv.base_url}/rss/fb/NyankoTW",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("DISCORD_", "X_", "IG_", "FB_", "STATE_DB_PATH"))
            }
            with mock.patch.dict(os.environ, clean_env, clear=True):
                rc_check = cli_main(["--env", str(env_path), "--check", "--json"])
                self.assertEqual(rc_check, 0)

                rc_discord = cli_main(["--env", str(env_path), "--test-discord"])
                self.assertEqual(rc_discord, 0)
                self.assertEqual(len(state.discord_messages), 1)

    def test_cli_test_discord_prints_http_error_body(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        state.discord_fail_status = 403
        state.discord_fail_body = {"message": "Missing Permissions", "code": 50013}
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "test.env"
            env_path.write_text(
                "\n".join(
                    [
                        "DISCORD_BOT_TOKEN=test-discord-bot-token",
                        "DISCORD_CHANNEL_ID=999000111",
                        f"DISCORD_API_BASE={srv.base_url}/api/v10",
                        f"STATE_DB_PATH={Path(tmp) / 'cli.db'}",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("DISCORD_", "X_", "IG_", "FB_", "STATE_DB_PATH"))
            }
            stderr_buf = io.StringIO()
            with mock.patch.dict(os.environ, clean_env, clear=True):
                with contextlib.redirect_stderr(stderr_buf):
                    rc = cli_main(["--env", str(env_path), "--test-discord"])
            self.assertEqual(rc, 1)
            err_text = stderr_buf.getvalue()
            self.assertIn("HTTP 403", err_text)
            self.assertIn("50013", err_text)
            self.assertIn("Missing Permissions", err_text)

    def test_per_platform_channel_ids_without_global_channel_id(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "split_channels.env"
            env_path.write_text(
                "\n".join(
                    [
                        "DISCORD_BOT_TOKEN=test-discord-bot-token",
                        "DISCORD_CHANNEL_ID_X=111000001",
                        "DISCORD_CHANNEL_ID_IG=222000002",
                        "DISCORD_CHANNEL_ID_FB=333000003",
                        f"DISCORD_API_BASE={srv.base_url}/api/v10",
                        f"STATE_DB_PATH={Path(tmp) / 'split.db'}",
                        "SEED_ON_FIRST_RUN=false",
                        f"X_RSS_URL={srv.base_url}/rss/x/PONOS_GAME",
                        f"IG_RSS_URL={srv.base_url}/rss/ig/insta_nyanko_zh",
                        f"FB_RSS_URL={srv.base_url}/rss/fb/NyankoTW",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(
                    ("DISCORD_", "X_", "IG_", "FB_", "STATE_DB_PATH", "SEED_ON_FIRST_RUN")
                )
            }
            with mock.patch.dict(os.environ, clean_env, clear=True):
                rc_test = cli_main(["--env", str(env_path), "--test-discord"])
                self.assertEqual(rc_test, 0)
                self.assertEqual(
                    [m["channel_id"] for m in state.discord_messages],
                    ["111000001", "222000002", "333000003"],
                )
                self.assertIn(
                    "PONOS_GAME", state.discord_messages[0]["payload"]["embeds"][0]["description"]
                )
                self.assertIn(
                    "insta_nyanko_zh",
                    state.discord_messages[1]["payload"]["embeds"][0]["description"],
                )
                self.assertIn(
                    "NyankoTW", state.discord_messages[2]["payload"]["embeds"][0]["description"]
                )

                state.discord_messages.clear()

                rc_once = cli_main(["--env", str(env_path), "--once"])
                self.assertEqual(rc_once, 0)
                by_channel: dict[str, list[str]] = {}
                for msg in state.discord_messages:
                    by_channel.setdefault(msg["channel_id"], []).append(
                        msg["payload"]["embeds"][0]["title"]
                    )
                self.assertEqual(by_channel["111000001"], ["@PONOS_GAME 新貼文！"] * 2)
                self.assertEqual(by_channel["222000002"], ["@insta_nyanko_zh 新貼文！"] * 2)
                self.assertEqual(by_channel["333000003"], ["@NyankoTW 新貼文！"] * 2)

    def test_account_channel_id_overrides_global_webhook(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_config(srv.base_url, str(Path(tmp) / "override.db"))
            cfg.discord_webhook_url = f"{srv.base_url}/api/webhooks/global/secret"
            cfg.discord_channel_id = None
            cfg.seed_on_first_run = False
            # X has explicit channel_id; IG has explicit channel_id; FB has explicit webhook_url
            cfg.accounts[0].channel_id = "111000099"
            cfg.accounts[1].channel_id = None  # Falls back to global webhook
            runner = SocialBotRunner(cfg)
            try:
                report = runner.run_once()
                self.assertTrue(report.all_ok)
                x_msgs = [
                    m
                    for m in state.discord_messages
                    if "PONOS_GAME" in m["payload"]["embeds"][0]["title"]
                ]
                ig_msgs = [
                    m
                    for m in state.discord_messages
                    if "insta_nyanko_zh" in m["payload"]["embeds"][0]["title"]
                ]
                self.assertEqual(len(x_msgs), 2)
                self.assertTrue(
                    all(m["mode"] == "bot_api" and m["channel_id"] == "111000099" for m in x_msgs)
                )
                self.assertEqual(len(ig_msgs), 2)
                self.assertTrue(all(m["mode"] == "webhook" for m in ig_msgs))
            finally:
                runner.close()

    def test_cli_test_discord_reports_missing_channel_for_unconfigured_platform(self) -> None:
        state = MockSocialState.with_nyanko_samples()
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "partial.env"
            env_path.write_text(
                "\n".join(
                    [
                        "DISCORD_BOT_TOKEN=test-discord-bot-token",
                        "DISCORD_CHANNEL_ID_X=111000001",
                        "DISCORD_CHANNEL_ID_IG=222000002",
                        f"DISCORD_API_BASE={srv.base_url}/api/v10",
                        f"STATE_DB_PATH={Path(tmp) / 'partial.db'}",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            clean_env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(("DISCORD_", "X_", "IG_", "FB_", "STATE_DB_PATH"))
            }
            stderr_buf = io.StringIO()
            with mock.patch.dict(os.environ, clean_env, clear=True):
                with contextlib.redirect_stderr(stderr_buf):
                    rc = cli_main(["--env", str(env_path), "--test-discord"])
            self.assertEqual(rc, 1)
            self.assertEqual(
                [m["channel_id"] for m in state.discord_messages],
                ["111000001", "222000002"],
            )
            self.assertIn("DISCORD_CHANNEL_ID_FB", stderr_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
