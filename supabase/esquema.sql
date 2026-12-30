-- Rode uma vez no Supabase: SQL Editor → New query → cole tudo → Run.
-- Pode ser um projeto que já tem outro sistema: tudo aqui começa com "simulador_".
-- Um espaço só: quem abre o site vê, importa e muda os mesmos arquivos (sem login).
-- A tabela é fechada; o site só chega nela pelas três funções abaixo.

create sequence if not exists public.simulador_arquivos_versao;

create table if not exists public.simulador_arquivos (
  caminho   text        primary key,
  conteudo  text,                               -- base64; nulo = apagado
  versao    bigint      not null,
  mudado_em timestamptz not null default now()
);
alter table public.simulador_arquivos enable row level security;   -- sem políticas: ninguém acessa direto
revoke all on public.simulador_arquivos from anon, authenticated;
revoke all on sequence public.simulador_arquivos_versao from anon, authenticated;

create or replace function public.simulador_listar()
returns json language sql security definer set search_path = ''       -- um JSON só: lista não é cortada
as $$
  select coalesce(json_agg(json_build_object('caminho', a.caminho, 'versao', a.versao,
                                             'apagado', a.conteudo is null)), '[]'::json)
    from public.simulador_arquivos a;
$$;

create or replace function public.simulador_ler(nome text)
returns text language sql security definer set search_path = ''
as $$
  select a.conteudo from public.simulador_arquivos a where a.caminho = nome;
$$;

create or replace function public.simulador_salvar(nome text, dados text)
returns bigint language plpgsql security definer set search_path = ''
as $$
declare
  nova bigint;
begin
  if nome is null or nome !~ '^(carros|codigos|perfis)/' or nome like '%..%' or nome = 'carros/atual.txt'
     or length(nome) > 300 or coalesce(length(dados), 0) > 42000000 then     -- 30 MB por arquivo
    raise exception 'pedido inválido';
  end if;
  if (select coalesce(sum(octet_length(a.conteudo)), 0) from public.simulador_arquivos a where a.caminho <> nome)
       + coalesce(length(dados), 0) > 200000000
     or (select count(*) from public.simulador_arquivos) > 3000 then
    raise exception 'espaço do banco esgotado';
  end if;
  nova := nextval('public.simulador_arquivos_versao');
  insert into public.simulador_arquivos (caminho, conteudo, versao) values (nome, dados, nova)
  on conflict (caminho) do update set conteudo = excluded.conteudo, versao = excluded.versao, mudado_em = now();
  return nova;
end;
$$;

revoke all on function public.simulador_listar(), public.simulador_ler(text), public.simulador_salvar(text, text) from public;
grant execute on function public.simulador_listar(), public.simulador_ler(text), public.simulador_salvar(text, text) to anon;
