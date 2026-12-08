# Preparação Bronze e Silver para rankings reais do Mercado Livre Brasil

## Evidência de origem

A execução bem-sucedida do GitHub Actions nº **16**, run ID `48113704484`, publicou o artefato `snapshot-ranking-mlb` com o arquivo `ranking_MLB432825_20261208_170426_294609.json`. A amostra contém 20 posições do ranking oficial da categoria `MLB432825`, coletadas em 2026-12-08 às 17:04:26 UTC.

Esta etapa não amplia a cobertura: continua sendo **uma observação de uma categoria**, sem volumes vendidos, preços ou faturamento.

## Objetivo e esquema

O módulo `src/ingestao/preparar_rankings_medallion.py` valida o JSON original e prepara dois arquivos **locais**, sem usar o Databricks:

- `bronze/ranking_MLB432825_20261208_170426_294609.json`: bytes originais do snapshot, sem transformações.
- `silver_preparado/ranking_MLB432825_20261208_170426_294609.jsonl`: linhas normalizadas em JSON Lines.

Cada linha Silver preparada possui:

| Coluna | Significado |
| --- | --- |
| `categoria_id` | Categoria oficial consultada |
| `coletado_em_utc` | Instante da observação do ranking |
| `entidade_id` | Identificador retornado pela API, sem assumir que todos são anúncios |
| `tipo_entidade` | `ITEM`, `PRODUCT` ou `USER_PRODUCT` |
| `posicao_ranking` | Posição publicada, entre 1 e 20 |
| `snapshot_sha256` | Identificador de conteúdo para auditoria e idempotência |

O validador rejeita divergências entre nome do arquivo, categoria e data; formatos inválidos; posições ou identificadores duplicados; tipos incompatíveis; contagens erradas; JSON com chaves repetidas e arquivos acima de 64 KiB.

A gravação local não sobrescreve arquivos existentes. Reexecutar exatamente o mesmo snapshot preserva os bytes e o conteúdo normalizado.

## Execução manual de preparação

1. Abra **Actions → Testar API Precos - Somente Leitura → Run workflow**.
2. Escolha a branch `feature/rankings-bronze-silver`.
3. No campo `categoria`, informe `AUTORIZO_PREPARAR_RANKINGS_BRONZE_SILVER_V1`.
4. Inicie uma execução. O job específico **Preparar Bronze e Silver de rankings sem Databricks** executará os testes offline.
5. Após os testes, a ação recuperará o artefato da execução `48113704484`, preparará os arquivos e publicará `rankings-bronze-silver-preparados` com retenção de sete dias.

A etapa exige a primeira tentativa do despacho. Não usa segredos, não consulta a API do Mercado Livre, não renova OAuth e **não executa escrita no Databricks**. A branch `main` e a pipeline Medallion atual ficam inalteradas.

## Próximas verificações antes da integração remota

- Conferir o artefato preparado e os 20 registros da amostra real.
- Definir o novo caminho de Bronze dos rankings no Volume existente, sem modificar `categorias`, `tendencias` ou o diretório `_controle_oauth`.
- Implementar transferência idempotente da Bronze somente mediante autorização manual separada.
- Criar tabela Silver isolada e carregamento incremental por `snapshot_sha256`, preservando histórico.
- Criar indicadores Gold somente após múltiplas observações, distinguindo ranking ausente de saída comprovada.
- Integrar o Power BI apenas depois da validação de dados e cobertura.

**Importante:** arquivos `silver_preparado` ainda não são uma tabela Delta Silver no Databricks. O fluxo atual produz arquivos de staging revisáveis e não altera dados em produção.
