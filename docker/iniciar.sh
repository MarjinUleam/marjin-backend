#!/bin/bash
# Instala o actualiza MARJIN en este servidor. Se ejecuta desde la carpeta docker/:
#   bash iniciar.sh
# La API corre en Docker; PostgreSQL, las tareas diarias y los respaldos, en el servidor.
# Es seguro repetirlo: conserva .env, la base de datos y los archivos subidos.
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null || { echo "ERROR: Docker no está instalado."; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "ERROR: falta el plugin 'docker compose'."; exit 1; }
command -v psql >/dev/null || { echo "ERROR: PostgreSQL no está instalado (sudo apt install postgresql)."; exit 1; }
[ -f ../requirements.txt ] || { echo "ERROR: no encuentro ../requirements.txt (docker/ debe estar dentro del repositorio marjin-backend)."; exit 1; }

. ./comun.sh

if [ ! -f .env ]; then
    sed -e "s/__CLAVE_BD__/$(openssl rand -hex 24)/" -e "s/__CLAVE_SECRETA__/$(openssl rand -hex 32)/" \
        -e 's/\r$//' .env.ejemplo > .env
    chmod 600 .env
    echo "Creado .env con claves aleatorias."
fi
if [ -z "$(leer_env DB_PASSWORD)" ]; then
    echo "ERROR: a .env le falta DB_PASSWORD. Si vienes de la versión con PostgreSQL en Docker,"
    echo "sigue antes la sección 'Pasar la base de Docker al servidor' de la guía."
    exit 1
fi
cargar_bd

if ! psql -w -c 'SELECT 1' >/dev/null 2>&1; then
    [ "$PGHOST" = 127.0.0.1 ] || { echo "ERROR: no hay conexión con la base en $PGHOST:$PGPORT. Revisa .env."; exit 1; }
    echo "==> Creando el usuario y la base '$PGDATABASE' en PostgreSQL (pide sudo)"
    export MARJIN_DB_USER="$PGUSER" MARJIN_DB_PASSWORD="$PGPASSWORD" MARJIN_DB_NAME="$PGDATABASE"
    como_postgres() {
        sudo --preserve-env=MARJIN_DB_USER,MARJIN_DB_PASSWORD,MARJIN_DB_NAME -u postgres psql -X -q -p "$PGPORT" -d postgres "$@"
    }
    como_postgres < crear-base.sql
    # El contenedor llega por la red interna de Docker: se acepta solo esa red, usuario y base.
    HBA="$(como_postgres -Atc 'SHOW hba_file')"
    REGLA="host $PGDATABASE $PGUSER 172.16.0.0/12 scram-sha-256"
    sudo grep -qxF "$REGLA" "$HBA" || echo "$REGLA" | sudo tee -a "$HBA" >/dev/null
    como_postgres -c "ALTER SYSTEM SET listen_addresses = '*'"
    sudo systemctl restart postgresql
    for _ in $(seq 1 15); do psql -w -c 'SELECT 1' >/dev/null 2>&1 && break; sleep 1; done
    psql -w -c 'SELECT 1' >/dev/null || { echo "ERROR: no se pudo conectar con la base recién creada."; exit 1; }
fi

# Respaldo previo si es una actualización.
if [ -n "$(docker compose ps -a -q backend)" ]; then
    echo "==> Respaldo previo"
    bash respaldar.sh || { echo "ERROR: el respaldo previo falló; no se actualiza."; exit 1; }
fi

echo "==> Construyendo y levantando la API"
docker compose up -d --build --remove-orphans

PUERTO="$(leer_env BACKEND_PORT 8000)"
LISTA=0
echo -n "==> Esperando a la API"
for _ in $(seq 1 90); do
    if curl -fsS --max-time 3 "http://127.0.0.1:$PUERTO/" >/dev/null 2>&1; then LISTA=1; echo " lista."; break; fi
    echo -n "."; sleep 2
done
if [ "$LISTA" -eq 0 ]; then
    echo; echo "ERROR: la API no respondió. Revisa: docker compose logs backend"
    echo "Si no conecta con PostgreSQL y usas ufw: sudo ufw allow from 172.16.0.0/12 to any port $PGPORT proto tcp"
    exit 1
fi

if [ "$(psql -w -Atc 'SELECT count(*) FROM usuarios')" = 0 ]; then
    echo "==> Creando usuarios iniciales (se pide cambiar la contraseña al entrar)"
    # Opcionales: MARJIN_CORREO_GERENTE, MARJIN_CORREO_ADMINISTRADOR y MARJIN_PASSWORD_INICIAL.
    docker compose exec -T \
        -e MARJIN_CORREO_GERENTE="${MARJIN_CORREO_GERENTE:-}" \
        -e MARJIN_CORREO_ADMINISTRADOR="${MARJIN_CORREO_ADMINISTRADOR:-}" \
        -e MARJIN_PASSWORD_INICIAL="${MARJIN_PASSWORD_INICIAL:-}" \
        backend python seed.py
fi

echo "==> Programando tareas diarias y respaldos en el servidor (pide sudo)"
sudo bash instalar-tareas-servidor.sh

IP="$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"; [ -n "$IP" ] || IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "Dirección para la app de escritorio: http://${IP:-IP-DEL-SERVIDOR}:$PUERTO"
docker compose ps
