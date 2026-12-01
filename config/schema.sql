CREATE TABLE IF NOT EXISTS centro (
    sigla text PRIMARY KEY,
    id_centro text
);

CREATE TABLE IF NOT EXISTS docente (
    siape text PRIMARY KEY,
    nome text NOT NULL,
    centro text REFERENCES centro(sigla),
    id_centro text,
    admissao date,
    flag_tempo_de_casa boolean
);

CREATE TABLE IF NOT EXISTS ensino_ano (
    siape text NOT NULL REFERENCES docente(siape),
    ano integer NOT NULL,
    avaliacao double precision,
    aprovacao double precision,
    trancamento double precision,
    reprovacao double precision,
    projetos_ensino integer,
    n_turmas_validas integer,
    n_respondentes integer,
    motivo_ausencia_ensino text,
    PRIMARY KEY (siape, ano)
);

CREATE TABLE IF NOT EXISTS pesquisa_ano (
    siape text NOT NULL REFERENCES docente(siape),
    ano integer NOT NULL,
    producao double precision,
    projetos_pesquisa integer,
    bolsistas_ic integer,
    producao_ausente boolean,
    projetos_pesquisa_ausente boolean,
    motivo_ausencia_pesquisa text,
    PRIMARY KEY (siape, ano)
);

CREATE TABLE IF NOT EXISTS extensao_ano (
    siape text NOT NULL REFERENCES docente(siape),
    ano integer NOT NULL,
    acoes_extensao integer,
    motivo_ausencia_extensao text,
    PRIMARY KEY (siape, ano)
);

CREATE TABLE IF NOT EXISTS notas_ano (
    siape text NOT NULL REFERENCES docente(siape),
    ano integer NOT NULL,
    nota_e double precision,
    nota_p double precision,
    nota_x double precision,
    nota_a double precision,
    peso_preenchido double precision,
    incompleto_ano boolean,
    versao_metodo text,
    PRIMARY KEY (siape, ano)
);

CREATE TABLE IF NOT EXISTS perfis (
    perfil text PRIMARY KEY,
    rotulo text,
    centroide_e double precision,
    centroide_p double precision,
    centroide_x double precision,
    n_docentes integer,
    k integer,
    silhouette double precision,
    versao_metodo text
);

CREATE TABLE IF NOT EXISTS scores (
    siape text PRIMARY KEY REFERENCES docente(siape),
    periodo_inicio integer,
    periodo_fim integer,
    perfil text REFERENCES perfis(perfil),
    media_a double precision,
    inclinacao_a double precision,
    destaque double precision,
    evolucao double precision,
    consistencia double precision,
    score double precision,
    posicao integer,
    incompleto boolean,
    motivo_incompleto text,
    versao_metodo text
);

CREATE TABLE IF NOT EXISTS carga_metadata (
    id integer PRIMARY KEY CHECK (id = 1),
    origem text NOT NULL CHECK (origem IN ('mock', 'real')),
    carregado_em timestamptz NOT NULL DEFAULT now()
);
