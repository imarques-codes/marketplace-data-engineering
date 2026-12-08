# Validação controlada de permissões do Mercado Livre

Cada chamada a `validar_permissao`, em `src/ingestao/validar_permissoes_mercado_livre.py`, prepara uma única sonda. Por padrão, ela devolve `aguardando_autorizacao` antes de criar o transporte HTTP. Os testes automatizados substituem o adaptador HTTP por um simulado.

## Escopo para uma autorização posterior

| Recurso | Identificador a aprovar previamente | Entradas adicionais |
| --- | --- | --- |
| `anuncios` | Vendedor | Uma página de até um resultado. |
| `anuncio` | Anúncio MLB | `vendedor_id` para conferir a titularidade. Inclui disponibilidade e variações. |
| `estoque` | User Product MLBU | ID de um User Product conhecido da conta. |
| `pedidos` | Vendedor | `periodo` com limites em horas inteiras, dentro da retenção. Uma página de até um resultado. |
| `pedido` | Pedido | `vendedor_id` para conferir a titularidade. |
| `envios_pedido` | Pedido | Consulta os vínculos na Hosted View. |
| `envio` | Envio | ID de um envio conhecido da conta. |
| `visitas` | Anúncio MLB | `periodo` de dias inteiros em UTC, com até 150 dias. |

Depois da aprovação do operador para o recurso, a conta e o identificador escolhidos, o chamador pode fornecer `autorizacao_explicita=True` e receber o Access Token vigente pelo parâmetro `token_acesso`. Esse parâmetro de autorização é uma trava local. A aprovação do operador fica a cargo da etapa posterior. O token deve ser entregue em memória por um meio aprovado, fora do terminal, de arquivos e de argumentos de linha de comando. Uma resposta 401 encerra a execução da sonda.

## Interpretação

| HTTP | Resultado |
| --- | --- |
| `200` | Acesso observado e compatibilidade confirmada quando o módulo de consulta aceita a resposta. Um corpo incompatível gera `resposta_incompativel`. |
| `204` | Resposta sem conteúdo. É compatível para vínculos de envio na Hosted View e insuficiente para confirmar acesso a dados. |
| `401` | Autenticação recusada. |
| `403` | Acesso recusado para a combinação de conta e recurso. |
| `404` | Recurso indisponível para a chamada. O código pode refletir ausência do recurso ou sua visibilidade. |
| `429` | Limite atingido. A sonda para no primeiro retorno. |

Uma sonda faz no máximo um GET, com TLS verificado e rota fixa. O relatório contém apenas o tipo de recurso, o status HTTP, a situação e a compatibilidade. Um 200 vale para a amostra escolhida. Anúncios que já sejam públicos podem responder mesmo que outros recursos exijam permissões adicionais.

Detalhes de pedidos e envios podem trazer campos de compradores no corpo recebido pela API. A sonda usa esse corpo em memória para aplicar as validações existentes e fecha a resposta antes de devolver o relatório. Na futura execução, mantenha desativados os logs de depuração do transporte e a captura de tráfego ou de corpos por ferramentas de observabilidade. A execução também depende de uma rota de saída aprovada para o host oficial, pois o adaptador usa uma conexão direta.
