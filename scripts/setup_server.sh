#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${PROJECT_ROOT}/.env"
ENV_EXAMPLE_FILE="${PROJECT_ROOT}/.env.example"
DATA_DIR="${PROJECT_ROOT}/data"
DB_DIR="${PROJECT_ROOT}/db"
COMPOSE_FILE="${PROJECT_ROOT}/docker-compose.yml"

log() {
  printf '[setup] %s\n' "$1"
}

fail() {
  printf '[setup] ERROR: %s\n' "$1" >&2
  exit 1
}

require_command() {
  local command_name="$1"
  command -v "${command_name}" >/dev/null 2>&1 || fail "Required command not found: ${command_name}"
}

run_as_root() {
  if [[ "${EUID}" -eq 0 ]]; then
    "$@"
  else
    require_command sudo
    sudo "$@"
  fi
}

detect_compose_command() {
  if command -v docker-compose >/dev/null 2>&1; then
    echo "docker-compose"
    return
  fi

  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    echo "docker compose"
    return
  fi

  fail "Neither docker-compose nor docker compose is available."
}

ensure_debian() {
  if [[ ! -f /etc/os-release ]]; then
    fail "Cannot detect operating system."
  fi

  # shellcheck disable=SC1091
  source /etc/os-release
  if [[ "${ID:-}" != "debian" && "${ID_LIKE:-}" != *"debian"* ]]; then
    fail "This setup script currently supports Debian-based systems only."
  fi
}

ensure_docker_installed() {
  if command -v docker >/dev/null 2>&1 && command -v docker-compose >/dev/null 2>&1; then
    log "Docker and docker-compose are already installed."
    return
  fi

  log "Installing Docker Engine and docker-compose."
  run_as_root apt-get update
  run_as_root apt-get install -y docker.io docker-compose
}

ensure_docker_running() {
  log "Enabling and starting Docker."
  run_as_root systemctl enable docker
  run_as_root systemctl start docker
}

ensure_docker_group_access() {
  if id -nG "${SUDO_USER:-$USER}" | grep -qw docker; then
    log "User ${SUDO_USER:-$USER} is already in the docker group."
    return
  fi

  log "Adding ${SUDO_USER:-$USER} to the docker group."
  run_as_root usermod -aG docker "${SUDO_USER:-$USER}"
  log "You may need to log out and back in before running docker without sudo."
}

ensure_env_file() {
  if [[ -f "${ENV_FILE}" ]]; then
    log ".env already exists."
    return
  fi

  if [[ ! -f "${ENV_EXAMPLE_FILE}" ]]; then
    fail "Missing .env.example."
  fi

  cp "${ENV_EXAMPLE_FILE}" "${ENV_FILE}"
  log "Created .env from .env.example. Update it with your Nexar token and workspace URL."
}

set_env_value_if_missing() {
  local key="$1"
  local value="$2"

  if grep -Eq "^${key}=" "${ENV_FILE}"; then
    return
  fi

  printf '%s=%s\n' "${key}" "${value}" >> "${ENV_FILE}"
}

replace_env_value_if_match() {
  local key="$1"
  local expected="$2"
  local replacement="$3"

  python3 - "$ENV_FILE" "$key" "$expected" "$replacement" <<'PY'
from pathlib import Path
import sys

env_path = Path(sys.argv[1])
key = sys.argv[2]
expected = sys.argv[3]
replacement = sys.argv[4]

lines = env_path.read_text(encoding="utf-8").splitlines()
updated = []
for line in lines:
    if line.startswith(f"{key}="):
        current = line.split("=", 1)[1]
        if current == expected:
            line = f"{key}={replacement}"
    updated.append(line)

env_path.write_text("\n".join(updated) + "\n", encoding="utf-8")
PY
}

ensure_env_defaults() {
  set_env_value_if_missing "DATABASE_HOST_DIR" "./db"
  replace_env_value_if_match \
    "DATABASE_PATH" \
    "/app/data/altium_components.db" \
    "/var/lib/altium-monitor-db/altium_components.db"
}

ensure_data_dir() {
  mkdir -p "${DATA_DIR}"
  log "Ensured data directory exists at ${DATA_DIR}."
}

ensure_db_dir() {
  mkdir -p "${DB_DIR}"
  log "Ensured dedicated database directory exists at ${DB_DIR}."
}

validate_project_files() {
  [[ -f "${PROJECT_ROOT}/Dockerfile" ]] || fail "Missing Dockerfile."
  [[ -f "${COMPOSE_FILE}" ]] || fail "Missing docker-compose.yml."
}

env_has_placeholder() {
  grep -Eq '^(NEXAR_ACCESS_TOKEN=PASTE_ACCESS_TOKEN_HERE|NEXAR_ACCESS_TOKEN=)$' "${ENV_FILE}" || \
    grep -Eq '^(NEXAR_WORKSPACE_URL=https://your-workspace\.365\.altium\.com/|NEXAR_WORKSPACE_URL=)$' "${ENV_FILE}"
}

start_stack() {
  local compose_cmd
  compose_cmd="$(detect_compose_command)"

  if env_has_placeholder; then
    log "Skipping container startup because .env still contains placeholder values."
    return
  fi

  log "Building and starting the Docker stack."
  (cd "${PROJECT_ROOT}" && ${compose_cmd} up -d --build)
}

print_summary() {
  cat <<EOF

Server setup complete.

Project root: ${PROJECT_ROOT}
Env file:     ${ENV_FILE}
Data dir:     ${DATA_DIR}
DB dir:       ${DB_DIR}

Useful commands:
  cd ${PROJECT_ROOT}
  $(detect_compose_command) up -d --build
  $(detect_compose_command) logs -f
  $(detect_compose_command) down

Health endpoint:
  http://localhost:8000/health
EOF
}

main() {
  ensure_debian
  validate_project_files
  ensure_docker_installed
  ensure_docker_running
  ensure_docker_group_access
  ensure_env_file
  ensure_env_defaults
  ensure_data_dir
  ensure_db_dir
  start_stack
  print_summary
}

main "$@"
