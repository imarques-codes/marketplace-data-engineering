# Marketplace Data Engineering & Analytics

**Pipeline automatizado de Engenharia de Dados e Analytics para análise de tendências do Mercado Livre Brasil.**

Projeto de portfólio desenvolvido para implementar uma arquitetura de dados ponta a ponta, desde a integração com APIs REST até a construção de modelos analíticos e dashboards no Power BI.

O projeto combina engenharia de dados, processamento incremental, governança, observabilidade e inteligência de mercado, utilizando dados reais disponibilizados pela API do Mercado Livre.

## 1. Arquitetura da solução

**API Mercado Livre → Python → Bronze → Silver → Gold → Power BI**

A solução utiliza uma arquitetura Medallion no Databricks:

| Camada | Responsabilidade |
|---|---|
| Ingestão | Autenticação OAuth, consultas à API e persistência dos dados recebidos |
| Bronze | Preservação dos arquivos JSON originais e metadados das coletas |
| Silver | Tratamento, normalização, validação e estruturação |
| Gold | Modelos analíticos para consumo e visualização |
| Experimentos | Enriquecimento de categorias, triagem e auditoria |
| Power BI | Exploração histórica de tendências e movimentações |

O código Python é versionado no GitHub. O projeto também utiliza automação e monitoramento para apoiar a execução recorrente dos processos.

## 2. Tecnologias utilizadas

| Tecnologia | Aplicação |
|---|---|
| Python | Ingestão, autenticação, integração e validação |
| APIs REST | Coleta de informações do Mercado Livre |
| OAuth 2.0 | Autenticação e renovação de credenciais |
| Databricks | Processamento e ambiente analítico |
| PySpark | Transformação e preparação dos dados |
| Delta Lake | Armazenamento e cargas incrementais |
| SQL | Modelagem, indicadores, validações e views |
| GitHub Actions | Automação de processos |
| Power BI | Modelagem semântica e dashboards |
| Git / GitHub | Versionamento e rastreabilidade do código |

## 3. Engenharia de dados

### Ingestão e armazenamento

A ingestão consulta recursos da API do Mercado Livre e preserva as respostas em arquivos JSON com metadados de rastreabilidade.

A arquitetura foi desenvolvida para manter o histórico de coletas, evitando sobrescrever informações anteriores.

### Processamento incremental

O projeto utiliza processamento das coletas históricas e operações incrementais para manter os conjuntos de dados analíticos.

As cargas experimentais de categorias utilizam `MERGE` no Delta Lake. Testes demonstraram que reexecutar a mesma carga não produz novas inserções quando os registros já existem.

### Transformações e modelagem

O ambiente Databricks contém tabelas e views destinadas à análise de tendências, incluindo:

- Histórico dos termos monitorados.
- Movimentações entre coletas consecutivas.
- Entradas e saídas de termos.
- Alterações de posição.
- Persistência e presença histórica.
- Resumos executivos e evolução temporal.

As comparações respeitam a ordem real das coletas, sem presumir que cada coleta corresponde a um dia distinto.

## 4. Resultados analíticos

**Referência histórica validada em 30/11/2026.**

| Indicador | Resultado |
|---|---:|
| Coletas de tendências | 14 |
| Registros históricos de tendências | 700 |
| Termos históricos distintos | 63 |
| Termos presentes na última coleta | 50 |
| Comparações consecutivas | 13 |
| Comparações com alterações | 2 |
| Comparações sem alterações | 11 |

Esses resultados descrevem o histórico disponível na data de referência. Novas coletas podem alterar os indicadores.

**Limitação importante:** a API de tendências não fornece, nesses dados, volumes exatos de pesquisas, unidades vendidas ou faturamento. As posições representam ordenação nas listas de tendências monitoradas e não devem ser interpretadas como ranking de vendas.

## 5. Enriquecimento de categorias

Foi desenvolvida uma camada experimental para associar termos monitorados a categorias sugeridas pela API do Mercado Livre.

O processo utiliza:

1. Identificação dos termos históricos ainda sem sugestões.
2. Triagem dos termos aptos à consulta.
3. Consulta ao preditor de categorias.
4. Recuperação da hierarquia oficial da categoria.
5. Persistência em JSON e Delta Lake.
6. Revisão e auditoria das classificações.

**Resultados do experimento inicial:**

| Indicador | Quantidade |
|---|---:|
| Termos com sugestões | 6 |
| Candidatos armazenados | 16 |
| Categorias principais cadastradas | 32 |

A solução preserva a ordem das sugestões e separa a classificação automática da decisão manual.

Por exemplo, o preditor retornou inicialmente **Cadernos** para o termo `notebook`, enquanto **Notebooks** apareceu como terceira alternativa. Esse caso demonstra por que a validação semântica é necessária antes de usar as categorias em relatórios.

As categorias aprovadas referem-se à associação do termo pesquisado, não à classificação comprovada de todos os anúncios relacionados.

## 6. Analytics e Power BI

O Power BI utiliza dados analíticos do Databricks para explorar o comportamento histórico das tendências do Mercado Livre.

O painel experimental **Radar de Mercado** contempla:

- Movimentações por data de coleta.
- Identificação dos termos envolvidos nas mudanças.
- Entradas, saídas e alterações de posição.
- Deslocamentos positivos e negativos nas posições.
- Novidades observadas que permanecem nas listas.
- Referência temporal da última coleta.

As análises foram construídas para permitir investigação e interpretação dos movimentos, sem apresentar posições como volumes de vendas.

O projeto também possui um modelo publicado no Power BI Service, com integração ao Databricks e atualização programada.

## 7. Qualidade, governança e observabilidade

Entre os controles implementados e validados estão:

- Verificação de estruturas e campos obrigatórios.
- Identificação de duplicidades.
- Validação de arquivos JSON antes da carga.
- Cargas Delta idempotentes.
- Controle de termos aptos ao enriquecimento.
- Registro de status de validação.
- Histórico experimental de auditoria das decisões.
- Preservação dos dados brutos para rastreabilidade.
- Monitoramento das execuções do pipeline.

O enriquecimento experimental permanece separado das tabelas e rotinas de produção.

## 8. Evoluções planejadas

As próximas etapas incluem ampliar a cobertura do enriquecimento de categorias, consolidar a governança das classificações e aprofundar os painéis analíticos.

Também está prevista a investigação de dados de anúncios e preços, respeitando as permissões e limitações das APIs.

Um ranking de produtos vendidos somente será apresentado quando houver fonte apropriada para sustentar essa métrica.

## 9. Competências demonstradas

O projeto demonstra aplicação prática de Engenharia de Dados e Analytics em:

- Integração e autenticação de APIs.
- Arquitetura Medallion.
- Persistência e processamento incremental.
- Modelagem analítica e SQL.
- Automação de pipelines.
- Qualidade e governança de dados.
- Construção de dashboards.
- Versionamento e documentação técnica.

---

**Status:** projeto funcional em evolução contínua, com pipeline principal implementado, histórico analítico disponível e enriquecimento comercial em desenvolvimento.