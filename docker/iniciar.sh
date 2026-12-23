#!/bin/bash
# Instala o actualiza MARJIN con Docker. Se ejecuta desde la carpeta docker/:
#   bash iniciar.sh
# Es seguro repetirlo: conserva .env, la base de datos y los archivos subidos.
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null || { echo "ERROR: Docker no está instalado."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "ERROR: falta el plugin 'docker compose'."; exit 1; }
[ -f ../requirements.txt ] || { echo "ERROR: no encuentro ../requirements.txt (docker/ debe estar dentro del repositorio marjin-backend)."; exit 1; }

sed -i 's/\r$//' tareas-diarias.sh respaldar.sh iniciar.sh 2>/dev/null || true

PRIMERA=0
if [ ! -f .env ]; then
    PRIMERA=1
    sed -e "s/__CLAVE_BD__/$(openssl rand -hex 24)/" -e "s/__CLAVE_SECRETA__/$(openssl rand -hex 32)/" \
        .env.ejemplo > .env
    chmod 600 .env
    echo "Creado .env con claves aleatorias."
fi
mkdir -p respaldos

# Respaldo previo si es una actualización y la base ya existe.
if [ "$PRIMERA" -eq 0 ] && docker compose ps --status running respaldo 2>/dev/null | grep -q respaldo; then
    echo "==> Respaldo previo"
    docker compose exec -T respaldo bash /respaldar.sh una-vez
fi

echo "==> Construyendo y levantando los contenedores"
docker compose up -d --build

echo -n "==> Esperando a la API"
for _ in $(seq 1 90); do
    if curl -fsS --max-time 3 "http://127.0.0.1:$(grep -E '^BACKEND_PORT=' .env | cut -d= -f2)/" >/dev/null 2>&1; then
        echo " lista."; break
    fi
    echo -n "."; sleep 2
done

if [ "$PRIMERA" -eq 1 ]; then
    echo "==> Creando usuarios iniciales (contraseña de prueba 12345678; se pide cambiarla al entrar)"
    docker compose exec -T backend python seed.py
fi

IP="$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"; [ -n "$IP" ] || IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "Dirección para la app de escritorio: http://${IP:-IP-DEL-SERVIDOR}:$(grep -E '^BACKEND_PORT=' .env | cut -d= -f2)"
docker compose ps
