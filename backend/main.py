"""엔트리 포인트: 인스타그램 감시 봇 실행.

사용법:
    python main.py            # 상시 폴링 루프
    python main.py --once     # 1회 폴링 후 종료
    python main.py --dry-run  # 발송 없이 감지만 로그
"""

import argparse
import logging
import sys

from config import settings
from db.supabase import SupabaseDB
from instagram.client import InstagramClient
from instagram.watcher import poll_once, run_loop
from notifier.discord import DiscordNotifier
from notifier.telegram import TelegramNotifier

logger = logging.getLogger("knock-knock-gram")


def _split_ids(raw: str) -> list[str]:
    return [x.strip() for x in (raw or "").split(",") if x.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="인스타그램 새 게시물/스토리 감시 봇")
    parser.add_argument("--once", action="store_true", help="1회 폴링 후 종료")
    parser.add_argument("--dry-run", action="store_true", help="발송 없이 감지 로그만")
    parser.add_argument(
        "--setup-login",
        action="store_true",
        help="최초 1회 대화형 로그인(2차 인증 코드 입력)으로 세션을 DB에 저장",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if not settings.instagram_username or not settings.instagram_password:
        logger.error("INSTAGRAM_USERNAME / INSTAGRAM_PASSWORD 가 설정되지 않았습니다")
        return 1

    db = SupabaseDB(settings.supabase_url, settings.supabase_service_role_key)
    ig = InstagramClient(
        settings.instagram_username,
        settings.instagram_password,
        db,
        delay_min=settings.ig_delay_min,
        delay_max=settings.ig_delay_max,
        proxy=settings.instagram_proxy or None,
    )

    try:
        if args.setup_login:
            ig.login(interactive=True)
            logger.info("세션 등록 완료. 이제 'python main.py' 로 일반 실행하세요.")
            return 0
        ig.login()
    except Exception:
        logger.error("로그인 실패. 위 안내(2FA/챌린지)를 확인하세요.")
        return 1

    tg = TelegramNotifier(settings.telegram_bot_token)
    dc = DiscordNotifier(settings.discord_bot_token) if settings.discord_bot_token else None
    telegram_ids = _split_ids(settings.notify_telegram_chat_ids)
    discord_ids = _split_ids(settings.notify_discord_user_ids)

    if not telegram_ids and not discord_ids:
        logger.warning("알림 수신 대상이 없습니다 (notify_telegram_chat_ids / notify_discord_user_ids)")

    if args.once:
        summary = poll_once(db, ig, tg, dc, telegram_ids, discord_ids, args.dry_run)
        logger.info(
            "1회 폴링 종료: targets=%d posts=%d stories=%d failed=%d",
            summary["targets"], summary["posts"], summary["stories"], summary["failed"],
        )
        return 1 if summary["failed"] else 0

    try:
        run_loop(
            db, ig, tg, dc, telegram_ids, discord_ids,
            settings.poll_interval_minutes, settings.poll_jitter_seconds, args.dry_run,
        )
    except KeyboardInterrupt:
        logger.info("종료 요청으로 봇을 종료합니다")
    return 0


if __name__ == "__main__":
    sys.exit(main())
