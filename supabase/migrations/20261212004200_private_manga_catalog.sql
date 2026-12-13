begin;

create table public.manga_catalog_chapters (
    owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
    chapter_key text not null check (chapter_key ~ '^[0-9a-f]{64}$'),
    manga_key text not null check (manga_key ~ '^[0-9a-f]{64}$'),
    manga_title text not null check (char_length(manga_title) between 1 and 200),
    chapter_label text not null check (char_length(chapter_label) between 1 and 200),
    chapter_number text not null default '',
    provider text not null check (char_length(provider) between 1 and 32),
    source_chapter_id text,
    language text not null default 'de' check (language = 'de'),
    pdf_name text not null check (char_length(pdf_name) between 1 and 200),
    source_sha256 text not null check (source_sha256 ~ '^[0-9a-f]{64}$'),
    pdf_sha256 text not null check (pdf_sha256 ~ '^[0-9a-f]{64}$'),
    file_bytes bigint not null check (file_bytes > 0),
    page_count integer not null check (page_count > 0),
    b2_file_id text not null check (char_length(b2_file_id) between 1 and 1024),
    b2_object_key text not null,
    updated_at timestamptz not null default now(),
    primary key (owner_id, chapter_key),
    check (b2_object_key = 'manga/' || owner_id::text || '/' || chapter_key || '/' || pdf_sha256 || '.pdf')
);
create index manga_catalog_by_title on public.manga_catalog_chapters(owner_id, manga_title, manga_key);
alter table public.manga_catalog_chapters enable row level security;
revoke all on public.manga_catalog_chapters from public, anon, authenticated;
grant select, insert, update on public.manga_catalog_chapters to authenticated;
create policy manga_catalog_owner on public.manga_catalog_chapters to authenticated
    using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

create table public.manga_catalog_progress (
    owner_id uuid not null default auth.uid(),
    chapter_key text not null,
    page_number integer not null check (page_number > 0),
    updated_at timestamptz not null default now(),
    primary key (owner_id, chapter_key),
    foreign key (owner_id, chapter_key) references public.manga_catalog_chapters (owner_id, chapter_key)
        on delete cascade
);
alter table public.manga_catalog_progress enable row level security;
revoke all on public.manga_catalog_progress from public, anon, authenticated;
grant select, insert, update, delete on public.manga_catalog_progress to authenticated;
create policy manga_progress_owner on public.manga_catalog_progress to authenticated
    using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

commit;
