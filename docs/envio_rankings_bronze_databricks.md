# Envio controlado de rankings ao Volume Bronze do Databricks

## Objetivo e evidência

A execução nº 16 (run ID `48113704484`) capturou 20 posições reais da categoria `MLB432825` e publicou o artefato `snapshot-ranking-mlb`.

Nesta etapa eu envio **exatamente o mesmo arquivo original**, sem nenhuma nova consulta ao Mercado Livre, ao diretório isolado do Volume:

```text
/Volumes/marketplace/bronze/arquivos_brutos/mercado_livre/rankings/ranking_MLB432825_20261208_170426_294609.json
```

O SHA-256 imutável esperado é:

```text
12b5595feaa8a2842c2c389eb08f3f58b37786f5f20a7deb3672c2ce01874959
```

A ingestão recusa arquivos com hash divergente ou esquema inválido. O JSON contém identificadores, tipos, posições, categoria e instante da coleta. Não contém quantidade vendida, faturamento nem preços.

## Proteções implementadas

- Requer acionamento manual `workflow_dispatch`, primeira tentativa, branch e código de autorização exatos.
- Exige o workspace Databricks autorizado e utiliza apenas `DATABRICKS_HOST` e `DATABRICKS_TOKEN` do GitHub Secrets.
- Não lê, renova ou modifica as credenciais OAuth do Mercado Livre.
- Desabilita proxies e redirecionamentos; não imprime tokens nem detalhes de exceções HTTP.
- Antes de gravar, faz GET remoto: se já existir arquivo com bytes idênticos, retorna `ja_existia_identico`; se o conteúdo divergir, bloqueia sem sobrescrever.
- Se o arquivo estiver ausente, cria somente o diretório `rankings` e faz PUT do JSON com `overwrite=false`, seguido de GET para conferir os bytes gravados.
- Não remove, altera ou reprocessa arquivos de `categorias`, `tendencias` ou `_controle_oauth`.
- Não cria tabelas Delta, não executa o Job Medallion e não altera a `main`.

A Files API 2.0 do Databricks documenta `PUT /api/2.0/fs/directories{directory_path}`, `PUT /api/2.0/fs/files{file_path}?overwrite=false` e `GET /api/2.0/fs/files{file_path}`. O parâmetro `overwrite=false` é obrigatório: sua omissão poderia sobrescrever arquivos existentes.

## Execução manual autorizada

1. Acesse **Actions → Testar API Precos - Somente Leitura → Run workflow**.
2. Selecione `feature/rankings-bronze-databricks`.
3. No campo `categoria`, informe exatamente `AUTORIZO_ENVIO_BRONZE_RANKINGS_V1`; este texto é uma autorização, não um ID de categoria.
4. Execute uma única vez. O job **Enviar snapshot verificado para Bronze Databricks** realizará 8 testes de preparação, 12 testes de envio, download do snapshot da execução nº 16, validação de integridade e upload controlado.
5. Envie somente o JSON de resultado da etapa **Enviar exclusivamente snapshot para Volume Bronze**.

Situações de sucesso são `enviado_verificado` ou `ja_existia_identico`. Falhas como `envio_nao_confirmado`, `verificacao_remota_incompativel` e `consulta_remota_indisponivel` exigem inspeção; **não repetir automaticamente**.

## Escopo que ainda não foi executado

Esta etapa não integra o arquivo à tabela Silver nem à Gold. Após confirmar o objeto no Volume, o passo seguinte será desenvolver a ingestão Delta Silver isolada, com idempotência, auditoria e testes de reprocessamento; somente depois serão construídos indicadores históricos no Gold e painéis no Power BI.

Referência: https://docs.databricks.com/api/files/v2/upload-file
