#!/bin/bash
# Vigilante diario de Marjin: revisa que todo siga en pie y registra los problemas.
#
# Lo lanza el temporizador marjin-vigilante.timer (todas las mañanas). Comprueba:
#   - que el último respaldo correcto no tenga más de BACKUP_MAX_AGE_HOURS horas
#     (26 por defecto: un día más un margen) — esto también atrapa el caso en que
#     el respaldo ni siquiera se ejecutó (servidor apagado, temporizador roto);
#   - que, si hay máquinas de destino, la última copia a TODAS ellas sea reciente;
#   - que el servidor de Marjin responda;
#   - que quede espacio en disco.
# Si algo falla, escribe el motivo y termina con error (así
# systemctl --failed lo muestra).
set -uo pipefail
. /opt/marjin/bin/lib.sh
cargar_configuracion || exit 1

DIR="${BACKUP_LOCAL_DIR:-/var/backups/marjin}"
MAX_MIN=$(( ${BACKUP_MAX_AGE_HOURS:-26} * 60 ))
PROBLEMAS=()

# ¿Es reciente este archivo marca? Si no existe (recién instalado, aún sin respaldo),
# se le da el margen completo desde la instalación.
reciente() {
    local marca="$1"
    [ -f "$marca" ] || marca="$DIR_ESTADO/instalado"
    [ -f "$marca" ] || return 1
    [ -z "$(find "$marca" -mmin +"$MAX_MIN")" ]
}

if ! reciente "$DIR_ESTADO/ultimo_respaldo_ok"; then
    PROBLEMAS+=("El último respaldo correcto tiene más de ${BACKUP_MAX_AGE_HOURS:-26} horas (o nunca se hizo).")
fi

if [ -n "${BACKUP_DESTINATIONS:-}" ] && ! reciente "$DIR_ESTADO/ultimo_envio_ok"; then
    PROBLEMAS+=("La última copia enviada a las otras máquinas tiene más de ${BACKUP_MAX_AGE_HOURS:-26} horas (o nunca se envió).")
fi

if ! curl -fsS --max-time 5 "http://127.0.0.1:${MARJIN_PORT:-8000}/" >/dev/null 2>&1; then
    PROBLEMAS+=("El servidor de Marjin no responde en el puerto ${MARJIN_PORT:-8000}.")
fi

for punto in / "$DIR"; do
    [ -d "$punto" ] || continue
    libre="$(df --output=avail -k "$punto" | tail -1 | tr -d ' ')"
    total="$(df --output=size -k "$punto" | tail -1 | tr -d ' ')"
    if [ "$total" -gt 0 ] && [ $((libre * 100 / total)) -lt 10 ]; then
        PROBLEMAS+=("Queda menos del 10% libre en el disco de $punto ($(humano $((libre * 1024))) libres).")
    fi
done

if [ "${#PROBLEMAS[@]}" -eq 0 ]; then
    log "Todo en orden."
    exit 0
fi

for p in "${PROBLEMAS[@]}"; do log "PROBLEMA: $p"; done
exit 1
