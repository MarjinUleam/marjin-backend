#!/bin/bash
# Respaldo diario de MARJIN (contenedor "respaldo"): base de datos + archivos subidos.
# Deja los archivos en ./respaldos del servidor. Para respaldo inmediato:
#   docker compose exec respaldo bash /respaldar.sh una-vez
set -u
HORA="${HORA_RESPALDO:-02:00}"
RET="${BACKUP_RETENTION_DAYS:-14}"
DIR=/backups
umask 077

hacer_respaldo() {
    local ts bd arch
    ts="$(date '+%Y-%m-%d_%H%M%S')"
    bd="$DIR/marjin_${ts}_bd.dump"
    arch="$DIR/marjin_${ts}_archivos.tar.gz"
    echo "=== Respaldo $ts ==="
    if pg_dump -Fc -f "$DIR/.tmp_bd" && pg_restore -l "$DIR/.tmp_bd" >/dev/null 2>&1 \
        && [ "$(stat -c %s "$DIR/.tmp_bd")" -gt 1024 ]; then
        mv "$DIR/.tmp_bd" "$bd"; echo "Base de datos: $(basename "$bd")"
    else
        rm -f "$DIR/.tmp_bd"; echo "ERROR: falló el respaldo de la base de datos"; return 1
    fi
    tar -czf "$DIR/.tmp_arch" -C /datos uploads 2>/dev/null
    if [ $? -le 1 ] && tar -tzf "$DIR/.tmp_arch" >/dev/null 2>&1; then
        mv "$DIR/.tmp_arch" "$arch"; echo "Archivos: $(basename "$arch")"
    else
        rm -f "$DIR/.tmp_arch"; echo "ERROR: falló el empaquetado de archivos"; return 1
    fi
    find "$DIR" -maxdepth 1 -name 'marjin_*' -mtime +"$RET" -delete
    touch "$DIR/.ultimo_ok"
    echo "Respaldo terminado."
}

if [ "${1:-}" = "una-vez" ]; then hacer_respaldo; exit $?; fi

while true; do
    ahora=$(date +%s)
    proxima=$(date -d "today $HORA" +%s)
    [ "$proxima" -le "$ahora" ] && proxima=$(date -d "tomorrow $HORA" +%s)
    echo "Próximo respaldo: $(date -d "@$proxima" '+%F %T')"
    sleep $((proxima - ahora))
    hacer_respaldo
    sleep 60
done
