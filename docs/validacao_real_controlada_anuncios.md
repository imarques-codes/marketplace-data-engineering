# Primeira validação real de leitura de anúncios

O job **Validar leitura de anúncios do vendedor** está na branch `etapa-4-validacao-anuncios`. Ele usa o acionador manual de **Testar API Precos - Somente Leitura**, que o GitHub Actions já reconhece na branch padrão. A condição do job de preços continua restrita à `main`. A sonda de anúncios tem fila própria, aceita apenas a primeira tentativa de um acionamento e exige uma confirmação literal.

## Preparação após autorização

1. No GitHub, abra **Settings → Secrets and variables → Actions → Repository secrets**. Confira que `DATABRICKS_TOKEN` e `CHAVE_CRIPTOGRAFIA_OAUTH` correspondem ao armazenamento criptografado já existente. A credencial do Databricks deve ter acesso de leitura ao diretório de controle OAuth.
2. Configure `DATABRICKS_HOST` com a URL HTTPS do workspace Databricks existente e `MERCADO_LIVRE_SELLER_ID` com o ID numérico do vendedor autorizado. Use o campo de segredos para os dois valores. O job recebe esses valores em memória durante a etapa da sonda.
3. Mantenha desativadas a depuração do runner, a depuração HTTP, a gravação de chaves TLS por `SSLKEYLOGFILE` e a captura externa de tráfego, cabeçalhos ou corpos. A sonda exige conectividade HTTPS direta com o workspace aprovado e o host oficial do Mercado Livre.

## Acionamento manual após aprovação da consulta

1. Abra **Actions → Testar API Precos - Somente Leitura → Run workflow**.
2. Em **Branch**, selecione `etapa-4-validacao-anuncios` e confira que a revisão publicada foi aprovada.
3. No campo `categoria`, informe exatamente `AUTORIZO_SONDA_ANUNCIOS_ETAPA_4`. Na branch da Etapa 4, esse campo do acionador existente serve como confirmação literal da sonda.
4. Clique uma vez em **Run workflow**. Abra o job **Validar leitura de anúncios do vendedor** e a etapa **Executar uma sonda de anúncios** para conferir o resultado.

## Alcance da consulta

O processo lê a última revisão confirmada do armazenamento OAuth e descriptografa seu arquivo em memória. A leitura do Databricks usa as operações GET do projeto, com redirecionamentos bloqueados no processo da sonda. O Access Token precisa ter mais de dez minutos de validade no momento da verificação. Token vencido, próximo do vencimento ou com metadados inválidos encerra a execução antes da API do Mercado Livre.

A única rota do Mercado Livre é `GET /users/{seller_id}/items/search` com `limit=1` e `offset=0`. A sonda reaproveita o cliente de leitura, que bloqueia redirecionamentos e retentativas. O resultado da etapa contém `recurso`, `situacao`, `codigo_http` e `resposta_compativel`. Um `200` com `resposta_validada` confirma a compatibilidade da amostra. Uma lista vazia no formato esperado também é compatível.
