-- Orçamento Bianca + Thais · estrutura do banco no Supabase
-- Rode este arquivo inteiro no Supabase: SQL Editor → New query → colar → Run.

-- 1) Quem pode usar o site (troque pelos e-mails de vocês)
create table if not exists public.members (
  email text primary key
);
insert into public.members(email) values
  ('EMAIL-DA-BIANCA@exemplo.com'),
  ('EMAIL-DA-THAIS@exemplo.com')
on conflict do nothing;
alter table public.members enable row level security;
-- (sem políticas: ninguém lê esta tabela pelo site, só a função abaixo)

create or replace function public.is_member()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.members
    where lower(email) = lower(coalesce(auth.jwt() ->> 'email', ''))
  );
$$;

-- 2) Todos os dados do orçamento (um documento JSON por registro)
create table if not exists public.docs (
  path       text primary key,          -- ex.: bills/b-2026-11-01
  col        text not null,             -- months | bills | dist | caixa | casa | config
  data       jsonb not null,
  updated_at timestamptz not null default now()
);
create index if not exists docs_col_idx on public.docs(col);

create or replace function public.touch_updated_at()
returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;
drop trigger if exists docs_touch on public.docs;
create trigger docs_touch before update on public.docs
  for each row execute function public.touch_updated_at();

-- 3) Segurança: só quem está logado E está na lista de membros lê/escreve
alter table public.docs enable row level security;
drop policy if exists "membros leem" on public.docs;
drop policy if exists "membros escrevem" on public.docs;
create policy "membros leem" on public.docs
  for select to authenticated using (public.is_member());
create policy "membros escrevem" on public.docs
  for all to authenticated using (public.is_member()) with check (public.is_member());

-- 4) Atualização em tempo real entre vocês duas
alter table public.docs replica identity full;
do $$ begin
  alter publication supabase_realtime add table public.docs;
exception when duplicate_object then null; end $$;

-- 5) Permissões de acesso pela API (projetos novos do Supabase não liberam sozinhos)
grant usage on schema public to anon, authenticated;
grant select, insert, update, delete on table public.docs to authenticated;
grant execute on function public.is_member() to authenticated;

-- 6) Leitura para o backup mensal (chave secreta do Supabase)
grant usage on schema public to service_role;
grant select on table public.docs to service_role;

-- 7) Comprovantes da Casa Dengo (fotos e PDFs), só para membros
insert into storage.buckets (id, name, public) values ('comprovantes', 'comprovantes', false)
on conflict (id) do nothing;
drop policy if exists "membros comprovantes" on storage.objects;
create policy "membros comprovantes" on storage.objects for all to authenticated
  using (bucket_id = 'comprovantes' and public.is_member())
  with check (bucket_id = 'comprovantes' and public.is_member());
