# Inteligência de mercado — Mercado Livre Brasil

## Objetivo

Analisar **categorias, tendências, rankings e produtos do marketplace**, sem exigir anúncios ou vendas da conta autenticada. A rota `/users/{seller_id}/items/search` é voltada a anúncios do vendedor; não é uma fonte de abrangência de mercado.

## Fontes e limitações

| Fonte | O que observamos | Limitação |
| --- | --- | --- |
| `/sites/MLB/categories` | Categorias brasileiras | Não representa todos os anúncios |
| `/trends/MLB` | Tendências populares | Não informa volume absoluto de pesquisas ou vendas |
| `/highlights/MLB/category/{category_id}` | Até 20 posições por categoria | Não informa unidades vendidas ou faturamento |
| `/products/{product_id}` | Dados de catálogo para um PRODUCT acessível | Não representa todas as ofertas |
| `/items/{item_id}` | Detalhe de ITEM quando acessível | A disponibilidade depende do recurso |

A API de ranking é documentada para categorias folha, sem subcategorias. A resposta pode conter `ITEM`, `PRODUCT` e `USER_PRODUCT`; identificadores `MLBU` também aparecem em exemplos oficiais de `ITEM`. A classificação por `type` prevalece sobre o prefixo.

## Primeira implementação nesta branch

O módulo `src/ingestao/consultar_rankings_mercado.py` oferece:

1. Consulta de uma categoria por GET, com Access Token e cliente HTTP fornecidos pelo chamador, sem renovar OAuth.
2. Validação de metadados `BEST_SELLER`, categoria, tipos, identificadores e posições.
3. Tratamento sanitizado dos códigos HTTP 401, 403, 404 e 429, sem imprimir credenciais ou respostas brutas.
4. Snapshot JSON com categoria, UTC, tipo, posição e limite de cobertura, persistido somente por chamada explícita.
5. Testes offline que não exigem anúncios próprios, Databricks ou GitHub Actions.

**Nesta entrega não há execução real, agendamento, integração ao Databricks ou alteração do pipeline da main.** O retorno `resposta_validada` deverá ser confirmado posteriormente por uma sonda específica, antes de disponibilizar dados reais do ranking.

## Evolução controlada

- Identificar categorias folha a partir da árvore oficial e registrar a cobertura das categorias pesquisadas.
- Preparar teste manual isolado de uma categoria folha com credencial vigente, limitando requisições.
- Validar contratos de `PRODUCT`, `ITEM` e `USER_PRODUCT` antes de enriquecer os dados.
- Acrescentar snapshots históricos ao Medallion apenas após validação independente.
- Calcular entrada, saída, permanência e mudança de posição, distinguindo ausência de ranking de saída real.

Não interpretar posição como quantidade vendida, preço, faturamento ou cobertura integral do Mercado Livre.

## Referência oficial

- [Mais vendidos no Mercado Livre](https://developers.mercadolivre.com.br/pt_br/escolha-tipo-de-servico/mais-vendidos-no-mercado-livre)
- [Documentação oficial das APIs](https://developers.mercadolivre.com.br/pt_br/api-docs-pt-br)

## Sonda real isolada de rankings — aguardando autorização

A branch `feature/inteligencia-mercado-mlb` contém o job **Validar ranking de mercado MLB** no workflow `Testar API Precos - Somente Leitura`. O job não é iniciado por push e não está agendado.

1. Abra **Actions → Testar API Precos - Somente Leitura → Run workflow**.
2. Selecione a branch `feature/inteligencia-mercado-mlb`.
3. No campo `categoria` do acionador compartilhado, informe exatamente `AUTORIZO_RANKING_MERCADO_MLB_V1`.
4. Acione uma única execução e confira primeiro a etapa **Validar testes offline de rankings**.
5. Consulte **Executar uma sonda de ranking MLB** e compartilhe somente a saída JSON sanitizada.

A categoria fixa de teste é `MLB432825`, exemplo oficial do Mercado Livre. O literal do campo `categoria` funciona como autorização manual específica e não é encaminhado à API.

A sonda usa o Access Token da última revisão OAuth confirmada no Databricks, sem renová-lo. Exige mais de dez minutos de validade, desabilita proxies, redirecionamentos e retentativas, e limita a consulta de mercado a **um único GET**: `/highlights/MLB/category/MLB432825`. Nenhum snapshot ou recurso de produção é gravado nesta execução.

O retorno agrega `situacao`, `codigo_http`, `resposta_compativel`, `quantidade_posicoes` e contagem dos tipos `ITEM`, `PRODUCT` e `USER_PRODUCT`. Não registra tokens, identificadores individuais ou corpos HTTP.

Uma resposta `resposta_validada` com HTTP `200` comprova somente essa categoria e esse momento. `ranking_indisponivel`, `acesso_negado`, `token_expirado` e `resposta_incompativel` exigem diagnóstico antes de qualquer nova tentativa. Não use **Re-run jobs** nem repita a sonda automaticamente.
