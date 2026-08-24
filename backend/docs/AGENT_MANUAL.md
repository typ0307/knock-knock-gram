# Agent Manual — Knock-Knock-Gram

이 문서는 **다른 AI agent(또는 유지보수자)가 본 프로젝트를 정확히 이해하고 수정·확장**할 수
있도록 작성되었습니다. 코드 컨벤션, 데이터 흐름, 결정적 설계, 그리고 디버깅 중 발견된
필수 주의사항을 정리합니다.

---

## 0. 프로젝트 목적

인스타그램의 특정 계정들을 주기적으로 폴링하여 **새 게시물/스토리**를 감지하고,
감지 시 **텔레그램 + 디스코드 DM** 으로 알림을 보냅니다. 상태(마지막으로 본 ID)는 Supabase에
저장하여 재시작·중복 발송을 방지합니다.

- 언어: Python 3.11+ (pyproject `requires-python = ">=3.11"`)
- 패키지 관리: `uv` (PEP 621 `pyproject.toml`, 빌드 백엔드 없음 = 가상 프로젝트)
- 인스타 수집: `instagrapi`
- DB: `supabase` (service_role 키, RLS 우회)
- 알림: `python-telegram-bot`(텔레그램), `requests`(디스코드 REST)

---

## 1. 아키텍처 / 데이터 흐름

```
main.py (엔트리)
  ├─ SupabaseDB(settings)                  # DB 레이어
  ├─ InstagramClient(...)                  # instagrapi 래퍼
  │     └─ login(interactive)              # 세션 로드 → 검증 → 없으면 로그인 → DB 저장
  ├─ TelegramNotifier(token)
  ├─ DiscordNotifier(token|None)
  └─ watcher.run_loop / poll_once
        └─ for target in db.list_watch_targets():
              ig.get_latest_post(username)  # private feed/user/{uid}/
              ig.get_latest_story(username)# private feed/reels_media/
              if latest.id != target.last_*_id:
                  notifier._notify_all(...) # 텔레그램 + 디스코드
                  db.record_notification(...)# 중복 방지 로그
                  db.update_watch_ids(...)  # last_post_id / last_story_id 갱신
              db.touch_checked(target.id)
              time.sleep(random jitter)     # 안티밴
```

### 핵심 규칙
- 실행 시점: `main.py`는 루프 시작 전 **한 번만** `ig.login()` 한다(세션 재사용).
- 폴링은 `watcher.poll_once`가 한 바퀴를 돌고, `run_loop`가 `POLL_INTERVAL_MINUTES` 간격으로 반복.
- 각 타겟 처리는 `try/except`로 격리 → 한 타겟 실패가 전체를 멈추지 않음.

---

## 2. 파일별 책임

| 파일 | 책임 |
|---|---|
| `config.py` | `Settings`(pydantic-settings). 모든 설정은 `.env` 또는 환경변수. |
| `db/supabase.py` | `SupabaseDB`. 테이블 CRUD. `_now()` 는 UTC ISO 시각 반환(**반드시 문자열 `"now()"` 가 아님** — 아래 주의). |
| `instagram/client.py` | `InstagramClient`. instagrapi 래퍼. 세션 저장/로드, 2FA/챌린지 처리, 게시물/스토리 조회. |
| `instagram/watcher.py` | 폴링 로직. 메시지 구성(`_build_message`), 알림 브로드캐스트(`_notify_all`), `poll_once`/`run_loop`. |
| `notifier/telegram.py` | `TelegramNotifier.send(chat_id, text) -> bool`. 내부에서 `asyncio.run` 으로 전송, 실패 로깅. |
| `notifier/discord.py` | `DiscordNotifier.send(user_id, text) -> bool`. Discord REST로 DM 채널 생성 후 전송. |
| `main.py` | argparse(`--once`, `--dry-run`, `--setup-login`), 객체 조립, `ig.login()` 호출, 예외 시 정리 종료. |
| `scripts/migrate.py` | `DATABASE_URL`(Postgres)로 `supabase/migrations/*.sql` 실행. |
| `supabase/migrations/0001_instagram_watch.sql` | 테이블 생성 DDL. |

---

## 3. 인스타그램 통합 — 반드시 알아야 할 결정/버그

### 3.1 세션 저장/로드
- `client.get_settings()` → dict(쿠키/기기 식별자 포함) → `instagram_sessions.session_data`(jsonb)에 저장.
- 로드: `client.set_settings(dict)` → `init()` 가 쿠키를 복원.
- **중요**: 세션은 단순히 "로드 성공 + 공개 API(`user_id_from_username`) 통과"로 검증하지 않는다.
  공개 API는 인증이 필요 없어, **불완전 세션(챌린지 직후 저장된 것 등)도 통과**해서
  이후 **비공개 API 호출 시 401**이 난다.
  → 검증 게이트는 반드시 `self.client.user_id`(=`ds_user_id` 존재) 여부로 판단하고,
    없으면 강제 재로그인한다. (`client.py` `login()` 참고)

