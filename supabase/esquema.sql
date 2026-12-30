-- Rode uma vez no Supabase: SQL Editor → New query → cole tudo → Run.
-- Sem tela de login: cada equipe tem um código secreto (vai no "link da equipe").
-- A tabela é fechada; só se chega nela pelas duas funções, e só com o código certo.

create table if not exists public.arquivos (
  equipe     bytea       not null,              -- resumo (sha-256) do código, nunca o código
  caminho    text        not null,
  conteudo   text,                              -- base64; nulo = arquivo apagado
  mudado_em  timestamptz not null default now(),
  primary key (equipe, caminho)
);
alter table public.arquivos enable row level security;   -- sem políticas: ninguém acessa direto
revoke all on public.arquivos from anon, authenticated;

create or replace function public.ler_arquivos(codigo text)
returns table (caminho text, conteudo text)
language sql security definer set search_path = ''
as $$
  select a.caminho, a.conteudo from public.arquivos a
  where codigo ~ '^[0-9a-f]{32}$' and a.equipe = sha256(convert_to(codigo, 'UTF8'));
$$;

create or replace function public.salvar_arquivo(codigo text, caminho text, conteudo text)
returns void language plpgsql security definer set search_path = ''
as $$
declare
  quem bytea := sha256(convert_to(codigo, 'UTF8'));
  usado bigint;
begin
  if codigo !~ '^[0-9a-f]{32}$' or caminho !~ '^(carros|codigos|perfis)/' or caminho like '%..%'
     or length(caminho) > 300 or coalesce(length(conteudo), 0) > 42000000 then
    raise exception 'pedido inválido';
  end if;
  select coalesce(sum(length(a.conteudo)), 0) into usado from public.arquivos a
   where a.equipe = quem and a.caminho <> salvar_arquivo.caminho;
  if usado + coalesce(length(conteudo), 0) > 100000000
     or (select count(*) from public.arquivos a where a.equipe = quem) > 2000 then
    raise exception 'espaço da equipe esgotado';
  end if;
  insert into public.arquivos as a (equipe, caminho, conteudo)
  values (quem, salvar_arquivo.caminho, salvar_arquivo.conteudo)
  on conflict on constraint arquivos_pkey do update set conteudo = excluded.conteudo, mudado_em = now();
end;
$$;

revoke all on function public.ler_arquivos(text), public.salvar_arquivo(text, text, text) from public;
grant execute on function public.ler_arquivos(text), public.salvar_arquivo(text, text, text) to anon;
