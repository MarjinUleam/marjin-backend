#!/bin/bash
# Resumen rápido del estado del servidor de Marjin.
#   sudo bash /opt/marjin/bin/estado.sh
if [ "$(id -u)" -ne 0 ]; then
    exec sudo bash "$0" "$@"
fi
. /opt/marjin/bin/lib.sh
cargar_configuracion 2>/dev/null

DIR="${BACKUP_LOCAL_DIR:-/var/backups/marjin}"

echo "=== Servidor de Marjin ==="
printf 'servicio:      %s\n' "$(systemctl is-active marjin-backend)"
if curl -fsS --max-time 5 "http://127.0.0.1:${MARJIN_PORT:-8000}/" >/dev/null 2>&1; then
    echo "respuesta:     responde en el puerto ${MARJIN_PORT:-8000}"
else
    echo "respuesta:     NO RESPONDE (mira: journalctl -u marjin-backend -n 50 --no-pager)"
fi
printf 'base de datos: %s\n' "$(systemctl is-active postgresql)"
echo
echo "=== Tareas programadas (próxima ejecución) ==="
systemctl list-timers 'marjin-*' --no-pager 2>/dev/null | awk 'NR==1 || /marjin/' | cut -c1-150
echo
echo "=== Actualizaciones del servidor ==="
cargar_config /etc/marjin/actualizaciones.env
printf 'automáticas:   %s\n' "${UPDATE_ENABLED:-0} (1 = activadas, 0 = pausadas)"
printf 'rama:          %s\n' "${UPDATE_BRANCH:-main}"
printf 'versión:       %s\n' "$(cat "$DIR_ESTADO/commit_backend" 2>/dev/null || echo sin-registro)"
echo
echo "=== Último respaldo ==="
if [ -f "$DIR_ESTADO/estado.txt" ]; then
    cat "$DIR_ESTADO/estado.txt"
else
    echo "(todavía no se ha hecho ninguno)"
fi
echo
echo "=== Las 5 copias más recientes guardadas en este servidor ==="
ls -1t "$DIR"/marjin_*.sha256 2>/dev/null | head -5 | sed 's#.*/marjin_##; s#\.sha256##'
echo
echo "=== Servicios con fallos ==="
systemctl list-units --failed --no-legend --plain 'marjin-*' 2>/dev/null | grep . || echo "(ninguno)"
echo
echo "=== Espacio en disco ==="
df -h / "$DIR" 2>/dev/null | awk 'NR==1 || !visto[$1]++'
