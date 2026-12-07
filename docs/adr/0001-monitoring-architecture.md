# ADR 0001 — Arquitetura de monitoramento

- Status: Aceita
- Data: 2026-12-07

## Contexto

O InfraWatch precisa monitorar servidores Linux, disponibilidade de serviços
e validade de certificados digitais.

## Decisão

A aplicação será dividida em três componentes:

1. API FastAPI: gerenciamento de servidores, serviços e certificados.
2. Agente Python: coleta de métricas dos servidores Linux.
3. Monitoramento: verificações HTTP/HTTPS e certificados TLS.

## Persistência e observabilidade

- PostgreSQL: inventário, configurações e metadados.
- Prometheus: coleta e armazenamento de métricas.
- Grafana: dashboards e alertas.

O agente utilizará psutil e prometheus-client.

## Segurança

- Coletar somente métricas de servidores autorizados.
- Não armazenar chaves privadas de certificados.
- Não executar comandos arbitrários recebidos pela API.
- Manter segredos fora do repositório.

## Consequências

Os componentes poderão ser desenvolvidos e testados separadamente.
A API não ficará responsável pelo armazenamento de séries temporais.
Docker Compose facilitará a execução do ambiente local.

## Alternativas rejeitadas

- PostgreSQL para todas as métricas: mistura inventário relacional
  com séries temporais.
- API e coleta no mesmo processo: reduz o isolamento entre componentes.
