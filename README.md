# InfraWatch

[![InfraWatch CI](https://github.com/ricardodiass/infrawatch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ricardodiass/infrawatch/actions/workflows/ci.yml)

Plataforma de monitoramento de infraestrutura desenvolvida em Python, com coleta de métricas Linux, monitoramento de serviços HTTP/HTTPS e acompanhamento da validade de certificados TLS.

O projeto integra FastAPI, PostgreSQL, Prometheus, Grafana e Alertmanager para centralizar inventário, métricas, visualização e notificações.

## Demonstração

As capturas abaixo mostram o InfraWatch em execução no ambiente local de desenvolvimento.

### Interface web do agente

![Painel web do agente InfraWatch](docs/screenshots/infrawatch-agent-dashboard.webp)

*Interface local do agente com indicadores de CPU, memória, armazenamento, uptime, disponibilidade HTTP, latência e vencimento do certificado TLS.*

### InfraWatch — Visão Geral

![Dashboard InfraWatch - Visão Geral](docs/screenshots/infrawatch-overview.webp)

*Indicadores de CPU, memória, disco, uptime, disponibilidade HTTP e latência.*

### Monitoramento de certificados TLS

![Dashboard InfraWatch - Monitoramento TLS](docs/screenshots/infrawatch-tls.webp)

*Detalhes da disponibilidade HTTP e da inspeção TLS, incluindo o prazo estimado para vencimento do certificado.*

### Regras de alerta

![Regras de alerta do InfraWatch no Grafana](docs/screenshots/infrawatch-alerts.webp)

*As nove regras do Prometheus aparecem em estado normal nesta captura. O fluxo de disparo e encaminhamento ao Discord foi validado separadamente com um alerta sintético.*


## Funcionalidades

- Coleta de CPU, memória RAM, armazenamento e uptime.
- Inventário de serviços monitorados.
- Interface web local para visualizar o agente, cadastrar serviços, pausar, reativar e excluir monitoramentos sem expor a API Key ao navegador.
- API REST para cadastro, consulta, atualização e exclusão.
- Autenticação da API por chave (API Key).
- Monitoramento HTTP/HTTPS com intervalos individuais.
- Verificação de disponibilidade, código HTTP e latência.
- Inspeção da data de vencimento dos certificados TLS de serviços HTTPS.
- Exportação de métricas de validade dos certificados para Prometheus.
- Alertas para certificados próximos do vencimento (30 dias) e vencimento crítico (7 dias).
- Validação TLS e proteção contra SSRF.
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
- cryptography
- Prometheus
- Grafana
- Alertmanager
- Docker Compose
- Pytest e Ruff
- GitHub Actions

## Arquitetura

O InfraWatch é dividido em três componentes: API de gerenciamento, agente de coleta e monitoramento.

```mermaid
flowchart LR
    subgraph APP["InfraWatch"]
        API["FastAPI<br/>API REST :8000<br/>X-API-Key"]
        DB[("PostgreSQL<br/>Inventário de serviços")]
        AGENT["Agente Python"]
        SYS["Coleta Linux<br/>CPU · memória · disco · uptime"]
        SCHED["Scheduler HTTP/HTTPS<br/>Intervalos configuráveis"]
        EXPORT["Exportador Prometheus<br/>/metrics :9100"]

        API <--> DB
        AGENT --> SYS
        AGENT --> SCHED
        SCHED -->|Lê serviços ativos| DB
        SYS --> EXPORT
        SCHED -->|Disponibilidade · latência · TLS| EXPORT
    end

    TARGETS["Serviços HTTP/HTTPS autorizados"]
    PROM["Prometheus :9091<br/>Scrape · regras de alerta"]
    GRAFANA["Grafana :3001<br/>Dashboards"]
    AM["Alertmanager :9094"]
    DISCORD["Discord"]

    SCHED <-->|Verificações periódicas| TARGETS
    EXPORT -->|Métricas| PROM
    PROM -->|PromQL| GRAFANA
    PROM -->|Alertas firing/resolved| AM
    AM -->|Webhook| DISCORD
```

- **API:** operações de cadastro, consulta, atualização e exclusão do inventário de serviços, protegidas por chave de API.
- **Agente:** coleta métricas do Linux e consulta o PostgreSQL para executar as verificações dos serviços ativos nos intervalos configurados.
- **Prometheus:** coleta as métricas expostas pelo agente e avalia as regras de alerta.
- **Grafana:** consulta o Prometheus para apresentar os dashboards de infraestrutura, serviços e alertas.
- **Alertmanager:** agrupa e encaminha alertas e resoluções ao Discord.

A inspeção TLS utiliza o endereço IP previamente validado pela política anti-SSRF e preserva o hostname original no SNI. Ela coleta somente informações do certificado público e não substitui a validação TLS normal da requisição HTTP principal.

As interfaces da stack de monitoramento são vinculadas ao acesso local. As decisões arquiteturais estão documentadas em `docs/adr/`.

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
    printf 'API_KEY=%s\n' "$API_KEY" >> .env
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
| `MONITOR_TIMEOUT_SECONDS` | Timeout das verificações HTTP e TLS |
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

    curl http://127.0.0.1:8000/services \
      -H "X-API-Key: SUA_CHAVE_API"

## Cadastrar um serviço

    curl -X POST http://127.0.0.1:8000/services \
      -H "X-API-Key: SUA_CHAVE_API" \
      -H "Content-Type: application/json" \
      -d '{
        "name": "Example Website",
        "url": "https://example.com",
        "is_active": true,
        "interval_seconds": 60
      }'

O hostname precisa estar autorizado em `MONITOR_ALLOWED_HOSTS`.

## Executar o agente

O agente é gerenciado pelo Docker Compose e inicia automaticamente junto com a infraestrutura. Na primeira execução, construa a imagem e inicie o serviço:

    docker compose up -d --build agent

Para acompanhar os registros do agente:

    docker compose logs -f agent

Para interromper somente o agente:

    docker compose stop agent

Antes de iniciar o contêiner pela primeira vez, encerre qualquer instância iniciada manualmente com `.venv/bin/python -m agent.main`, para liberar a porta 9100.

O agente realiza ciclos independentes de coleta dos recursos Linux e monitoramento dos serviços cadastrados. Para cada serviço HTTPS, também consulta o certificado apresentado pelo servidor e publica sua data de vencimento.

A inspeção do certificado não envia dados de aplicação e não substitui a validação TLS da requisição HTTP principal. A inspeção utiliza o IP validado pela política de destinos e o SNI original.

O agente disponibiliza uma interface visual local com indicadores resumidos:

    http://127.0.0.1:9100/

A página apresenta CPU, memória, armazenamento, uptime, disponibilidade HTTP, latência e acompanhamento de vencimento TLS. Os dados são atualizados automaticamente. O endpoint JSON usado pela página fica em `/api/status`.

### Cadastro de serviços pela interface

Com a API FastAPI e o agente em execução, abra o painel local em `http://127.0.0.1:9100/`. Na seção **Adicionar site para monitoramento**, informe:

- Nome para identificar o serviço no painel.
- URL HTTP ou HTTPS completa.
- Intervalo de verificação (1, 5, 10 ou 30 minutos; ou 1 hora).

Clique em **Adicionar monitoramento**. O serviço aparece na lista após o cadastro; o estado de disponibilidade e as métricas são preenchidos na primeira verificação. A interface encaminha a solicitação para a API local usando a chave configurada em `API_KEY`; a chave não é enviada ao navegador nem armazenada no HTML.

Na lista de serviços, cada cartão também permite:

- **Pausar:** desativa as verificações sem remover o cadastro.
- **Reativar:** volta a incluir o serviço nos ciclos de monitoramento.
- **Excluir:** remove permanentemente o cadastro após uma confirmação.

As ações são enviadas à API local pelo agente, com validação de origem e chave de API mantida no servidor. A lista é atualizada após cada operação.

O hostname informado precisa estar listado em `MONITOR_ALLOWED_HOSTS`. A API FastAPI deve permanecer em execução na porta configurada em `API_PORT`; caso contrário, o painel informa que não conseguiu concluir a operação.

O endpoint técnico do Prometheus permanece disponível, sem alteração de formato, em:

    http://127.0.0.1:9100/metrics

Métricas TLS:

| Métrica | Significado |
|---|---|
| `infrawatch_tls_certificate_check_success` | 1 quando a inspeção do certificado foi concluída; 0 em caso de falha |
| `infrawatch_tls_certificate_expiry_timestamp_seconds` | Data e hora de vencimento do certificado em timestamp Unix |

## Prometheus, Grafana e Alertmanager

Inicie a infraestrutura e construa a imagem do agente:

    docker compose pull
    docker compose up -d --build

Interfaces locais:

| Serviço | Endereço |
|---|---|
| Prometheus | http://127.0.0.1:9091 |
| Grafana | http://127.0.0.1:3001 |
| Alertmanager | http://127.0.0.1:9094 |
| Painel do agente | http://127.0.0.1:9100/ |
| Métricas do agente | http://127.0.0.1:9100/metrics |

O Grafana provisiona automaticamente a fonte Prometheus e os dashboards. O painel do agente oferece uma leitura rápida dos valores atuais; o Grafana continua responsável pelos gráficos históricos, dashboards e alertas.

Dashboards disponíveis:

- InfraWatch - Visão Geral.
- InfraWatch - Alertas.

As regras do Prometheus incluem disponibilidade HTTP, agente indisponível, latência elevada, vencimento de certificados TLS, CPU, memória e disco. Certificados com menos de 30 dias para vencer geram alertas de aviso; com menos de 7 dias, alertas críticos.

O Alertmanager encaminha notificações de disparo e resolução para o Discord.

Os containers utilizam volumes persistentes próprios. As interfaces de monitoramento ficam restritas ao acesso local.

## Teste de alerta ponta a ponta

Com Prometheus, Alertmanager e Discord configurados e em execução, execute:

    bash scripts/test_alert_pipeline.sh

O script cria uma regra temporária que dispara um alerta sintético, valida o estado `firing` no Prometheus e confirma o recebimento pelo Alertmanager. Em seguida, aguarda o envio da notificação ao Discord e solicita confirmação manual.

Ao finalizar, remove a regra temporária e reinicia somente o Prometheus para restaurar a configuração normal. A limpeza também é executada em caso de erro ou interrupção por Ctrl+C.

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
- Manter a validação TLS habilitada na verificação HTTP.
- A inspeção de vencimento coleta somente o certificado público apresentado pelo destino e não envia dados de aplicação.
- Não armazenar chaves privadas de certificados.

## Próximas etapas

- Gestão de usuários, perfis e rotação de credenciais da API.
- Expansão dos dashboards e indicadores.
- Melhorias na gestão e distribuição de alertas.

## Autor

**Ricardo Germano Dias**

- GitHub: https://github.com/ricardodiass
- LinkedIn: https://www.linkedin.com/in/ricardo-dias-b99040325/
