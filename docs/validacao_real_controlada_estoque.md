# Validação real controlada de anúncios e estoque

A Etapa 5 prepara uma amostra da conta configurada na Etapa 4. Ela reutiliza os segredos existentes do GitHub Actions e a leitura da última revisão OAuth confirmada no Databricks. A credencial permanece em memória e precisa ter mais de dez minutos de validade antes de cada sonda.

## Acionamento após aprovação

1. Abra **Actions → Testar API Precos - Somente Leitura → Run workflow**.
2. Selecione `etapa-5-validacao-estoque` em **Branch** e confira o commit aprovado.
3. Digite `AUTORIZO_SONDA_ESTOQUE_ETAPA_5` no campo `categoria` e clique uma vez em **Run workflow**.
4. Confira o relatório no job **Validar leitura de anúncios e estoque**, na etapa **Executar a amostra de anúncios e estoque**.

O job exige a primeira tentativa do acionamento manual. Mantenha desativadas a depuração HTTP, a gravação de chaves TLS e a captura externa de tráfego, cabeçalhos ou corpos. Os segredos usados são `MERCADO_LIVRE_SELLER_ID`, `DATABRICKS_HOST`, `DATABRICKS_TOKEN` e `CHAVE_CRIPTOGRAFIA_OAUTH`.

## Escopo e interpretação

| Sonda | Limite |
| --- | --- |
| Listagem | Um GET com `limit=1` e `offset=0`. Uma lista vazia encerra a amostragem. |
| Detalhe | Um GET para o anúncio retornado. A titularidade deve corresponder ao vendedor configurado. |
| Estoque por localização | Um GET para o User Product do anúncio ou, na falta dele, para o primeiro User Product válido das variações. |

O relatório mantém separadas a disponibilidade do anúncio, das variações e das localizações. `zero` representa uma quantidade informada igual a zero. `ausente` representa um campo omitido, uma lista vazia ou a ausência de User Product, conforme a seção do relatório. `indisponivel` indica que a informação não pôde ser validada. A ausência de User Product encerra a validação do anúncio sem chamar o endpoint de estoque.

Os estados de disponibilidade são apresentados sem somar quantidades de modelos ou localizações. Com mais de um User Product, o resultado de estoque cobre somente a amostra consultada. Cada resultado HTTP vale para a sua sonda, e um `200` compatível confirma apenas o formato da resposta observada. Identificadores, tokens, cabeçalhos e corpos das respostas ficam fora do relatório.
