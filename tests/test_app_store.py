"""Unit and end-to-end offline tests for iOS App Store version update tracking."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nyanko_bot.config import BotConfig
from nyanko_bot.discord_client import build_post_payload
from nyanko_bot.fetchers.app_store_fetcher import (
    extract_release_notes_preview,
    parse_app_store_lookup,
)
from nyanko_bot.models import AccountConfig, Platform
from nyanko_bot.runner import SocialBotRunner
from tests.mock_server import MockSocialServer, MockSocialState


class TestAppStoreUnit(unittest.TestCase):
    def test_extract_release_notes_preview_combines_version_header(self) -> None:
        notes = "[16.0.1]\n■修正部分程式錯誤\n\n[16.0.0]\n■追加邀請朋友功能"
        preview = extract_release_notes_preview(notes, version="16.0.1")
        self.assertEqual(preview, "[16.0.1] ■修正部分程式錯誤")

    def test_extract_release_notes_preview_empty_fallback(self) -> None:
        self.assertEqual(
            extract_release_notes_preview("", version="16.0.1"),
            "[16.0.1] （無更新說明）",
        )

    def test_extract_release_notes_preview_truncates_long_text(self) -> None:
        notes = "[16.0.1]\n" + "A" * 300
        preview = extract_release_notes_preview(notes, version="16.0.1", max_len=50)
        self.assertLessEqual(len(preview), 50)
        self.assertTrue(preview.endswith("…"))

    def test_parse_app_store_lookup_success(self) -> None:
        payload = {
            "resultCount": 1,
            "results": [
                {
                    "trackId": 971601423,
                    "trackName": "貓咪大戰爭",
                    "version": "16.0.1",
                    "currentVersionReleaseDate": "2026-12-22T19:32:53Z",
                    "releaseNotes": "[16.0.1]\n■修正部分程式錯誤",
                    "trackViewUrl": "https://apps.apple.com/tw/app/id971601423",
                    "artworkUrl512": "https://is1-ssl.mzstatic.com/icon.png",
                }
            ],
        }
        posts = parse_app_store_lookup(
            payload,
            bundle_id="jp.co.ponos.battlecatstw",
            author_name="《貓咪大戰爭》繁體中文版",
            country="tw",
        )
        self.assertEqual(len(posts), 1)
        p = posts[0]
        self.assertEqual(p.platform, Platform.APP_STORE)
        self.assertEqual(p.post_id, "jp.co.ponos.battlecatstw:16.0.1")
        self.assertEqual(p.version, "16.0.1")
        self.assertEqual(p.published_iso(), "2026-12-22T19:32:53Z")
        self.assertEqual(p.image_url, "https://is1-ssl.mzstatic.com/icon.png")
        self.assertIn("[16.0.1]", p.text)

    def test_parse_app_store_lookup_empty_raises(self) -> None:
        with self.assertRaises(ValueError):
            parse_app_store_lookup(
                {"resultCount": 0, "results": []},
                bundle_id="jp.co.ponos.missing",
                author_name="Missing",
                country="tw",
            )

    def test_build_app_update_payload_with_role_id(self) -> None:
        acc = AccountConfig(
            name="《貓咪大戰爭》繁體中文版",
            platform=Platform.APP_STORE,
            handle="jp.co.ponos.battlecatstw",
            country="tw",
            region="TW",
            role_id="1234567890",
            role_name="nyanko_update_tw",
        )
        post = parse_app_store_lookup(
            {
                "resultCount": 1,
                "results": [
                    {
                        "trackId": 971601423,
                        "version": "16.0.1",
                        "currentVersionReleaseDate": "2026-12-22T19:32:53Z",
                        "releaseNotes": "[16.0.1]\n■修正部分程式錯誤",
                        "trackViewUrl": "https://apps.apple.com/tw/app/id971601423",
                    }
                ],
            },
            bundle_id=acc.handle,
            author_name=acc.name,
            country="tw",
        )[0]
        payload = build_post_payload(post, acc)
        self.assertIn("<@&1234567890>", payload["content"])
        self.assertIn("`16.0.1`", payload["content"])
        self.assertIn("[16.0.1] ■修正部分程式錯誤", payload["content"])
        self.assertEqual(payload["allowed_mentions"], {"roles": ["1234567890"]})
        self.assertEqual(payload["embeds"][0]["title"], "《貓咪大戰爭》繁體中文版 v16.0.1")

    def test_build_app_update_payload_fallback_role_name(self) -> None:
        acc = AccountConfig(
            name="《貓咪大戰爭》英文版",
            platform=Platform.APP_STORE,
            handle="jp.co.ponos.battlecatsen",
            country="us",
            region="EN",
            role_id=None,
            role_name="nyanko_update_en",
        )
        post = parse_app_store_lookup(
            {
                "resultCount": 1,
                "results": [
                    {
                        "trackId": 850057092,
                        "version": "16.0.1",
                        "releaseNotes": "[16.0.1]\n■Minor Bug Fixes and Feature Revisions",
                    }
                ],
            },
            bundle_id=acc.handle,
            author_name=acc.name,
            country="us",
        )[0]
        payload = build_post_payload(post, acc)
        self.assertTrue(payload["content"].startswith("@nyanko_update_en "))
        self.assertNotIn("allowed_mentions", payload)
        self.assertIn("[16.0.1] ■Minor Bug Fixes and Feature Revisions", payload["content"])


class TestAppStoreE2E(unittest.TestCase):
    def _build_config(self, base_url: str, db_path: str) -> BotConfig:
        specs = [
            ("TW", "繁體中文版", "jp.co.ponos.battlecatstw", "tw", "1001", "nyanko_update_tw"),
            ("JP", "日文版", "jp.co.ponos.battlecats", "jp", "1002", "nyanko_update_jp"),
            ("EN", "英文版", "jp.co.ponos.battlecatsen", "us", "1003", "nyanko_update_en"),
            ("KR", "韓文版", "jp.co.ponos.battlecatskr", "kr", "1004", "nyanko_update_kr"),
        ]
        update_accounts = [
            AccountConfig(
                name=f"《貓咪大戰爭》{label}",
                platform=Platform.APP_STORE,
                handle=bundle_id,
                country=country,
                region=region,
                role_id=role_id,
                role_name=role_name,
                strategies=["itunes_lookup"],
                api_base_url=base_url,
            )
            for region, label, bundle_id, country, role_id, role_name in specs
        ]
        return BotConfig(
            discord_bot_token="test-discord-bot-token",
            discord_channel_id_update="888000111",
            discord_api_base=f"{base_url}/api/v10",
            state_db_path=db_path,
            seed_on_first_run=True,
            app_update_accounts=update_accounts,
        )

    def test_seed_then_publish_only_updated_region_with_distinct_role(self) -> None:
        state = MockSocialState(
            app_store_apps={
                "jp.co.ponos.battlecatstw:tw": {
                    "trackId": 971601423,
                    "version": "16.0.0",
                    "currentVersionReleaseDate": "2026-12-10T02:00:00Z",
                    "releaseNotes": "[16.0.0]\n■追加邀請朋友功能",
                    "trackViewUrl": "https://apps.apple.com/tw/app/id971601423",
                },
                "jp.co.ponos.battlecats:jp": {
                    "trackId": 547145938,
                    "version": "16.1.1",
                    "currentVersionReleaseDate": "2026-12-17T20:15:12Z",
                    "releaseNotes": "[16.1.1]\n■不具合の修正",
                    "trackViewUrl": "https://apps.apple.com/jp/app/id547145938",
                },
                "jp.co.ponos.battlecatsen:us": {
                    "trackId": 850057092,
                    "version": "16.0.1",
                    "currentVersionReleaseDate": "2026-12-23T23:39:53Z",
                    "releaseNotes": "[16.0.1]\n■Minor Bug Fixes",
                    "trackViewUrl": "https://apps.apple.com/us/app/id850057092",
                },
                "jp.co.ponos.battlecatskr:kr": {
                    "trackId": 848091833,
                    "version": "16.0.1",
                    "currentVersionReleaseDate": "2026-12-22T19:33:39Z",
                    "releaseNotes": "[16.0.1]\n■버그 수정",
                    "trackViewUrl": "https://apps.apple.com/kr/app/id848091833",
                },
            }
        )
        with MockSocialServer(state) as srv, tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_config(srv.base_url, str(Path(tmp) / "state.db"))
            runner = SocialBotRunner(cfg)
            try:
                # 1) First run seeds all 4 regions without sending Discord notifications
                r1 = runner.run_once(accounts=cfg.app_update_accounts)
                self.assertTrue(r1.all_ok)
                self.assertEqual(r1.total_published, 0)
                self.assertEqual(len(state.discord_messages), 0)

                # 2) No version change -> still 0 messages
                r2 = runner.run_once(accounts=cfg.app_update_accounts)
                self.assertTrue(r2.all_ok)
                self.assertEqual(r2.total_published, 0)
                self.assertEqual(len(state.discord_messages), 0)

                # 3) Bump TW and JP versions; EN/KR stay unchanged
                state.app_store_apps["jp.co.ponos.battlecatstw:tw"] = {
                    "trackId": 971601423,
                    "version": "16.0.1",
                    "currentVersionReleaseDate": "2026-12-22T19:32:53Z",
                    "releaseNotes": "[16.0.1]\n■修正部分程式錯誤",
                    "trackViewUrl": "https://apps.apple.com/tw/app/id971601423",
                }
                state.app_store_apps["jp.co.ponos.battlecats:jp"] = {
                    "trackId": 547145938,
                    "version": "16.1.2",
                    "currentVersionReleaseDate": "2026-12-25T02:00:00Z",
                    "releaseNotes": "[16.1.2]\n■新しいイベント対応",
                    "trackViewUrl": "https://apps.apple.com/jp/app/id547145938",
                }
                r3 = runner.run_once(accounts=cfg.app_update_accounts)
                self.assertTrue(r3.all_ok)
                self.assertEqual(r3.total_published, 2)
                self.assertEqual(len(state.discord_messages), 2)

                tw_msg = state.discord_messages[0]
                jp_msg = state.discord_messages[1]
                self.assertEqual(tw_msg["channel_id"], "888000111")
                self.assertIn("<@&1001>", tw_msg["payload"]["content"])
                self.assertIn("`16.0.1`", tw_msg["payload"]["content"])
                self.assertIn("[16.0.1] ■修正部分程式錯誤", tw_msg["payload"]["content"])
                self.assertEqual(tw_msg["payload"]["allowed_mentions"], {"roles": ["1001"]})

                self.assertEqual(jp_msg["channel_id"], "888000111")
                self.assertIn("<@&1002>", jp_msg["payload"]["content"])
                self.assertIn("`16.1.2`", jp_msg["payload"]["content"])
                self.assertIn("[16.1.2] ■新しいイベント対応", jp_msg["payload"]["content"])
                self.assertEqual(jp_msg["payload"]["allowed_mentions"], {"roles": ["1002"]})
            finally:
                runner.close()


if __name__ == "__main__":
    unittest.main()
