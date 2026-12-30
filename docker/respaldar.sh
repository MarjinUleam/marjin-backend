#!/bin/bash
# Respaldo de MARJIN: base de datos + archivos subidos. Deja las copias en ./respaldos.
# Lo lanza el servidor a las 02:00 (temporizador marjin-docker-respaldo; ver instalar-tareas-servidor.sh).
# Manual:  bash respaldar.sh
set -u
cd "$(dirname "$0")"
. ./comun.sh
umask 077

[ -f .env ] || { echo "ERROR: falta .env; ejecuta antes iniciar.sh"; exit 1; }
cargar_bd
command -v pg_dump >/dev/null || { echo "ERROR: falta pg_dump (paquete postgresql-client)"; exit 1; }
RET="$(leer_env BACKUP_RETENTION_DAYS 14)"
DIR="$(pwd)/respaldos"
mkdir -p "$DIR"
TS="$(date '+%Y-%m-%d_%H%M%S')"
TMP="$(mktemp -d "$DIR/.tmp_XXXXXX")" || exit 1
trap 'rm -rf "$TMP"' EXIT

echo "=== Respaldo $TS ==="
if ! pg_dump -w -Fc -f "$TMP/bd" || ! pg_restore -l "$TMP/bd" >/dev/null || [ "$(stat -c %s "$TMP/bd")" -le 1024 ]; then
    echo "ERROR: falló el respaldo de la base de datos"; exit 1
fi

# "compose cp" funciona aunque la API esté detenida.
if ! docker compose cp backend:/app/uploads "$TMP/" >/dev/null || [ ! -d "$TMP/uploads" ]; then
    echo "ERROR: no se pudieron copiar los archivos subidos"; exit 1
fi
if ! tar -czf "$TMP/archivos" -C "$TMP" uploads || ! tar -tzf "$TMP/archivos" >/dev/null; then
    echo "ERROR: falló el empaquetado de archivos"; exit 1
fi

mv "$TMP/bd" "$DIR/marjin_${TS}_bd.dump" && mv "$TMP/archivos" "$DIR/marjin_${TS}_archivos.tar.gz" \
    || { echo "ERROR: no se pudieron guardar las copias"; exit 1; }
find "$DIR" -maxdepth 1 -name 'marjin_*' -mtime +"$RET" -delete
touch "$DIR/.ultimo_ok"
echo "Respaldo terminado: marjin_${TS}_bd.dump y marjin_${TS}_archivos.tar.gz"
