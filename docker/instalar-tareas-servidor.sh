#!/bin/bash
# Programa en este servidor (systemd) las tareas diarias (07:00) y el respaldo (02:00).
#   sudo bash instalar-tareas-servidor.sh
# Otras horas:  sudo HORA_TAREAS=06:30 HORA_RESPALDO=01:00 bash instalar-tareas-servidor.sh
# Se ejecutan con el usuario dueño del checkout, que debe estar en el grupo "docker".
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Ejecútalo con sudo."; exit 1; }
cd "$(dirname "$0")"
DIR="$(pwd)"
USUARIO="${SUDO_USER:-$(stat -c '%U' "$DIR")}"
[ "$USUARIO" = root ] || id -nG "$USUARIO" | grep -qw docker || { echo "El usuario $USUARIO no está en el grupo docker."; exit 1; }

programar() {  # programar NOMBRE DESCRIPCION SCRIPT HORA
    cat > "/etc/systemd/system/$1.service" <<UNIT
[Unit]
Description=Marjin - $2
After=docker.service postgresql.service

[Service]
Type=oneshot
User=$USUARIO
WorkingDirectory=$DIR
ExecStart=/bin/bash "$DIR/$3"
UNIT
    cat > "/etc/systemd/system/$1.timer" <<UNIT
[Unit]
Description=Marjin - $2 (diario)

[Timer]
OnCalendar=*-*-* $4:00
# Si el servidor estaba apagado a esa hora, se ejecuta al encender.
Persistent=true

[Install]
WantedBy=timers.target
UNIT
}

programar marjin-docker-tareas "tareas diarias" tareas-diarias.sh "${HORA_TAREAS:-07:00}"
programar marjin-docker-respaldo "respaldo" respaldar.sh "${HORA_RESPALDO:-02:00}"
systemctl daemon-reload
systemctl enable --now marjin-docker-tareas.timer marjin-docker-respaldo.timer
systemctl list-timers 'marjin-docker-*' --no-pager
echo "Registro: journalctl -u marjin-docker-respaldo -u marjin-docker-tareas"
