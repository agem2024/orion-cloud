-- =============================================================================
-- Morales Plumbing - Sofia Lin Dispatch Bot
-- Supabase PostgreSQL Schema (para reactivacion futura de persistencia cloud)
-- =============================================================================

create table if not exists public.appointments (
    id bigserial primary key,
    code text not null,
    customer_name text,
    customer_phone text,
    email text,
    service_address text,
    issue_description text,
    technical_diagnosis text,
    materials text,
    safety_considerations text,
    owner_status text,
    property_type text,
    present_person text,
    access_notes text,
    is_emergency boolean default false,
    scheduled_time text,
    google_calendar_link text,
    status text default 'pending',
    channel text default 'phone_call',
    confirmed boolean default false,
    created_at timestamptz default now()
);

create index if not exists idx_appointments_code on public.appointments(code);
create index if not exists idx_appointments_created_at on public.appointments(created_at desc);

create table if not exists public.call_events (
    id bigserial primary key,
    call_sid text not null,
    from_number text,
    event_type text not null,
    lang text default 'en',
    detail text,
    created_at timestamptz default now()
);

create index if not exists idx_call_events_sid on public.call_events(call_sid);
create index if not exists idx_call_events_created_at on public.call_events(created_at desc);

create table if not exists public.conversation_messages (
    id bigserial primary key,
    session_id text not null,
    channel text not null,
    role text not null,
    lang text default 'en',
    content text not null,
    created_at timestamptz default now()
);

create index if not exists idx_conv_messages_session on public.conversation_messages(session_id, id desc);
create index if not exists idx_conv_messages_created_at on public.conversation_messages(created_at desc);

create table if not exists public.call_recordings (
    id bigserial primary key,
    recording_sid text not null unique,
    call_sid text,
    from_number text,
    duration text,
    channels text default '2',
    status text default 'completed',
    created_at timestamptz default now()
);

create index if not exists idx_call_recordings_created_at on public.call_recordings(created_at desc);
