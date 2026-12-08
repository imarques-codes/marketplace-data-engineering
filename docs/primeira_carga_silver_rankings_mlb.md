# Primeira carga Delta Silver — Rankings Mercado Livre Brasil

## Estado e objetivo

A Bronze real foi enviada e conferida no Volume com o hash `12b5595feaa8a2842c2c389eb08f3f58b37786f5f20a7deb3672c2ce01874959`. Esta branch prepara o **modelo Silver**, ainda sem execução no Databricks.

A nova tabela gerenciada proposta é **`marketplace.silver.rankings_mercado_mlb`**. Ela não substitui nem altera tabelas existentes de categorias e tendências. Cada linha representa **uma posição observada em determinada categoria e horário**, não uma venda.

## Roteiros preparados

- `databricks/sql/auditar_rankings_silver_mlb.sql` — auditoria somente leitura; verifica quantidade de arquivos, categoria, horário, hash e 20 posições. Espera `situacao_auditoria = VALIDADO`.
- `databricks/sql/criar_rankings_silver_mlb.sql` — proposta de criação e carga na nova tabela Delta, com validação dos dados e `MERGE` sem atualização nem exclusão.
- `tests/test_sql_rankings_silver_mlb.py` — testes estáticos offline de integridade e proteções nos arquivos SQL.

A tabela terá os campos `categoria_id`, `coletado_em_utc`, `posicao_ranking`, `tipo_entidade`, `entidade_id`, `snapshot_sha256`, `arquivo_origem`, `ingerido_em_utc`.

## Regra de idempotência

A chave lógica é a combinação `(categoria_id, coletado_em_utc, posicao_ranking)`. A carga insere somente posições ausentes. Antes de executar, verifica que não existam registros parciais ou divergentes para a mesma observação e compara os valores com o conjunto candidato.

Uma nova coleta de outro horário poderá gerar novas linhas mesmo quando os identificadores dos produtos se repetirem. O histórico não deverá ser deduplicado pelo produto sozinho.

## Sequência de validação

1. Executar os testes estáticos offline: `python -m unittest discover -s tests -p 'test_sql_rankings_silver_mlb.py' -q`.
2. Conferir o catálogo `marketplace` e o schema `silver` no workspace Databricks, incluindo permissões de leitura na Bronze e criação de tabela.
3. Executar **somente** `auditar_rankings_silver_mlb.sql` no Databricks SQL e confirmar o hash e o status `VALIDADO`.
4. Revisar os resultados e o roteiro de criação antes de autorizar qualquer `CREATE TABLE` ou `MERGE`.
5. Após autorização, executar a carga SQL de forma sequencial e conferir a presença das 20 posições; executar novamente apenas quando idempotência tiver sido validada.

**Nenhuma execução SQL ocorreu no Databricks nesta etapa.** Os testes offline não substituem a validação do parser SQL nem das permissões do workspace. A integração ao Job Medallion e ao Power BI continuará isolada.

Referências oficiais:
- https://docs.databricks.com/aws/en/sql/language-manual/functions/read_files
- https://docs.databricks.com/aws/en/sql/language-manual/delta-merge-into
- https://docs.databricks.com/aws/en/sql/language-manual/sql-ref-syntax-ddl-create-table-using

## Segurança de versão local

As alterações desta branch foram publicadas diretamente no GitHub. Fechar VS Code ou o navegador não exige novos commits. Para saber se há alterações **locais** ainda não enviadas, verificar `git status`; não fazer `git add .` indiscriminadamente.
