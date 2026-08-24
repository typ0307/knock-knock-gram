"""인스타그램 감시 폴링 루프.

DB에 저장된 last_post_id / last_story_id 와 새로 긁어온 최상단 ID를 비교해
변경 시 알림을 발송하고 DB를 갱신한다. 타겟 간 무작위 대기로 안티밴을 적용한다.
"""

import logging
import random
import time

from db.supabase import SupabaseDB
from instagram.client import InstagramClient
from notifier.discord import DiscordNotifier
from notifier.telegram import TelegramNotifier

logger = logging.getLogger(__name__)

CAPTION_LIMIT = 500


def _truncate(text: str) -> str:
    text = (text or "").strip()
    return text if len(text) <= CAPTION_LIMIT else text[:CAPTION_LIMIT] + "…"


def _build_message(kind: str, username: str, item: dict) -> str:
    label = "새 게시물" if kind == "post" else "새 스토리"
    caption = _truncate(item.get("caption") or "")
    body = f"🔔 [{label}] @{username}"
    if caption:
        body += f"\n{caption}"
    body += f"\n\n{item['url']}"
    return body


def _notify_all(
    tg: TelegramNotifier,
    dc: DiscordNotifier | None,
    telegram_ids: list[str],
    discord_ids: list[str],
    text: str,
) -> None:
    for chat_id in telegram_ids:
        if not tg.send(chat_id, text):
            logger.warning("텔레그램 알림 실패 chat_id=%s", chat_id)
    if dc:
        for user_id in discord_ids:
            if not dc.send(user_id, text):
                logger.warning("디스코드 알림 실패 user_id=%s", user_id)


def poll_once(
    db: SupabaseDB,
    ig: InstagramClient,
    tg: TelegramNotifier,
    dc: DiscordNotifier | None,
    telegram_ids: list[str],
    discord_ids: list[str],
    dry_run: bool = False,
) -> dict:
    summary = {"targets": 0, "posts": 0, "stories": 0, "failed": 0}
    targets = db.list_watch_targets()
    summary["targets"] = len(targets)

    for target in targets:
        username = target["username"]
        target_id = target["id"]
        try:
            if target.get("watch_posts"):
                latest = ig.get_latest_post(username)
                if latest and latest["id"] != target.get("last_post_id"):
                    if not db.has_notification(target_id, "post", latest["id"]):
                        msg = _build_message("post", username, latest)
                        if not dry_run:
                            _notify_all(tg, dc, telegram_ids, discord_ids, msg)
                            db.record_notification(
                                target_id, "post", latest["id"], latest["url"], latest.get("caption")
                            )
                            db.update_watch_ids(target_id, post_id=latest["id"])
                        logger.info("[%s] 새 게시물 알림%s: %s", username, " (dry-run)" if dry_run else "", latest["url"])
                        summary["posts"] += 1

            if target.get("watch_stories"):
                latest = ig.get_latest_story(username)
                if latest and latest["id"] != target.get("last_story_id"):
                    if not db.has_notification(target_id, "story", latest["id"]):
                        msg = _build_message("story", username, latest)
                        if not dry_run:
                            _notify_all(tg, dc, telegram_ids, discord_ids, msg)
                            db.record_notification(
                                target_id, "story", latest["id"], latest["url"], latest.get("caption")
                            )
                            db.update_watch_ids(target_id, story_id=latest["id"])
                        logger.info("[%s] 새 스토리 알림%s: %s", username, " (dry-run)" if dry_run else "", latest["url"])
                        summary["stories"] += 1

            db.touch_checked(target_id)
        except Exception:
            logger.exception("[%s] 감시 처리 실패", username)
            summary["failed"] += 1

        # 타겟 간 무작위 대기 (IP 차단 완화)
        time.sleep(random.uniform(0, 1))

    return summary


def run_loop(
    db: SupabaseDB,
    ig: InstagramClient,
    tg: TelegramNotifier,
    dc: DiscordNotifier | None,
    telegram_ids: list[str],
    discord_ids: list[str],
    interval_minutes: int,
    jitter_seconds: int,
    dry_run: bool = False,
) -> None:
    logger.info("감시 루프 시작 (주기=%d분, dry_run=%s)", interval_minutes, dry_run)
    while True:
        try:
            summary = poll_once(db, ig, tg, dc, telegram_ids, discord_ids, dry_run)
            logger.info(
                "폴링 완료: targets=%d posts=%d stories=%d failed=%d",
                summary["targets"], summary["posts"], summary["stories"], summary["failed"],
            )
        except KeyboardInterrupt:
            raise
        except Exception:
            logger.exception("폴링 틱 실패 (다음 틱에서 재시도)")
        time.sleep(interval_minutes * 60 + random.uniform(0, jitter_seconds))
