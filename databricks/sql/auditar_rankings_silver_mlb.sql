-- Eu audito o arquivo real da Bronze sem criar ou alterar tabelas no Databricks.
-- Eu espero 1 arquivo, 20 posições e o hash validado na carga original.
WITH arquivo_bronze AS (
  SELECT
    sha2(content, 256) AS snapshot_sha256,
    from_json(
      CAST(content AS STRING),
      'STRUCT<fonte:STRING,recurso:STRING,site:STRING,categoria_id:STRING,coletado_em_utc:STRING,cobertura:STRING,quantidade_registros:INT,dados:ARRAY<STRUCT<id:STRING,tipo:STRING,posicao:INT>>>'
    ) AS documento
  FROM read_files(
    '/Volumes/marketplace/bronze/arquivos_brutos/mercado_livre/rankings/ranking_MLB432825_20261208_170426_294609.json',
    format => 'binaryFile'
  )
)
SELECT
  COUNT(*) AS arquivos_encontrados,
  MAX(snapshot_sha256) AS snapshot_sha256,
  MAX(documento.categoria_id) AS categoria_id,
  MAX(documento.coletado_em_utc) AS coletado_em_utc,
  MAX(documento.quantidade_registros) AS quantidade_declarada,
  MAX(size(documento.dados)) AS posicoes_no_json,
  CASE
    WHEN COUNT(*) = 1
     AND MAX(snapshot_sha256) = '12b5595feaa8a2842c2c389eb08f3f58b37786f5f20a7deb3672c2ce01874959'
     AND MAX(documento.fonte) = 'mercado_livre'
     AND MAX(documento.recurso) = 'mais_vendidos_por_categoria'
     AND MAX(documento.site) = 'MLB'
     AND MAX(documento.categoria_id) = 'MLB432825'
     AND MAX(documento.coletado_em_utc) = '2026-12-08T17:04:26.294609+00:00'
     AND MAX(documento.quantidade_registros) = 20
     AND MAX(size(documento.dados)) = 20
    THEN 'VALIDADO'
    ELSE 'REPROVADO'
  END AS situacao_auditoria
FROM arquivo_bronze;
