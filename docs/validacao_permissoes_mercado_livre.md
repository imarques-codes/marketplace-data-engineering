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
| `200` | `resposta_validada` quando o módulo aceita o conteúdo da amostra. Um corpo incompatível gera `resposta_incompativel`. |
| `204` | Resposta sem conteúdo. É compatível para vínculos de envio na Hosted View e insuficiente para confirmar acesso a dados. |
| `401` | Autenticação recusada. |
| `403` | Acesso recusado para a combinação de conta e recurso. |
| `404` | Recurso indisponível para a chamada. O código pode refletir ausência do recurso ou sua visibilidade. |
| `429` | Limite atingido. A sonda para no primeiro retorno. |

Um `200` em anúncio público confirma que a amostra respondeu em formato compatível. A comprovação de uma permissão privada exige uma amostra com acesso restrito e a verificação da autorização correspondente.

## Proteção do transporte e dos relatórios

Uma sonda faz no máximo um GET, com TLS verificado e rota fixa. Se o `debuglevel` de uma conexão HTTP estiver acima de zero ou algum logger do `urllib3` puder emitir `DEBUG`, a sonda retorna `depuracao_http_ativa`. A verificação considera níveis herdados do logger raiz e se repete imediatamente antes do envio.

O relatório contém apenas o tipo de recurso, o status HTTP, a situação e a compatibilidade. Detalhes de pedidos e envios podem trazer campos de compradores no corpo recebido pela API. A sonda usa esse corpo em memória para aplicar as validações existentes e fecha a resposta antes de devolver o relatório.

Para uma futura execução autorizada, mantenha desativadas a depuração do transporte e a captura externa de tráfego, cabeçalhos ou corpos. A sonda verifica a configuração de depuração do próprio processo. Ferramentas externas de observabilidade e de captura devem ser verificadas separadamente. O adaptador usa conexão direta e depende de uma rota de saída aprovada para o host oficial.
