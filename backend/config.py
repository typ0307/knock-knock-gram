"""환경 설정 (pydantic-settings, .env 파일 로드)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ---- Supabase (DB) ----
    supabase_url: str
    supabase_service_role_key: str

    # ---- 인스타그램 로그인 (스크래핑 전용 계정) ----
    instagram_username: str
    instagram_password: str
    # 주거용 프록시(선택). VPS/데이터센터 IP 차단 방지용.
    # 예: http://user:pass@host:port  또는  socks5://host:port
    instagram_proxy: str = ""

    # ---- 알림 채널 ----
    telegram_bot_token: str
    discord_bot_token: str | None = None
    # 알림 수신 대상 (콤마로 구분). 예: "123456,789012"
    notify_telegram_chat_ids: str = ""
    notify_discord_user_ids: str = ""

    # ---- 폴링 / 안티밴 ----
    # 전체 폴링 주기(분). 한 바퀴 돌고 쉬는 시간.
    poll_interval_minutes: int = 10
    # 타겟 간 대기 지터(초). IP 차단 방지를 위한 무작위 대기 상한.
    poll_jitter_seconds: int = 30
    # instagrapi 내부 요청 간 딜레이 범위(초).
    ig_delay_min: int = 1
    ig_delay_max: int = 3


settings = Settings()
