#!/bin/bash
# Entrada de systemd: el repositorio y su usuario proceden de un archivo root.
set -euo pipefail
. /opt/marjin/bin/lib.sh
cargar_config /etc/marjin/actualizaciones.env
if [ "${UPDATE_ENABLED:-0}" != "1" ]; then
    log "Actualización automática desactivada."
    exit 0
fi
[ -n "${UPDATE_REPO:-}" ] && [ -n "${UPDATE_USER:-}" ] && [ "${UPDATE_BRANCH:-}" = "main" ] || {
    log "ERROR: configura UPDATE_REPO, UPDATE_USER y UPDATE_BRANCH=main."
    exit 1
}
[ -f "$UPDATE_REPO/deploy/actualizar.sh" ] && [ -e "$UPDATE_REPO/.git" ] || {
    log "ERROR: no hay un checkout de Marjin en UPDATE_REPO."
    exit 1
}
exec bash "$UPDATE_REPO/deploy/actualizar.sh" --git --automatico
