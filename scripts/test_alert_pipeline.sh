#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PROMETHEUS_URL="${PROMETHEUS_URL:-http://127.0.0.1:9091}"
ALERTMANAGER_URL="${ALERTMANAGER_URL:-http://127.0.0.1:9094}"
RULE_FILE="monitoring/alerts/infrawatch-pipeline-test.yml"
RULE_CONTAINER_PATH="/etc/prometheus/alerts/infrawatch-pipeline-test.yml"
ALERT_NAME="InfraWatchPrometheusPipelineTest"
RULE_CREATED=0

fail() {
  printf 'ERRO: %s\n' "$*" >&2
  exit 1
}

wait_for_ready() {
  local url="$1"
  local attempt

  for ((attempt = 1; attempt <= 30; attempt++)); do
    if curl -fsS --max-time 2 "${url}/-/ready" >/dev/null; then
      return 0
    fi
    sleep 1
  done

  return 1
}

prometheus_alert_is_firing() {
  curl -fsS --max-time 5 "${PROMETHEUS_URL}/api/v1/alerts" |
    python3 -c '
import json
import sys

payload = json.load(sys.stdin)
alerts = payload.get("data", {}).get("alerts", [])
sys.exit(
    0
    if any(
        alert.get("labels", {}).get("alertname")
        == "InfraWatchPrometheusPipelineTest"
        and alert.get("state") == "firing"
        for alert in alerts
    )
    else 1
)
'
}

alertmanager_received_alert() {
  curl -fsS --max-time 5 "${ALERTMANAGER_URL}/api/v2/alerts" |
    python3 -c '
import json
import sys

alerts = json.load(sys.stdin)
sys.exit(
    0
    if any(
        alert.get("labels", {}).get("alertname")
        == "InfraWatchPrometheusPipelineTest"
        and alert.get("status", {}).get("state") == "active"
        for alert in alerts
    )
    else 1
)
'
}

cleanup() {
  local exit_code="$?"
  trap - EXIT

  if [[ "$RULE_CREATED" -eq 1 && -f "$RULE_FILE" ]]; then
    printf '\nRemovendo a regra temporária e reiniciando somente o Prometheus...\n'
    rm -f "$RULE_FILE"

    if docker compose restart prometheus >/dev/null &&
      wait_for_ready "$PROMETHEUS_URL"; then
      printf 'Regra temporária removida; Prometheus voltou a ficar pronto.\n'
    else
      printf 'AVISO: não foi possível confirmar a prontidão do Prometheus após a limpeza.\n' >&2
      exit_code=1
    fi
  fi

  exit "$exit_code"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

command -v curl >/dev/null 2>&1 || fail "curl não está instalado."
command -v docker >/dev/null 2>&1 || fail "Docker não está instalado."
command -v python3 >/dev/null 2>&1 || fail "python3 não está instalado."

[[ -d "monitoring/alerts" ]] || fail "Diretório monitoring/alerts não encontrado."
[[ ! -e "$RULE_FILE" ]] || fail "Já existe $RULE_FILE; não vou sobrescrevê-lo."

wait_for_ready "$PROMETHEUS_URL" ||
  fail "Prometheus não está pronto em $PROMETHEUS_URL."
wait_for_ready "$ALERTMANAGER_URL" ||
  fail "Alertmanager não está pronto em $ALERTMANAGER_URL."

cat > "$RULE_FILE" <<'YAML'
groups:
  - name: infrawatch-pipeline-test
    rules:
      - alert: InfraWatchPrometheusPipelineTest
        expr: vector(1)
        for: 0s
        labels:
          severity: warning
          service: infrawatch
          test: "true"
        annotations:
          summary: "Teste ponta a ponta do InfraWatch"
          description: "Alerta temporário gerado por uma regra do Prometheus para validar o encaminhamento ao Discord."
YAML
RULE_CREATED=1
chmod 644 "$RULE_FILE"

printf 'Validando a regra temporária...\n'
docker exec infrawatch-prometheus promtool check rules "$RULE_CONTAINER_PATH"

printf 'Reiniciando somente o Prometheus para carregar a regra...\n'
docker compose restart prometheus >/dev/null
wait_for_ready "$PROMETHEUS_URL" ||
  fail "Prometheus não voltou a ficar pronto após o reinício."

printf 'Aguardando o Prometheus disparar o alerta...\n'
firing=0
for ((attempt = 1; attempt <= 45; attempt++)); do
  if prometheus_alert_is_firing; then
    firing=1
    break
  fi
  sleep 1
done
[[ "$firing" -eq 1 ]] ||
  fail "O alerta não entrou em estado firing dentro de 45 segundos."

printf 'Prometheus gerou o alerta. Aguardando o recebimento pelo Alertmanager...\n'
received=0
for ((attempt = 1; attempt <= 30; attempt++)); do
  if alertmanager_received_alert; then
    received=1
    break
  fi
  sleep 1
done
[[ "$received" -eq 1 ]] ||
  fail "O alerta disparou no Prometheus, mas não foi encontrado no Alertmanager."

printf '\nAlerta confirmado no Prometheus e no Alertmanager.\n'
printf 'Aguarde alguns segundos para o group_wait do Alertmanager (10 segundos).\n'
sleep 15

if [[ -t 0 ]]; then
  read -r -p "A notificação [FIRING] chegou ao canal do Discord? [s/N] " answer || true
else
  answer="n"
fi

if [[ "$answer" =~ ^[sS]$ ]]; then
  printf 'Notificação recebida no Discord: fluxo ponta a ponta validado.\n'
else
  printf 'Notificação não confirmada. Verifique os logs do Alertmanager antes de concluir o teste.\n' >&2
  exit 1
fi
