"""Command-line interface for the Nyanko Social-to-Discord Bot."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .config import load_config
from .discord_client import DiscordPublisher
from .http_client import HttpClient, HttpError
from .runner import SocialBotRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nyanko_bot",
        description="貓咪大戰爭社群平台 (X / Instagram / Facebook) -> Discord 自動通知 Bot",
    )
    parser.add_argument(
        "--env",
        default=".env",
        help="Path to .env file (default: .env)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single polling cycle and exit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch posts and show what would be published without sending to Discord",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Health check: test fetching posts from all configured social accounts",
    )
    parser.add_argument(
        "--check-updates",
        action="store_true",
        help="Check iOS App Store versions for TW/JP/EN/KR without sending Discord or writing DB",
    )
    parser.add_argument(
        "--updates-dry-run",
        action="store_true",
        help="Dry-run iOS App Store update check against state.db without sending to Discord",
    )
    parser.add_argument(
        "--updates-once",
        action="store_true",
        help="Check iOS App Store versions once and publish new versions to Discord",
    )
    parser.add_argument(
        "--test-discord",
        action="store_true",
        help="Send a test embed to the configured Discord channel/webhook",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output --check results as JSON",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    config = load_config(env_path=args.env)

    if args.test_discord:
        http = HttpClient(timeout=config.http_timeout, max_retries=config.http_max_retries)
        pub = DiscordPublisher(http, config)
        groups = pub.group_accounts_by_target()
        all_ok = True
        for accounts, webhook_url, channel_id in groups:
            label = (
                " / ".join(f"{a.platform.value} @{a.handle}" for a in accounts)
                if accounts
                else "default"
            )
            target_desc = (
                "webhook"
                if webhook_url
                else (f"channel:{channel_id}" if channel_id else "unconfigured")
            )
            try:
                resp = pub.send_test_message(
                    account=accounts[0] if accounts else None,
                    target_accounts=accounts or None,
                )
            except HttpError as exc:
                all_ok = False
                print(
                    f"[ERROR] Discord 測試訊息發送失敗（{label} -> {target_desc}）：{exc}",
                    file=sys.stderr,
                )
                if exc.body:
                    print(f"        回應內容：{exc.body.strip()[:1000]}", file=sys.stderr)
            except ValueError as exc:
                all_ok = False
                print(
                    f"[ERROR] Discord 測試訊息發送失敗（{label} -> {target_desc}）：{exc}",
                    file=sys.stderr,
                )
            else:
                print(
                    f"[OK] Discord 測試訊息發送成功（{label} -> {target_desc}）："
                    f"{json.dumps(resp, ensure_ascii=False)}"
                )
        return 0 if all_ok else 1

    runner = SocialBotRunner(config)
    try:
        if args.check or args.check_updates:
            target_accounts = config.app_update_accounts if args.check_updates else config.accounts
            results = runner.check_all(accounts=target_accounts)
            if args.json:
                output = [
                    {
                        "name": r.account.name,
                        "platform": r.account.platform.value,
                        "handle": r.account.handle,
                        "region": r.account.region,
                        "discord_target": config.describe_discord_target(r.account),
                        "ok": r.ok,
                        "strategy": r.strategy_used,
                        "post_count": len(r.posts),
                        "latest_post": (
                            {
                                "id": r.posts[0].post_id,
                                "version": r.posts[0].version,
                                "url": r.posts[0].url,
                                "published_at": r.posts[0].published_iso(),
                                "text_preview": r.posts[0].text[:120],
                            }
                            if r.posts
                            else None
                        ),
                        "errors": r.errors,
                    }
                    for r in results
                ]
                print(json.dumps(output, ensure_ascii=False, indent=2))
            else:
                for r in results:
                    status = "OK" if r.ok else "FAIL"
                    print(
                        f"[{status}] {r.account.name} ({r.account.platform.value} @{r.account.handle}) "
                        f"| target={config.describe_discord_target(r.account)} "
                        f"| strategy={r.strategy_used or 'none'} | posts={len(r.posts)}"
                    )
                    if r.posts:
                        p = r.posts[0]
                        preview = p.text.replace("\n", " ")[:80]
                        if p.version:
                            print(f"       目前版本: {p.version}")
                        print(f"       連結: {p.url}")
                        print(f"       摘要: {preview}")
                    if r.errors:
                        print(f"       錯誤紀錄: {' ; '.join(r.errors)}")
            return 0 if all(r.ok for r in results) else 1

        if args.dry_run or args.updates_dry_run:
            target_accounts = (
                config.app_update_accounts if args.updates_dry_run else config.accounts
            )
            report = runner.run_once(dry_run=True, accounts=target_accounts)
            for a in report.accounts:
                status = "OK" if a.ok else "FAIL"
                print(
                    f"[{status}] {a.account.name} (@{a.account.handle}) "
                    f"[{config.describe_discord_target(a.account)}]: "
                    f"fetched={a.fetched_count}, would_seed={a.seeded_count}, would_publish={a.published_count}"
                )
                if a.errors:
                    print(f"       errors: {' ; '.join(a.errors)}")
            return 0 if report.all_ok else 1

        if args.updates_once:
            if not config.has_discord_credentials(include_updates=True):
                print(
                    "[ERROR] 尚未設定更新通知的 Discord 憑證（請設定 DISCORD_WEBHOOK_URL_UPDATE / "
                    "DISCORD_WEBHOOK_URL 或 DISCORD_BOT_TOKEN + DISCORD_CHANNEL_ID_UPDATE / "
                    "DISCORD_CHANNEL_ID）。",
                    file=sys.stderr,
                )
                return 2
            report = runner.run_once(dry_run=False, accounts=config.app_update_accounts)
            return 0 if report.all_ok else 1

        if args.once:
            if not config.has_discord_credentials():
                print(
                    "[ERROR] 尚未設定 Discord 憑證（請設定 DISCORD_WEBHOOK_URL[_X|_IG|_FB] 或 "
                    "DISCORD_BOT_TOKEN + DISCORD_CHANNEL_ID[_X|_IG|_FB]）。",
                    file=sys.stderr,
                )
                return 2
            report = runner.run_once(dry_run=False)
            return 0 if report.all_ok else 1

        if not config.has_discord_credentials():
            print(
                "[ERROR] 尚未設定 Discord 憑證（請設定 DISCORD_WEBHOOK_URL[_X|_IG|_FB] 或 "
                "DISCORD_BOT_TOKEN + DISCORD_CHANNEL_ID[_X|_IG|_FB]）。",
                file=sys.stderr,
            )
            return 2

        runner.run_forever()
        return 0
    finally:
        runner.close()


if __name__ == "__main__":
    raise SystemExit(main())
