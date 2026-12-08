-- Eu preparo a primeira carga Delta Silver de rankings sem alterar tabelas existentes.
-- Eu exijo execução sequencial em uma sessão Databricks SQL e revisão antes de executar.
-- Eu não executo automaticamente esta carga no GitHub Actions.

CREATE OR REPLACE TEMP VIEW vw_ranking_mlb_snapshot_original AS
SELECT
  sha2(content, 256) AS snapshot_sha256,
  from_json(
    CAST(content AS STRING),
    'STRUCT<fonte:STRING,recurso:STRING,site:STRING,categoria_id:STRING,coletado_em_utc:STRING,cobertura:STRING,quantidade_registros:INT,dados:ARRAY<STRUCT<id:STRING,tipo:STRING,posicao:INT>>>'
  ) AS documento
FROM read_files(
  '/Volumes/marketplace/bronze/arquivos_brutos/mercado_livre/rankings/ranking_MLB432825_20261208_170426_294609.json',
  format => 'binaryFile'
);

-- Eu interrompo a execução caso a Bronze contenha conteúdo inesperado ou outra observação.
SELECT assert_true(
  COUNT(*) = 1
  AND MAX(snapshot_sha256) = '12b5595feaa8a2842c2c389eb08f3f58b37786f5f20a7deb3672c2ce01874959'
  AND MAX(documento.fonte) = 'mercado_livre'
  AND MAX(documento.recurso) = 'mais_vendidos_por_categoria'
  AND MAX(documento.site) = 'MLB'
  AND MAX(documento.categoria_id) = 'MLB432825'
  AND MAX(documento.coletado_em_utc) = '2026-12-08T17:04:26.294609+00:00'
  AND MAX(documento.cobertura) = 'ate_20_posicoes_na_categoria'
  AND MAX(documento.quantidade_registros) = 20
  AND MAX(size(documento.dados)) = 20,
  'Falha na validação de integridade do snapshot Bronze.'
) AS verificacao_bronze
FROM vw_ranking_mlb_snapshot_original;

CREATE OR REPLACE TEMP VIEW vw_ranking_mlb_silver_candidatos AS
SELECT
  documento.categoria_id AS categoria_id,
  to_timestamp(documento.coletado_em_utc) AS coletado_em_utc,
  entrada.id AS entidade_id,
  entrada.tipo AS tipo_entidade,
  entrada.posicao AS posicao_ranking,
  snapshot_sha256,
  'ranking_MLB432825_20261208_170426_294609.json' AS arquivo_origem
FROM vw_ranking_mlb_snapshot_original
LATERAL VIEW explode(documento.dados) posicoes AS entrada;

-- Eu confirmo a unicidade e o domínio das posições antes de escrever na Silver.
SELECT assert_true(
  COUNT(*) = 20
  AND COUNT(DISTINCT posicao_ranking) = 20
  AND COUNT(DISTINCT concat(tipo_entidade, ':', entidade_id)) = 20
  AND COUNT(DISTINCT coletado_em_utc) = 1
  AND COUNT(DISTINCT categoria_id) = 1
  AND SUM(
    CASE
      WHEN posicao_ranking BETWEEN 1 AND 20
       AND (
         (tipo_entidade = 'ITEM' AND entidade_id RLIKE '^MLB(U)?[0-9]+$')
         OR (tipo_entidade = 'PRODUCT' AND entidade_id RLIKE '^MLB[0-9]+$')
         OR (tipo_entidade = 'USER_PRODUCT' AND entidade_id RLIKE '^MLBU[0-9]+$')
       )
      THEN 0 ELSE 1
    END
  ) = 0,
  'Falha na validação das linhas candidatas da Silver.'
) AS verificacao_candidatos
FROM vw_ranking_mlb_silver_candidatos;

-- Eu crio apenas uma nova tabela gerenciada, sem tocar nas tabelas atuais de tendências.
CREATE TABLE IF NOT EXISTS marketplace.silver.rankings_mercado_mlb (
  categoria_id STRING NOT NULL,
  coletado_em_utc TIMESTAMP NOT NULL,
  posicao_ranking INT NOT NULL,
  tipo_entidade STRING NOT NULL,
  entidade_id STRING NOT NULL,
  snapshot_sha256 STRING NOT NULL,
  arquivo_origem STRING NOT NULL,
  ingerido_em_utc TIMESTAMP NOT NULL
)
USING DELTA
COMMENT 'Histórico de posições observadas em rankings MLB; não representa unidades vendidas ou faturamento';

-- Eu comparo as posições já persistidas com a fonte e bloqueio diferenças, mesmo com hash igual.
WITH existentes AS (
  SELECT categoria_id, coletado_em_utc, posicao_ranking, tipo_entidade, entidade_id, snapshot_sha256
  FROM marketplace.silver.rankings_mercado_mlb
  WHERE categoria_id = 'MLB432825'
    AND coletado_em_utc = to_timestamp('2026-12-08T17:04:26.294609+00:00')
),
candidatos AS (
  SELECT categoria_id, coletado_em_utc, posicao_ranking, tipo_entidade, entidade_id, snapshot_sha256
  FROM vw_ranking_mlb_silver_candidatos
),
diferencas AS (
  (SELECT * FROM existentes EXCEPT SELECT * FROM candidatos)
  UNION ALL
  (SELECT * FROM candidatos EXCEPT SELECT * FROM existentes)
)
SELECT assert_true(
  (SELECT COUNT(*) FROM existentes) = 0
  OR (
    (SELECT COUNT(*) FROM existentes) = 20
    AND (SELECT COUNT(DISTINCT posicao_ranking) FROM existentes) = 20
    AND (SELECT COUNT(*) FROM diferencas) = 0
  ),
  'Há linhas Silver parciais ou conflitantes para a mesma coleta.'
) AS verificacao_conflitos;

-- Eu insiro as 20 posições somente se ainda não existirem, preservando observações anteriores.
MERGE INTO marketplace.silver.rankings_mercado_mlb AS destino
USING vw_ranking_mlb_silver_candidatos AS origem
ON destino.categoria_id = origem.categoria_id
 AND destino.coletado_em_utc = origem.coletado_em_utc
 AND destino.posicao_ranking = origem.posicao_ranking
WHEN NOT MATCHED THEN INSERT (
  categoria_id,
  coletado_em_utc,
  posicao_ranking,
  tipo_entidade,
  entidade_id,
  snapshot_sha256,
  arquivo_origem,
  ingerido_em_utc
) VALUES (
  origem.categoria_id,
  origem.coletado_em_utc,
  origem.posicao_ranking,
  origem.tipo_entidade,
  origem.entidade_id,
  origem.snapshot_sha256,
  origem.arquivo_origem,
  current_timestamp()
);

-- Eu valido o total persistido e a ausência de posições duplicadas ao concluir.
SELECT
  categoria_id,
  coletado_em_utc,
  COUNT(*) AS posicoes_silver,
  COUNT(DISTINCT posicao_ranking) AS posicoes_distintas,
  COUNT(DISTINCT concat(tipo_entidade, ':', entidade_id)) AS entidades_distintas,
  MIN(snapshot_sha256) AS snapshot_sha256
FROM marketplace.silver.rankings_mercado_mlb
WHERE categoria_id = 'MLB432825'
  AND coletado_em_utc = to_timestamp('2026-12-08T17:04:26.294609+00:00')
GROUP BY categoria_id, coletado_em_utc;
