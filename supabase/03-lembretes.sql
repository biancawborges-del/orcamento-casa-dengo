-- Lembretes (notificações) do brejinho
-- Cria a tabela `segredos`, que só a chave secreta do Supabase consegue ler
-- (o site e o login de vocês não enxergam). A chave VAPID privada é inserida
-- à parte, no SQL Editor, com o arquivo que o Claude entregou (não fica no repositório).
create table if not exists public.segredos (
  nome  text primary key,
  valor jsonb not null
);
alter table public.segredos enable row level security;
revoke all on public.segredos from anon, authenticated;
grant select on public.segredos to service_role;
