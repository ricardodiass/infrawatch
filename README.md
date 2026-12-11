# InfraWatch

Plataforma de monitoramento de infraestrutura desenvolvida em Python.

O InfraWatch monitora recursos de servidores Linux e disponibilidade de serviços HTTP/HTTPS, disponibilizando métricas, dashboards e alertas.

## Funcionalidades

- Coleta de CPU, memória RAM, armazenamento e uptime.
- Inventário de serviços monitorados.
- API REST para cadastro, consulta, atualização e exclusão.
- Autenticação da API por chave (API Key).
- Monitoramento HTTP/HTTPS com intervalos individuais.
- Verificação de disponibilidade, código HTTP e latência.
- Validação TLS e proteção contra SSRF.
- Exportação de métricas para Prometheus.
- Dashboards provisionados automaticamente no Grafana.
- Alertas de disponibilidade, latência, CPU, memória e disco.
- Notificações de disparo e resolução pelo Discord.
- Migrations gerenciadas pelo Alembic.

## Tecnologias

- Python 3.12+
- FastAPI e Uvicorn
- Pydantic v2
- SQLAlchemy 2 e Alembic
- PostgreSQL
- HTTPX e psutil
- Prometheus
- Grafana
- Alertmanager
- Docker Compose
- Pytest e Ruff
- GitHub Actions

## Arquitetura

O projeto possui três componentes principais:

1. **API:** gerenciamento autenticado do inventário de serviços.
2. **Agente:** coleta de métricas Linux e execução periódica das verificações HTTP/HTTPS.
3. **Monitoramento:** armazenamento de séries temporais, dashboards e distribuição de alertas.

O PostgreSQL armazena o inventário. O Prometheus coleta as métricas. O Grafana apresenta os dashboards e o Alertmanager encaminha notificações ao Discord.

As decisões arquiteturais estão documentadas em `docs/adr/`.

## Requisitos

- Linux.
- Python 3.12 ou superior.
- Docker e Docker Compose.
- Git.
- OpenSSL.
- PostgreSQL 16.
- Webhook Discord para notificações.

## Instalação

Clone o repositório:

    git clone https://github.com/ricardodiass/infrawatch.git
    cd infrawatch

Crie o ambiente virtual e instale as dependências:

    python3.12 -m venv .venv
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/pip install -e ".[dev]"

Crie o arquivo de configuração:

    cp .env.example .env
    chmod 600 .env

Configure no `.env` as credenciais reais do PostgreSQL e Grafana. Ajuste também `ALERTMANAGER_UID` e `ALERTMANAGER_GID` para os valores de `id -u` e `id -g`.

Gere e grave uma chave forte diretamente no `.env` (o valor não será exibido no terminal):

    API_KEY="$(openssl rand -hex 32)"
    sed -i '/^API_KEY=/d' .env
    printf 'API_KEY=%s\\n' "$API_KEY" >> .env
    unset API_KEY

Não utilize os valores fictícios do arquivo de exemplo. Não compartilhe nem versione a chave gerada.

## PostgreSQL

Exemplo de instalação local com Docker:

    DB_PASSWORD="$(openssl rand -hex 24)"

    docker run -d \
      --name infrawatch-db \
      --restart unless-stopped \
      -e POSTGRES_DB=infrawatch \
      -e POSTGRES_USER=infrawatch \
      -e POSTGRES_PASSWORD="$DB_PASSWORD" \
      -p 127.0.0.1:5435:5432 \
      -v infrawatch_pgdata:/var/lib/postgresql/data \
      postgres:16

Configure a variável `DATABASE_URL` no `.env`, utilizando a senha gerada.

Aplique as migrations:

    .venv/bin/alembic upgrade head

## Configuração do monitoramento

Configure as seguintes variáveis no `.env`:

| Variável | Finalidade |
|---|---|
| `DATABASE_URL` | Conexão PostgreSQL |
| `API_KEY` | Chave de autenticação da API (64 caracteres hexadecimais) |
| `API_HOST` | Endereço da API |
| `API_PORT` | Porta da API |
| `METRICS_HOST` | Endereço de exposição das métricas |
| `METRICS_PORT` | Porta do agente |
| `AGENT_COLLECTION_INTERVAL_SECONDS` | Intervalo de coleta Linux |
| `MONITOR_ALLOWED_HOSTS` | Hosts autorizados, separados por vírgula |
| `MONITOR_ALLOW_PRIVATE_NETWORKS` | Permissão para destinos privados |
| `MONITOR_TIMEOUT_SECONDS` | Timeout das verificações |
| `GRAFANA_ADMIN_PASSWORD` | Senha administrativa do Grafana |
| `ALERTMANAGER_UID` | UID do usuário local |
| `ALERTMANAGER_GID` | GID do grupo local |

