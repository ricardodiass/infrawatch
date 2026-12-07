# InfraWatch

Plataforma de monitoramento de infraestrutura desenvolvida com Python.

O objetivo é monitorar servidores Linux, disponibilidade de serviços HTTP/HTTPS e validade de certificados digitais.

## Objetivos

- Coletar métricas de CPU, memória RAM e disco.
- Monitorar disponibilidade e tempo de resposta de serviços.
- Acompanhar validade e vencimento de certificados TLS.
- Expor métricas para o Prometheus.
- Disponibilizar dashboards e alertas no Grafana.
- Gerenciar inventário por uma API FastAPI.

## Tecnologias

- Python 3.12+
- FastAPI
- PostgreSQL
- SQLAlchemy e Alembic
- Prometheus e Grafana
- psutil
- Docker Compose
- Pytest e Ruff
- GitHub Actions

## Arquitetura

O projeto será dividido em três componentes:

1. API: gerenciamento de servidores, serviços e certificados.
2. Agente Python: coleta de métricas dos servidores Linux.
3. Monitoramento: verificações HTTP/HTTPS e exposição de métricas.

O PostgreSQL armazenará informações de inventário e configuração. O Prometheus será responsável pelas séries temporais e o Grafana pela visualização dos indicadores.

As decisões arquiteturais estão documentadas em `docs/adr/`.

## Requisitos

- Python 3.12 ou superior.
- Git.
- PostgreSQL para utilizar o endpoint de prontidão da aplicação.

## Instalação local

Clone o repositório: `git clone https://github.com/ricardodiass/infrawatch.git`

Entre na pasta: `cd infrawatch`

Crie o ambiente virtual: `python3.12 -m venv .venv`

Instale as dependências: `.venv/bin/python -m pip install -e ".[dev]"`

Copie as configurações: `cp .env.example .env`

Edite o arquivo `.env` e configure a variável `DATABASE_URL` para apontar para seu PostgreSQL.

## Executar a API

Inicie a aplicação com:

`.venv/bin/uvicorn app.main:app --reload`

Endpoints disponíveis:

| Endpoint | Finalidade |
|---|---|
| `/health` | Verificar se a aplicação está ativa |
| `/health/ready` | Verificar se o banco está acessível |
| `/docs` | Documentação interativa da API |

## Testes e qualidade

- Testes: `.venv/bin/pytest -q --tb=short`
- Ruff: `.venv/bin/ruff check app agent tests`
- Formatação: `.venv/bin/ruff format --check app agent tests`

Os testes de integração utilizam SQLite em memória quando apropriado.

## Integração contínua

O GitHub Actions executa instalação das dependências, verificação de formatação, análise estática com Ruff e testes automatizados com Pytest.

## Segurança

- Segredos devem ser fornecidos por variáveis de ambiente.
- Arquivos `.env` não devem ser enviados ao Git.
- O agente deve coletar somente métricas autorizadas.
- Chaves privadas de certificados não devem ser armazenadas.
- A API não deve executar comandos arbitrários nos servidores monitorados.

## Estado do projeto

Em desenvolvimento. A configuração inicial, a conexão SQLAlchemy, os endpoints de saúde, os testes e a integração contínua estão implementados.

As próximas etapas incluem o agente Linux, monitoramento HTTP/HTTPS, verificação de certificados e integração com Prometheus e Grafana.

## Autor

Ricardo Germano Dias

- GitHub: https://github.com/ricardodiass
- LinkedIn: https://www.linkedin.com/in/ricardo-dias-b99040325/
