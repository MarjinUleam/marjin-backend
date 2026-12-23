#!/bin/bash
# Actualiza MARJIN en este servidor cuando hay commits nuevos en origin/main.
# Lo ejecuta cada minuto el temporizador marjin-actualizacion (ver instalar-actualizacion-auto.sh).
# Manual:  bash actualizar-auto.sh
#
# Si no hay cambios, no hace nada. Si hay cambios:
#   1) respaldo previo (si falla, no se actualiza),
#   2) git merge --ff-only,
#   3) docker compose up -d --build (la API migra la base al arrancar),
#   4) comprueba que la API responda; si no, vuelve al commit anterior.
set -uo pipefail
cd "$(dirname "$0")"
DOCKER_DIR="$(pwd)"
REPO="$(cd .. && pwd)"
RAMA="${UPDATE_BRANCH:-main}"
ESTADO="$DOCKER_DIR/.estado"
mkdir -p "$ESTADO"
log() { echo "$(date '+%F %T') $*"; }

exec 9>"$ESTADO/actualizacion.lock"
flock -n 9 || exit 0

git_() { GIT_TERMINAL_PROMPT=0 git -C "$REPO" "$@"; }

git_ fetch -q origin "$RAMA" 2>"$ESTADO/fetch.err" || { log "AVISO: no se pudo consultar GitHub: $(tr '\n' ' ' < "$ESTADO/fetch.err")"; exit 0; }
LOCAL="$(git_ rev-parse HEAD)"
REMOTO="$(git_ rev-parse "origin/$RAMA")"
[ "$LOCAL" = "$REMOTO" ] && exit 0
[ "$(cat "$ESTADO/commit_fallido" 2>/dev/null)" = "$REMOTO" ] && exit 0   # ya falló; espera un commit nuevo

log "Hay cambios: ${LOCAL:0:7} -> ${REMOTO:0:7}"
[ "$(git_ branch --show-current)" = "$RAMA" ] || { log "ERROR: el checkout no está en la rama $RAMA"; exit 1; }
[ -z "$(git_ status --porcelain)" ] || { log "ERROR: hay cambios locales en el checkout; no se sobrescriben"; exit 1; }
git_ merge-base --is-ancestor "$LOCAL" "$REMOTO" || { log "ERROR: la historia local diverge de GitHub; requiere revisión manual"; exit 1; }

# ¿Cambió algo que afecte al servidor?
if git_ diff --quiet "$LOCAL" "$REMOTO" -- . ':(exclude)docs' ':(exclude)LICENSE' ':(exclude)README.md'; then
    git_ merge -q --ff-only "$REMOTO" && log "Solo cambió contenido ajeno al servidor; no se reinicia nada."
    exit 0
fi

if docker compose ps --status running respaldo 2>/dev/null | grep -q respaldo; then
    log "Respaldo previo..."
    docker compose exec -T respaldo bash /respaldar.sh una-vez >"$ESTADO/respaldo.log" 2>&1 \
        || { log "ERROR: el respaldo previo falló; no se actualiza. Ver $ESTADO/respaldo.log"; exit 1; }
fi

git_ merge -q --ff-only "$REMOTO" || { log "ERROR: merge falló"; exit 1; }
sed -i 's/\r$//' tareas-diarias.sh respaldar.sh iniciar.sh actualizar-auto.sh 2>/dev/null || true

PUERTO="$(grep -E '^BACKEND_PORT=' .env 2>/dev/null | cut -d= -f2)"; PUERTO="${PUERTO:-8000}"
esperar_api() {
    for _ in $(seq 1 60); do
        curl -fsS --max-time 3 "http://127.0.0.1:$PUERTO/" >/dev/null 2>&1 && return 0
        sleep 3
    done
    return 1
}

log "Reconstruyendo contenedores..."
if docker compose up -d --build >"$ESTADO/build.log" 2>&1 && esperar_api; then
    log "Actualizado a ${REMOTO:0:7}."
    docker image prune -f >/dev/null 2>&1 || true
    exit 0
fi

log "ERROR: la API no arrancó con ${REMOTO:0:7}. Volviendo a ${LOCAL:0:7} (ver $ESTADO/build.log)."
git_ reset -q --hard "$LOCAL"
docker compose up -d --build >>"$ESTADO/build.log" 2>&1
esperar_api && log "Servicio restaurado en ${LOCAL:0:7}." || log "ERROR: el servicio sigue sin responder; revisar manualmente."
log "AVISO: si el commit nuevo traía migraciones, la base ya pudo cambiar; ver la guía."
# Se evita reintentar cada minuto el mismo commit roto.
echo "$REMOTO" > "$ESTADO/commit_fallido"
exit 1
