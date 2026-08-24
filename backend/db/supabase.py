"""Supabase DB 레이어 (service_role 키로 RLS 우회 접근).

인스타그램 감시용 테이블(instagram_watch_targets, instagram_sessions,
instagram_notifications) 전용 메서드를 추가한다.
"""

from datetime import datetime, timezone
from typing import Any

from supabase import create_client


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SupabaseDB:
    def __init__(self, url: str, service_role_key: str):
        self.client = create_client(url, service_role_key)

    # ---------- 감시 대상 ----------

    def list_watch_targets(self) -> list[dict[str, Any]]:
        return (
            self.client.table("instagram_watch_targets")
            .select("*")
            .eq("enabled", True)
            .order("username")
            .execute()
            .data
        )

    def upsert_watch_target(self, username: str) -> dict[str, Any]:
        return (
            self.client.table("instagram_watch_targets")
            .upsert({"username": username}, on_conflict="username")
            .execute()
            .data[0]
        )

    def update_watch_ids(
        self,
        target_id: str,
        post_id: str | None = None,
        story_id: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {}
        if post_id is not None:
            payload["last_post_id"] = post_id
        if story_id is not None:
            payload["last_story_id"] = story_id
        if not payload:
            return
        payload["updated_at"] = _now()
        self.client.table("instagram_watch_targets").update(payload).eq("id", target_id).execute()

    def touch_checked(self, target_id: str) -> None:
        self.client.table("instagram_watch_targets").update(
            {"last_checked_at": _now()}
        ).eq("id", target_id).execute()

    # ---------- 세션 재사용 ----------

    def save_session(self, username: str, session_data: dict[str, Any]) -> None:
        self.client.table("instagram_sessions").upsert(
            {"username": username, "session_data": session_data, "updated_at": _now()},
            on_conflict="username",
        ).execute()

    def get_session(self, username: str) -> dict[str, Any] | None:
        rows = (
            self.client.table("instagram_sessions")
            .select("session_data")
            .eq("username", username)
            .execute()
            .data
        )
        return rows[0] if rows else None

    # ---------- 알림 이력 ----------

    def has_notification(self, target_id: str, kind: str, ig_id: str) -> bool:
        rows = (
            self.client.table("instagram_notifications")
            .select("id")
            .eq("target_id", target_id)
            .eq("kind", kind)
            .eq("ig_id", ig_id)
            .execute()
            .data
        )
        return bool(rows)

    def record_notification(
        self, target_id: str, kind: str, ig_id: str, url: str, caption: str | None = None
    ) -> None:
        self.client.table("instagram_notifications").insert(
            {
                "target_id": target_id,
                "kind": kind,
                "ig_id": ig_id,
                "url": url,
                "caption": caption,
            }
        ).execute()
