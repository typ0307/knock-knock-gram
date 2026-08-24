# Windows 개인 PC에서 항상 실행하기 (매뉴얼)

이 문서는 **Windows 데스크톱/노트북**에서 Knock-Knock-Gram 을 설치하고,
로그온·재부팅과 무관하게 **백그라운드로 항상 돌아가게** 설정하는 절차입니다.

> 세션은 Supabase DB(`instagram_sessions`)에 저장되므로, PC를 바꿔도 코드만 옮기면
> 세션이 자동 재사용됩니다. 단, 공인 IP가 바뀌면 최초 1회 챌린지가 더 뜰 수 있고,
> 그때는 브라우저로 해결하면 됩니다.

---

## 1) 사전 설치 (최초 1회)

1. **Python 3.12** 설치 — https://www.python.org/downloads/
   - 설치 화면에서 **"Add python.exe to PATH"** 반드시 체크
2. **uv** 설치 — 관리자 PowerShell:
   ```powershell
   pip install uv
   ```
   (또는 공식 설치 스크립트 `irm https://astral.sh/uv/install.ps1 | iex`)

---

## 2) 프로젝트 셋업

```powershell
cd C:\Users\본인\knock-knock-gram\backend
uv sync
# .env 만들기: .env.example 을 복사해 값 채움
```

`.env` 항목:
```
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service_role_key>
INSTAGRAM_USERNAME=<인스타 @아이디>
INSTAGRAM_PASSWORD=<비번>
TELEGRAM_BOT_TOKEN=<텔레그램 봇 토큰>
NOTIFY_TELEGRAM_CHAT_IDS=<쉼표 구분 chat id>
DISCORD_BOT_TOKEN=<디스코드 봇 토큰>   # 안 쓰면 비워둠(디스코드 비활성화)
NOTIFY_DISCORD_USER_IDS=<쉼표 구분 user id>
POLL_INTERVAL_MINUTES=10
POLL_JITTER_SECONDS=30
IG_DELAY_MIN=1
IG_DELAY_MAX=3
# INSTAGRAM_PROXY=...   # 가정 IP는 주거용이라 보통 불필요
```

---

## 3) 세션 등록 (최초 1회)

```powershell
uv run python main.py --setup-login
```

- 2FA(문자) 요구 시 콘솔에 코드 입력.
- 챌린지 URL 출력 시 **로컬 브라우저에서 열어** 로그인·코드 입력으로 해결 → 다시 `--setup-login`.
- `세션 등록 완료` 메시지 확인.

---

## 4) 항상 실행 — Task Scheduler

### 4.1 실행 배치 파일(`run.bat`) 생성
`C:\Users\본인\knock-knock-gram\backend\run.bat` :

```bat
@echo off
cd /d C:\Users\본인\knock-knock-gram\backend
uv run python main.py >> bot.log 2>&1
```

(경로는 본인 폴더에 맞게 수정. `bot.log` 에 실행 로그가 누적됨)

### 4.2 작업 스케줄러 등록
1. `Win + R` → `taskschd.msc` → **작업 만들기**
2. **일반** 탭
   - 이름: `KnockKnockGram`
   - "가장 높은 수준의 권한으로 실행" (선택)
3. **트리거** 탭 → 새로 만들기
   - 로그인 없이도 돌리려면: **시작할 때** + "사용자가 로그온되어 있지 않아도 실행" 체크 후 본인 암호 입력
   - 로그인 후 돌려도 된다면: **로그온할 때**
4. **동작** 탭 → 새로 만들기
   - 프로그램/스크립트: `C:\Users\본인\knock-knock-gram\backend\run.bat`
5. **설정** 탭
   - "작업이 실패하면 다시 시작" 체크 (우리 코드는 로그인 실패 시 종료하므로, 챌린지 복구에 도움)
   - 재시도 간격: 1분, 시도 횟수: 3회 정도

이제 PC 부팅/로그온 시 백그라운드로 자동 실행됩니다. 창이 안 뜨고, 로그는 `backend\bot.log` 확인.

---

## 5) 동작 확인 / 트러블슈팅

- 로그 확인:
  ```powershell
  notepad C:\Users\본인\knock-knock-gram\backend\bot.log
  ```
- `인스타 세션 재사용` / `로그인 완료` / `[<username>] 새 게시물 알림` 이 보이면 정상.
- 세션 만료(401)로 `감시 처리 실패` 가 반복되면:
  ```powershell
  cd C:\Users\본인\knock-knock-gram\backend
  uv run python main.py --setup-login   # 챌린지/2FA 해결
  ```
- `uv` 명령이 인식 안 되면: PowerShell 재시작, 또는 `pip show uv` 로 PATH 확인.

---

## 6) 주의

- 폴링 주기(`POLL_INTERVAL_MINUTES`)를 1~2분 같이 너무 짧게 잡지 마세요(10~15분 권장, 안티밴).
- 스크래핑 전용 인스타 계정 권장, 가능하면 2FA 끄기.
- `INSTAGRAM_PROXY` 는 가정(주거용) IP라면 불필요. VPS 등 데이터센터 IP에서만 권장.