Para configurar o Discord, crie um webhook no canal desejado e armazene sua URL em:

    .secrets/discord_webhook_url

Proteja os arquivos locais:

    mkdir -p .secrets .data/alertmanager
    chmod 700 .secrets .data/alertmanager
    chmod 600 .secrets/discord_webhook_url

Os arquivos `.env`, `.secrets` e `.data` não devem ser versionados.

## Executar a API

    .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

Endpoints disponíveis:

| Endpoint | Método | Autenticação | Finalidade |
|---|---|---|---|
| `/health` | GET | Não | Estado da aplicação |
| `/health/ready` | GET | Não | Prontidão do banco |
| `/services` | POST | API Key | Cadastrar serviço |
| `/services` | GET | API Key | Listar serviços |
| `/services/{id}` | GET | API Key | Consultar serviço |
| `/services/{id}` | PATCH | API Key | Atualizar serviço |
| `/services/{id}` | DELETE | API Key | Excluir serviço |
| `/docs` | GET | Não | Documentação OpenAPI |

As rotas `/services` exigem o cabeçalho `X-API-Key`. A chave é comparada de forma segura e nunca é retornada pela API. Se `API_KEY` não estiver configurada, as operações de serviços retornam HTTP 503 e permanecem bloqueadas.

Para fazer uma requisição autenticada, informe a chave gerada:

    curl http://127.0.0.1:8000/services \\
      -H "X-API-Key: SUA_CHAVE_API"

## Cadastrar um serviço

    curl -X POST http://127.0.0.1:8000/services \\
      -H "X-API-Key: SUA_CHAVE_API" \\
      -H "Content-Type: application/json" \\
      -d '{
        "name": "Example Website",
        "url": "https://example.com",
        "is_active": true,
        "interval_seconds": 60
      }'

O hostname precisa estar autorizado em `MONITOR_ALLOWED_HOSTS`.

## Executar o agente

    .venv/bin/python -m agent.main

O agente realiza ciclos independentes de coleta dos recursos Linux e monitoramento dos serviços cadastrados.

As métricas ficam disponíveis em:

    http://127.0.0.1:9100/metrics

## Cadastrar um serviço

Exemplo:

    curl -X POST http://127.0.0.1:8000/services \
      -H "Content-Type: application/json" \
      -d '{
        "name": "Example Website",
        "url": "https://example.com",
        "is_active": true,
        "interval_seconds": 60
      }'

O hostname precisa estar autorizado em `MONITOR_ALLOWED_HOSTS`.

## Prometheus, Grafana e Alertmanager

Inicie a infraestrutura:

    docker compose pull
    docker compose up -d

Interfaces locais:

| Serviço | Endereço |
|---|---|
| Prometheus | http://127.0.0.1:9091 |
| Grafana | http://127.0.0.1:3001 |
| Alertmanager | http://127.0.0.1:9094 |
| Agente | http://127.0.0.1:9100/metrics |

O Grafana provisiona automaticamente a fonte Prometheus e os dashboards.

Dashboards disponíveis:

- InfraWatch - Visão Geral.
- InfraWatch - Alertas.

As regras do Prometheus incluem disponibilidade HTTP, agente indisponível, latência elevada, CPU, memória e disco.

O Alertmanager encaminha notificações de disparo e resolução para o Discord.

Os containers utilizam volumes persistentes próprios. As interfaces de monitoramento ficam restritas ao acesso local.

## Testes e qualidade

Execute os testes:

    .venv/bin/pytest -q

Verifique o código:

    .venv/bin/ruff check .

Verifique a formatação:

    .venv/bin/ruff format --check app agent tests

Os testes de integração utilizam SQLite em memória quando apropriado.

## Segurança

- Não versionar arquivos `.env`, `.secrets` ou dados locais.
- Não armazenar credenciais no código.
- Não compartilhar chaves de API ou URLs de webhooks.
- Utilizar uma chave de API aleatória com 32 bytes (64 caracteres hexadecimais).
- Proteger as operações de serviços com o cabeçalho `X-API-Key`.
- Manter a API vinculada a `127.0.0.1` enquanto não houver TLS e controles adicionais de acesso.
- Autorizar explicitamente os destinos monitorados.
- Validar endereços DNS e impedir acesso indevido a redes locais.
- Manter a validação TLS habilitada.
- Não expor a API sem autenticação.
- Não armazenar chaves privadas de certificados.

## Roadmap

- Monitoramento da validade e vencimento de certificados TLS.
- Gestão de usuários, perfis e rotação de credenciais da API.
- Expansão dos dashboards e indicadores.
- Melhorias na gestão e distribuição de alertas.

## Autor

**Ricardo Germano Dias**

- GitHub: https://github.com/ricardodiass
- LinkedIn: https://www.linkedin.com/in/ricardo-dias-b99040325/
