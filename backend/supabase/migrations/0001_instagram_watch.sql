-- =========================================================
-- Knock-Knock-Gram : 인스타그램 감시용 테이블
-- Supabase SQL Editor 에서 실행하세요 (service_role 권한).
-- =========================================================

-- 1) 감시 대상 계정 (Polling 상태 저장)
create table if not exists instagram_watch_targets (
    id               uuid primary key default gen_random_uuid(),
    username         text not null unique,
    enabled          boolean not null default true,
    watch_posts      boolean not null default true,
    watch_stories    boolean not null default true,
    last_post_id     text,
    last_story_id    text,
    last_checked_at  timestamptz,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now()
);

create index if not exists idx_ig_targets_enabled
    on instagram_watch_targets (enabled);

-- 2) 인스타 로그인 세션 (쿠키/세션 재사용 → IP 차단·정지 완화)
create table if not exists instagram_sessions (
    username      text primary key,
    session_data  jsonb not null,
    updated_at    timestamptz not null default now()
);

-- 3) 알림 이력 (중복 발송 방지 + 로그)
create table if not exists instagram_notifications (
    id          uuid primary key default gen_random_uuid(),
    target_id   uuid references instagram_watch_targets (id) on delete cascade,
    kind        text not null check (kind in ('post', 'story')),
    ig_id       text not null,
    url         text not null,
    caption     text,
    notified_at timestamptz not null default now()
);

create index if not exists idx_ig_notif_target
    on instagram_notifications (target_id, kind, ig_id);
