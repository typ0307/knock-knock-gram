# Knock-Knock-Gram

인스타그램 **특정 계정의 새 게시물/스토리**를 감지하고, **텔레그램 · 디스코드** 로 알림을 보내는 백엔드 봇입니다.

- 감시 대상: DB(`instagram_watch_targets`)에 등록
- 상태 저장: 최신 감지 ID(`last_post_id`/`last_story_id`)를 DB에 기록해 중복 알림 방지
- 세션 재사용: 인스타 로그인 세션을 DB(`instagram_sessions`)에 저장해 매번 로그인하지 않음
- 안티밴: 요청 간 딜레이 + 타겟 간 무작위 대기, 세션 쿠키 재사용

---

## 디렉터리 구조

```
backend/
├── config.py                  # pydantic-settings (.env 로드)
├── main.py                    # 엔트리 포인트 (argparse: --once/--dry-run/--setup-login)
├── db/
│   └── supabase.py            # SupabaseDB (테이블 접근 메서드)
├── instagram/
│   ├── client.py              # InstagramClient (instagrapi 래퍼, 세션/챌린지/안티밴)
│   └── watcher.py             # 폴링 루프 (감지 → 알림 → DB 갱신)
├── notifier/
│   ├── telegram.py            # TelegramNotifier
│   └── discord.py             # DiscordNotifier (REST DM)
├── scripts/
│   └── migrate.py             # Postgres DATABASE_URL 로 마이그레이션 실행
├── supabase/
│   └── migrations/
│       └── 0001_instagram_watch.sql  # 테이블 생성 SQL
├── pyproject.toml
└── .env.example
```

---

## 사전 준비

1. **Supabase 테이블 생성** — `supabase/migrations/0001_instagram_watch.sql` 을 Supabase SQL Editor에서 실행
   (service_role REST 키로는 DDL 불가 → 대시보드 또는 `scripts/migrate.py` 사용)
2. **감시 대상 등록** — SQL 실행:
   ```sql
   insert into instagram_watch_targets (username, watch_posts, watch_stories)
   values ('aespa_official', true, true)   -- 예시
   on conflict (username) do nothing;
   ```
3. **텔레그램 봇** — `@BotFather` → `/newbot` → 토큰 발급. 봇에게 `/start` 보내고
   `https://api.telegram.org/bot<TOKEN>/getUpdates` 에서 `chat.id` 확인
4. **디스코드 봇**(선택) — Developer Portal → New Application → Bot → Reset Token.
   봇을 본인 서버에 초대(OAuth2 `bot` 스코프). 본인 사용자 ID는
   설정 → 고급 → 개발자 모드 켜고 이름 우클릭 → "사용자 ID 복사"

---

## 설치

```bash
cd backend
uv sync            # 의존성 설치 + venv/uv.lock 생성 (pip install -e . 도 가능)
cp .env.example .env   # 값 채우기
```

`.env` 예시:

```
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service_role_key>
INSTAGRAM_USERNAME=<인스타 아이디(전화번호보다 @아이디 권장)>
INSTAGRAM_PASSWORD=<비번>
TELEGRAM_BOT_TOKEN=<텔레그램 봇 토큰>
NOTIFY_TELEGRAM_CHAT_IDS=<쉼표로 구분한 chat id>
DISCORD_BOT_TOKEN=<디스코드 봇 토큰>      # 미설정 시 디스코드 비활성화
NOTIFY_DISCORD_USER_IDS=<쉼표로 구분한 user id>
POLL_INTERVAL_MINUTES=10
POLL_JITTER_SECONDS=30
IG_DELAY_MIN=1
IG_DELAY_MAX=3
# INSTAGRAM_PROXY=http://user:pass@host:port   # VPS/데이터센터 IP 차단 방지용(선택)
```

---

## 실행

```bash
# 1) 최초 1회: 인스타 세션 등록 (2FA 코드 입력 또는 챌린지 URL 해결)
uv run python main.py --setup-login

# 2) 상시 폴링 시작
uv run python main.py

# 테스트
uv run python main.py --once            # 1회 실행(실제 발송)
uv run python main.py --once --dry-run  # 발송 없이 감지 로그만
```

로그 예시:
- `인스타 세션 재사용: <username>` — 저장된 세션 사용
- `인스타 로그인 완료: <username>` — 새 로그인 후 세션 저장
- `[<username>] 새 게시물 알림: <url>` — 감지·발송

---

## 알림 포맷

```
🔔 [새 게시물] @<username>
<캡션(최대 500자)>

<url>
```
스토리는 `[새 스토리]` 로 표기.

---

## 운영 주의 (안티밴)

- 폴링 주기(`POLL_INTERVAL_MINUTES`)를 너무 짧게(1~2분) 잡지 마세요(10~15분 권장).
- 감시 타겟 수가 많아지면 IP 차단·계정 정지 리스크 증가.
- 스크래핑 전용 계정 권장, 가능하면 2FA는 끄는 것이 안정적.
- VPS/데이터센터 환경에서는 `INSTAGRAM_PROXY`(주거용 프록시) 사용 권장.
- 인스타 세션 만료 시 로그에 `감시 처리 실패`(401)가 찍히면 `python main.py --setup-login` 재실행.

---

## DB 스키마 (요약)

| 테이블 | 용도 |
|---|---|
| `instagram_watch_targets` | 감시 계정 + `last_post_id`/`last_story_id`(Polling 상태) |
| `instagram_sessions` | 인스타 로그인 세션(jsonb) — 쿠키/기기 식별자 재사용 |
| `instagram_notifications` | 알림 이력(중복 발송 방지 + 로그) |

전체 DDL은 `supabase/migrations/0001_instagram_watch.sql` 참고.
