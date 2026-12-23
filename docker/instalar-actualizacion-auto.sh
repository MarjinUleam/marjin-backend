#!/bin/bash
# Activa la actualización automática (cada minuto) desde GitHub.
#   sudo bash instalar-actualizacion-auto.sh
# Se ejecuta con el usuario dueño del checkout, que debe estar en el grupo "docker".
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Ejecútalo con sudo."; exit 1; }
cd "$(dirname "$0")"
DIR="$(pwd)"
USUARIO="${SUDO_USER:-$(stat -c '%U' "$DIR")}"
id -nG "$USUARIO" | grep -qw docker || { echo "El usuario $USUARIO no está en el grupo docker."; exit 1; }
sudo -u "$USUARIO" git -C "$DIR/.." remote get-url origin >/dev/null || { echo "El checkout no tiene remoto origin (clónalo con git clone)."; exit 1; }
chmod +x actualizar-auto.sh

cat > /etc/systemd/system/marjin-actualizacion.service <<UNIT
[Unit]
Description=Marjin - actualizar desde GitHub (main)
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=$USUARIO
WorkingDirectory=$DIR
ExecStart=/bin/bash $DIR/actualizar-auto.sh
StandardOutput=append:/var/log/marjin-actualizacion.log
StandardError=append:/var/log/marjin-actualizacion.log
UNIT

cat > /etc/systemd/system/marjin-actualizacion.timer <<UNIT
[Unit]
Description=Marjin - buscar cambios en GitHub cada minuto

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=5s
Unit=marjin-actualizacion.service

[Install]
WantedBy=timers.target
UNIT

touch /var/log/marjin-actualizacion.log
chown "$USUARIO" /var/log/marjin-actualizacion.log
systemctl daemon-reload
systemctl enable --now marjin-actualizacion.timer
echo "Listo. Registro: tail -f /var/log/marjin-actualizacion.log"
systemctl list-timers marjin-actualizacion.timer --no-pager
