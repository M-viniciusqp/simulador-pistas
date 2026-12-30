-- Rode uma vez no Supabase: SQL Editor → New query → cole tudo → Run.
-- Um espaço só: quem abre o site vê, importa e muda os mesmos arquivos (sem login).
-- A tabela é fechada; o site só chega nela pelas três funções abaixo.

create sequence if not exists public.arquivos_versao;

create table if not exists public.arquivos (
  caminho   text        primary key,
  conteudo  text,                               -- base64; nulo = apagado
  versao    bigint      not null,
  mudado_em timestamptz not null default now()
);
alter table public.arquivos enable row level security;   -- sem políticas: ninguém acessa direto
revoke all on public.arquivos from anon, authenticated;
revoke all on sequence public.arquivos_versao from anon, authenticated;

create or replace function public.listar_arquivos()
returns json language sql security definer set search_path = ''       -- um JSON só: lista não é cortada
as $$
  select coalesce(json_agg(json_build_object('caminho', a.caminho, 'versao', a.versao,
                                             'apagado', a.conteudo is null)), '[]'::json)
    from public.arquivos a;
$$;

create or replace function public.ler_arquivo(nome text)
returns text language sql security definer set search_path = ''
as $$
  select a.conteudo from public.arquivos a where a.caminho = nome;
$$;

create or replace function public.salvar_arquivo(nome text, dados text)
returns bigint language plpgsql security definer set search_path = ''
as $$
declare
  nova bigint;
begin
  if nome is null or nome !~ '^(carros|codigos|perfis)/' or nome like '%..%' or nome = 'carros/atual.txt'
     or length(nome) > 300 or coalesce(length(dados), 0) > 42000000 then     -- 30 MB por arquivo
    raise exception 'pedido inválido';
  end if;
  if (select coalesce(sum(octet_length(a.conteudo)), 0) from public.arquivos a where a.caminho <> nome)
       + coalesce(length(dados), 0) > 400000000
     or (select count(*) from public.arquivos) > 3000 then
    raise exception 'espaço do banco esgotado';
  end if;
  nova := nextval('public.arquivos_versao');
  insert into public.arquivos (caminho, conteudo, versao) values (nome, dados, nova)
  on conflict (caminho) do update set conteudo = excluded.conteudo, versao = excluded.versao, mudado_em = now();
  return nova;
end;
$$;

revoke all on function public.listar_arquivos(), public.ler_arquivo(text), public.salvar_arquivo(text, text) from public;
grant execute on function public.listar_arquivos(), public.ler_arquivo(text), public.salvar_arquivo(text, text) to anon;