### 3.2 게시물 조회 — `feed/user/{uid}/`
- instagrapi `user_medias()` 의 기본 GQL 경로는 최근 인스타 응답에서
  `crosspost` 필드 pydantic 검증 실패(`Input should be a valid list`)를 일으킨다.
- 따라서 `get_latest_post` 는 **비공개 엔드포인트 `feed/user/{uid}/`(count=1)** 를 직접 호출하고,
  실패 시에만 `user_medias()` 로 폴백한다. 응답 `items[0]` 에서 `code`, `caption.text`, `id/pk` 추출.

### 3.3 스토리 조회 — `feed/reels_media/`
- instagrapi `user_stories()` 는 공개 GraphQL(`reels_media` query_hash)을 쓰는데,
  현재 **400 "invalid request"** 로 막힌다. 폴백(비공개) 경로도 불안정.
- 따라서 `get_latest_story` 는 **비공개 엔드포인트 `feed/reels_media/?user_ids=[uid]`** 를 직접 호출.
  응답 `reels["<uid>"].items[0]` 에서 `pk`, `code`, `caption.text` 추출.
- 스토리가 없으면 `items` 가 비어 알림을 안 보내는 것이 정상(새 스토리가 올라와야 감지).

### 3.4 2FA(두 번째 인증)
- `TwoFactorRequired` 예외 발생 시:
  - `--setup-login`(interactive=True) 이면 콘솔에서 문자 코드 입력 → `two_factor_login()`.
  - 그 외(일반 실행)면 로그 안내 후 종료.

### 3.5 챌린지(체크포인트 / ChallengeRequired)
- 인스타가 수동 본인확인을 요구하면 `ChallengeRequired` 발생.
- 처리: (1) `get_settings()` 로 **기기 식별자 보존**을 위해 세션 저장, (2) `client.challenge_url`
  또는 `last_json` 에서 챌린지 URL을 재귀 탐색해 로그 출력, (3) 사용자는 브라우저에서 URL 열어
  로그인·코드 입력으로 해결, (4) 동일 네트워크에서 재실행.
- 챌린지 URL은 **기기 ID 기준**이라, 헤드리스 서버에서 뜬 URL을 로컬 브라우저에서 열어도 해결됨.

---

## 4. 알림 발송

- 수신 대상은 `.env` 의 `NOTIFY_TELEGRAM_CHAD_IDS` / `NOTIFY_DISCORD_USER_IDS`(쉼표 구분).
- `watcher._notify_all` 가 텔레그램·디스코드 모두에게 전송. 둘 다 `send() -> bool` 로 실패 로깅.
- 디스코드 알림은 **DM** 이며, 봇과 사용자가 **같은 서버에 있어야** DM 생성 가능(REST).
- 메시지 길이: 디스코드는 2000자 제한 → 캡션은 `CAPTION_LIMIT=500` 으로 자름.

---

## 5. DB 스키마 (요약)

```sql
instagram_watch_targets(id, username UNIQUE, enabled, watch_posts, watch_stories,
                        last_post_id, last_story_id, last_checked_at, created_at, updated_at)
instagram_sessions(username PK, session_data jsonb, updated_at)
instagram_notifications(id, target_id FK, kind('post'|'story'), ig_id, url, caption, notified_at)
```
- `updated_at`/`last_checked_at` 갱신은 **반드시 UTC ISO 문자열**(파이썬 `datetime.now(timezone.utc).isoformat()`),
  SQL `now()` 문자열이 아님.
- `db/supabase.py` 의 `update_watch_ids`, `touch_checked` 는 `_now()` 를 사용.

---

## 6. 확장 가이드

- **새 알림 채널 추가**: `notifier/<x>.py` 에 `XNotifier.send(target, text)->bool` 작성,
  `watcher._notify_all` 에 호출 추가, `config.py` 에 수신자 목록 설정 추가.
- **감시 타겟 추가**: `instagram_watch_targets` 에 `insert` (SQL 또는 `db.upsert_watch_target`).
- **폴링 주기/안티밴 조정**: `config.py` 의 `POLL_INTERVAL_MINUTES`, `POLL_JITTER_SECONDS`,
  `IG_DELAY_MIN/MAX`. `client.py` 는 `delay_range=[min,max]` 로 적용.
- **VPS/데이터센터 배포**: `INSTAGRAM_PROXY`(주거용 프록시) 설정 → `client.set_proxy()` 적용.

---

## 7. 알려진 한계 / TODO

- 세션 만료(401)가 폴링 중 발생하면 해당 타겟만 skip 되고, 복구는 수동 재로그인 필요.
  (필요 시 `watcher` 에서 401 감지 시 `ig.login()` 재시도 로직 추가 가능)
- `scripts/migrate.py` 는 Postgres `DATABASE_URL` 이 필요(REST service_role 키로는 DDL 불가).
- `instagrapi` 버전 의존적(GQL/`crosspost` 버그는 라이브러리 변경 시 재점검 필요).
