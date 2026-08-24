"""인스타그램 클라이언트 (instagrapi 기반).

- 세션을 DB(instagram_sessions)에 저장·재사용해 로그인 횟수를 줄인다.
- 내부 요청 간 딜레이(delay_range)로 안티밴을 적용한다.
- 모든 외부 호출은 호출부(watcher)에서 예외 처리하므로 여기선 최소한만 방어한다.
"""

import logging

from instagrapi import Client
from instagrapi.exceptions import ChallengeRequired, TwoFactorRequired

from db.supabase import SupabaseDB

logger = logging.getLogger(__name__)


def _find_url(data: object, depth: int = 0) -> str | None:
    if depth > 4 or data is None:
        return None
    if isinstance(data, str) and data.startswith("http"):
        return data
    if isinstance(data, dict):
        for key, value in data.items():
            if key in ("challenge_url", "url", "href") and isinstance(value, str) and value.startswith("http"):
                return value
            found = _find_url(value, depth + 1)
            if found:
                return found
    if isinstance(data, list):
        for value in data:
            found = _find_url(value, depth + 1)
            if found:
                return found
    return None


class InstagramClient:
    def __init__(
        self,
        username: str,
        password: str,
        db: SupabaseDB,
        delay_min: int = 1,
        delay_max: int = 3,
        proxy: str | None = None,
    ):
        self.username = username
        self.password = password
        self.db = db
        self.client = Client()
        self.client.delay_range = [delay_min, delay_max]
        if proxy:
            self.client.set_proxy(proxy)

    def _load_session(self) -> bool:
        row = self.db.get_session(self.username)
        if not row or not row.get("session_data"):
            return False
        try:
            self.client.set_settings(row["session_data"])
            return True
        except Exception as e:
            logger.warning("세션 복원 실패, 재로그인 필요: %s", e)
            return False

    def _save_session(self) -> None:
        try:
            self.db.save_session(self.username, self.client.get_settings())
        except Exception as e:
            logger.error("세션 저장 실패: %s", e)

    def login(self, interactive: bool = False) -> None:
        if self._load_session():
            # ds_user_id(인증 ID)가 없으면 비공개 호출 불가 → 무조건 재로그인
            if not self.client.user_id:
                logger.warning(
                    "저장된 세션에 인증 정보(ds_user_id)가 없어 재로그인: %s", self.username
                )
            else:
                try:
                    # 저장된 세션이 살아있는지 가볍게 확인
                    self.client.user_id_from_username(self.username)
                    logger.info("인스타 세션 재사용: %s", self.username)
                    return
                except Exception as e:
                    logger.warning("세션 만료로 재로그인: %s (%s)", self.username, e)
        try:
            self.client.login(self.username, self.password)
        except TwoFactorRequired:
            # 2차 인증(문자) 필요 → 최초 1회만 대화형으로 코드 입력 후 세션 저장
            if not interactive:
                logger.error(
                    "2차 인증이 필요합니다. 최초 1회 'python main.py --setup-login' 으로 "
                    "문자 코드를 입력해 세션을 등록하세요. 이후엔 세션을 재사용합니다."
                )
                raise
            code = input("문자로 받은 2차 인증 코드를 입력하세요: ").strip()
            self.client.two_factor_login(verification_code=code)
        except ChallengeRequired:
            # 수동 인증(체크포인트) 필요. 기기 식별자를 보존하기 위해 세션 저장 후 안내
            try:
                self.db.save_session(self.username, self.client.get_settings())
            except Exception:
                pass
            last = getattr(self.client, "last_json", None) or {}
            url = getattr(self.client, "challenge_url", None) or _find_url(last)
            if not url:
                logger.debug("챌린지 last_json keys: %s", list(last.keys()))
            hint = f"\n챌린지 URL: {url}" if url else (
                "\n(챌린지 URL을 자동으로 얻지 못했습니다. 아래 절차로 본인 확인을 하세요.)"
            )
            logger.error(
                "인스타가 수동 인증(체크포인트)을 요구합니다. 본인 확인을 완료하세요.\n"
                "  1) 컴퓨터에서 instagram.com 에 이 계정(전화번호/아이디)으로 로그인 → "
                "이메일·문자로 온 인증 코드 입력 또는 '로그인 승인' 링크 클릭\n"
                "  2) 또는 폰 인스타 앱에서 같은 계정으로 로그인해 승인\n"
                "완료 후 같은 네트워크에서 'python main.py --setup-login' 을 다시 실행하세요 "
                "(기기 식별자는 DB에 저장해 두었습니다).%s",
                hint,
            )
            raise
        self._save_session()
        logger.info("인스타 로그인 완료: %s", self.username)

    @staticmethod
    def _caption_text(item: dict) -> str:
        cap = item.get("caption")
        if isinstance(cap, dict):
            return (cap.get("text") or "").strip()
        if isinstance(cap, str):
            return cap.strip()
        return ""

    def get_latest_post(self, target_username: str) -> dict | None:
        uid = self.client.user_id_from_username(target_username)
        try:
            # 안정적인 비공개 피드 엔드포인트 사용 (공개 GraphQL은 자주 막힘)
            data = self.client.private_request(f"feed/user/{uid}/", params={"count": 1})
            items = data.get("items") or []
        except Exception:
            logger.warning("feed/user 실패, user_medias 폴백: %s", target_username)
            try:
                medias = self.client.user_medias(uid, amount=1)
            except Exception:
                return None
            if not medias:
                return None
            m = medias[0]
            code = getattr(m, "code", None) or ""
            return {
                "id": str(m.id),
                "code": code,
                "caption": (getattr(m, "caption_text", None) or "").strip(),
                "url": f"https://www.instagram.com/p/{code}/" if code else "",
            }
        if not items:
            return None
        item = items[0]
        code = item.get("code") or ""
        return {
            "id": str(item.get("id") or item.get("pk")),
            "code": code,
            "caption": self._caption_text(item),
            "url": f"https://www.instagram.com/p/{code}/" if code else "",
        }

    def get_latest_story(self, target_username: str) -> dict | None:
        uid = self.client.user_id_from_username(target_username)
        try:
            # 비공개 릴스 미디어 엔드포인트 (공개 GraphQL 대신)
            data = self.client.private_request(
                "feed/reels_media/", params={"user_ids": f"[{uid}]"}
            )
            reel = (data.get("reels") or {}).get(str(uid)) or {}
            items = reel.get("items") or []
        except Exception:
            logger.warning("reels_media 실패, user_stories 폴백: %s", target_username)
            try:
                stories = self.client.user_stories(uid, amount=1)
            except Exception:
                return None
            items = [
                {
                    "id": str(getattr(s, "id", "")),
                    "pk": str(getattr(s, "pk", "")),
                    "code": getattr(s, "code", "") or "",
                    "caption": getattr(s, "caption_text", None) or "",
                }
                for s in stories
            ]
        if not items:
            return None
        item = items[0]
        pk = str(item.get("pk") or item.get("id"))
        return {
            "id": str(item.get("id") or pk),
            "pk": pk,
            "caption": self._caption_text(item),
            "url": f"https://www.instagram.com/stories/{target_username}/{pk}/",
        }
