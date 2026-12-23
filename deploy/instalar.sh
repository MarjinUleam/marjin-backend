#!/bin/bash
# Instala Marjin en un servidor Linux (Ubuntu o Debian), sin Docker.
#
#   sudo bash deploy/instalar.sh
#
# Deja funcionando: PostgreSQL, el servidor de Marjin como servicio de systemd, las
# tareas diarias, los respaldos automáticos y el vigilante. Es seguro repetirlo: no pisa
# las contraseñas ni la configuración que ya existen (por eso también sirve para
# actualizar; lo normal es usar deploy/actualizar.sh, que además hace un respaldo antes).
#
#   --seed       crea los usuarios iniciales (Gerente y Administrador) aunque no sea la primera vez
#   --sin-seed   no los crea aunque sea la primera vez
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SEED=auto
for arg in "$@"; do
    case "$arg" in
        --seed) SEED=si ;;
        --sin-seed) SEED=no ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        *) echo "Opción desconocida: $arg"; exit 2 ;;
    esac
done

paso() { echo; echo "==> $*"; }
falla() { echo "ERROR: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || falla "ejecútalo con sudo:  sudo bash deploy/instalar.sh"
[ -d "$REPO/app" ] || falla "no encuentro la carpeta app/ junto a deploy/ ($REPO)."
command -v apt-get >/dev/null || falla "este instalador es para Ubuntu/Debian (necesita apt-get)."
if [ -r /etc/os-release ]; then
    . /etc/os-release
    case "${ID:-}" in
        ubuntu|debian) ;;
        *) echo "AVISO: está pensado para Ubuntu/Debian; detecté '${ID:-desconocido}'. Continúo de todos modos." ;;
    esac
fi

DIR_APP=/opt/marjin
DIR_DATOS=/var/lib/marjin
DIR_CONFIG=/etc/marjin

# ---------------------------------------------------------------------------------
paso "Instalando los programas del sistema (PostgreSQL, Python, rsync...)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq postgresql postgresql-client python3 python3-venv python3-pip \
    rsync openssh-client curl ca-certificates openssl util-linux git >/dev/null
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || falla "se necesita Python 3.10 o más nuevo (este servidor tiene $(python3 -V)). Usa Ubuntu 24.04 o Debian 12."

# ---------------------------------------------------------------------------------
paso "Creando el usuario del sistema y las carpetas"
if ! id marjin >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$DIR_DATOS" --shell /usr/sbin/nologin marjin
fi
install -d -o root   -g root   -m 755 "$DIR_APP" "$DIR_APP/bin"
install -d -o marjin -g marjin -m 750 "$DIR_DATOS" "$DIR_DATOS/uploads" "$DIR_DATOS/estado"
install -d -o marjin -g marjin -m 700 "$DIR_DATOS/estado/ssh"
install -d -o root   -g marjin -m 750 "$DIR_CONFIG"
install -d -o marjin -g marjin -m 700 "$DIR_CONFIG/ssh" /var/backups/marjin

# ---------------------------------------------------------------------------------
paso "Copiando el código a $DIR_APP"
# Nunca se copia lo local del desarrollador: ni su .env (secretos), ni su venv, ni sus archivos subidos.
rsync -a --delete \
    --exclude 'venv/' --exclude '__pycache__/' --exclude '*.pyc' --exclude '.pytest_cache/' \
    --exclude 'tests/' --exclude '.env' --exclude '.env.*' --exclude 'uploads/' \
    --exclude '/deploy/' --exclude '/docker/' --exclude '/docs/' --exclude '/.git/' --exclude '/.github/' \
    --exclude '/.gitignore' --exclude '/.gitattributes' --exclude '/README.md' --exclude '/LICENSE' \
    "$REPO/" "$DIR_APP/backend/"
chown -R root:root "$DIR_APP/backend"
chmod -R u=rwX,go=rX "$DIR_APP/backend"

# El lote privado de clientes solo lo necesita el importador ejecutado con sudo.
if [ -f "$DIR_APP/backend/datos/clientes_preparados.json" ]; then
    chmod 700 "$DIR_APP/backend/datos"
    chmod 600 "$DIR_APP/backend/datos/clientes_preparados.json"
fi
if [ -f "$REPO/datos/clientes_preparados.json" ]; then
    chmod 700 "$REPO/datos"
    chmod 600 "$REPO/datos/clientes_preparados.json"
fi

install -m 755 -t "$DIR_APP/bin" "$REPO"/deploy/bin/*.sh
install -m 644 "$REPO/README.md" "$DIR_APP/README.md"
install -m 644 -t /etc/systemd/system "$REPO"/deploy/systemd/marjin-*.service "$REPO"/deploy/systemd/marjin-*.timer
# Por si los archivos llegaron con finales de línea de Windows (CRLF), que romperían los scripts.
sed -i 's/\r$//' "$DIR_APP"/bin/*.sh /etc/systemd/system/marjin-*

# ---------------------------------------------------------------------------------
paso "Preparando Python (la primera vez puede tardar unos minutos)"
[ -x "$DIR_APP/venv/bin/python" ] || python3 -m venv "$DIR_APP/venv"
"$DIR_APP/venv/bin/pip" install --quiet --upgrade pip
"$DIR_APP/venv/bin/pip" install --quiet -r "$DIR_APP/backend/requirements.txt"

# ---------------------------------------------------------------------------------
paso "Configurando el servidor y la base de datos"
PRIMERA_VEZ=0
if [ ! -f "$DIR_CONFIG/marjin.env" ]; then
    PRIMERA_VEZ=1
    sed -e "s/__CLAVE_BD__/$(openssl rand -hex 24)/" -e "s/__CLAVE_SECRETA__/$(openssl rand -hex 32)/" \
        "$REPO/deploy/config/marjin.env.ejemplo" > "$DIR_CONFIG/marjin.env"
    echo "  creado $DIR_CONFIG/marjin.env (con contraseñas generadas al azar)"
fi
chown root:marjin "$DIR_CONFIG/marjin.env"
chmod 640 "$DIR_CONFIG/marjin.env"

if [ ! -f "$DIR_CONFIG/respaldos.env" ]; then
    install -m 640 -o root -g marjin "$REPO/deploy/config/respaldos.env.ejemplo" "$DIR_CONFIG/respaldos.env"
    echo "  creado $DIR_CONFIG/respaldos.env"
fi

# El checkout se conserva para las comprobaciones periódicas. Git siempre
# se ejecuta como su dueño, con las mismas claves SSH que usó para clonarlo.
GIT_OWNER="${UPDATE_USER:-${SUDO_USER:-$(stat -c '%U' "$REPO")}}"
SOURCE_GIT=0
if [ -e "$REPO/.git" ] && sudo -H -u "$GIT_OWNER" git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    SOURCE_GIT=1
fi
if [ ! -f "$DIR_CONFIG/actualizaciones.env" ]; then
    install -m 640 -o root -g marjin "$REPO/deploy/config/actualizaciones.env.ejemplo" "$DIR_CONFIG/actualizaciones.env"
    if [ "$SOURCE_GIT" -eq 1 ]; then
        ORIGEN="$(sudo -H -u "$GIT_OWNER" git -C "$REPO" remote get-url origin 2>/dev/null || true)"
        RAMA="$(sudo -H -u "$GIT_OWNER" git -C "$REPO" branch --show-current)"
        case "$ORIGEN" in
            https://github.com/NAVAS2002/MARJIN-SISTEMA.git|https://github.com/NAVAS2002/MARJIN-SISTEMA|git@github.com:NAVAS2002/MARJIN-SISTEMA.git)
                if [ "$RAMA" = "main" ]; then
                    printf 'UPDATE_ENABLED=1\nUPDATE_REPO=%s\nUPDATE_BRANCH=main\nUPDATE_USER=%s\n' "$REPO" "$GIT_OWNER" > "$DIR_CONFIG/actualizaciones.env"
                fi
                ;;
        esac
    fi
fi
chown root:marjin "$DIR_CONFIG/actualizaciones.env"
chmod 640 "$DIR_CONFIG/actualizaciones.env"

# La contraseña de la base sale del archivo de configuración (única fuente de verdad).
# shellcheck disable=SC1091
. "$DIR_APP/bin/lib.sh"
cargar_config "$DIR_CONFIG/marjin.env"
DB_PASS="$(python3 - <<'PY'
import os
from urllib.parse import urlparse, unquote
print(unquote(urlparse(os.environ["DATABASE_URL"]).password or ""))
PY
)"
[ -n "$DB_PASS" ] || falla "no pude leer la contraseña de la base desde DATABASE_URL en $DIR_CONFIG/marjin.env."

systemctl enable --now postgresql >/dev/null 2>&1 || true
for _ in $(seq 1 30); do
    (cd / && sudo -u postgres pg_isready -q) && break
    sleep 1
done
pg() { (cd / && sudo -u postgres psql -v ON_ERROR_STOP=1 -q "$@"); }

if [ "$(pg -tAc "select 1 from pg_roles where rolname = 'marjin'")" != "1" ]; then
    pg -c "CREATE ROLE marjin LOGIN"
fi
# La contraseña viaja por la entrada estándar, no por la línea de comandos.
printf "ALTER ROLE marjin WITH LOGIN PASSWORD '%s';\n" "$DB_PASS" | pg
if [ "$(pg -tAc "select 1 from pg_database where datname = 'marjin'")" != "1" ]; then
    if ! (cd / && sudo -u postgres createdb -O marjin -E UTF8 marjin 2>/dev/null); then
        # El servidor usa otra codificación por defecto: se crea desde la plantilla limpia.
        (cd / && sudo -u postgres createdb -O marjin -T template0 -E UTF8 --locale=C.UTF-8 marjin)
    fi
    echo "  creada la base de datos 'marjin'"
fi

escucha="$(pg -tAc "show listen_addresses")"
if [ "$escucha" != "localhost" ] && [ "$escucha" != "127.0.0.1" ]; then
    echo "AVISO: PostgreSQL escucha en '$escucha'. Marjin solo lo necesita en este mismo servidor:"
    echo "       ponle listen_addresses = 'localhost' en postgresql.conf para no exponerlo a la red."
fi

# Clave SSH con la que el servidor enviará los respaldos a las otras máquinas.
if [ ! -f "$DIR_CONFIG/ssh/id_ed25519" ]; then
    (cd / && sudo -u marjin ssh-keygen -q -t ed25519 -N "" -C "respaldos-marjin@$(hostname)" -f "$DIR_CONFIG/ssh/id_ed25519")
    echo "  creada la clave SSH para enviar respaldos"
fi

# ---------------------------------------------------------------------------------
paso "Encendiendo los servicios"
systemctl daemon-reload
systemctl enable marjin-backend.service marjin-tareas-diarias.timer marjin-respaldo.timer marjin-vigilante.timer marjin-actualizacion.timer >/dev/null 2>&1
# restart (y no solo start): en una actualización toma el código nuevo y vuelve a migrar la base.
systemctl restart marjin-backend.service
systemctl start marjin-tareas-diarias.timer marjin-respaldo.timer marjin-vigilante.timer marjin-actualizacion.timer
sudo -u marjin touch "$DIR_DATOS/estado/instalado" 2>/dev/null || true

PUERTO="${MARJIN_PORT:-8000}"
echo -n "  esperando a que el servidor responda"
LISTO=0
for _ in $(seq 1 120); do
    if curl -fsS --max-time 3 "http://127.0.0.1:$PUERTO/" >/dev/null 2>&1; then
        LISTO=1
        break
    fi
    echo -n "."
    sleep 1
done
echo
if [ "$LISTO" -ne 1 ]; then
    journalctl -u marjin-backend -n 40 --no-pager || true
    falla "el servidor no respondió en 2 minutos. Revisa el registro de arriba."
fi
echo "  el servidor responde."

# ---------------------------------------------------------------------------------
if [ "$SEED" = "si" ] || { [ "$SEED" = "auto" ] && [ "$PRIMERA_VEZ" -eq 1 ]; }; then
    paso "Creando los usuarios iniciales (Gerente y Administrador)"
    echo "  Contraseña de prueba 12345678 (o MARJIN_PASSWORD_INICIAL); se pide cambiarla al primer inicio de sesión."
    (cd "$DIR_DATOS" && sudo -u marjin env PYTHONPATH="$DIR_APP/backend" PYTHONDONTWRITEBYTECODE=1 \
        bash -c ". $DIR_APP/bin/lib.sh; cargar_config $DIR_CONFIG/marjin.env; exec $DIR_APP/venv/bin/python $DIR_APP/backend/seed.py")
fi

# Registrar la versión solo después de comprobar el servicio y el arranque.
if [ "$SOURCE_GIT" -eq 1 ] && [ -z "$(sudo -H -u "$GIT_OWNER" git -C "$REPO" status --porcelain)" ]; then
    sudo -H -u "$GIT_OWNER" git -C "$REPO" rev-parse HEAD > "$DIR_DATOS/estado/commit_backend"
else
    rm -f "$DIR_DATOS/estado/commit_backend"
fi

# ---------------------------------------------------------------------------------
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
ZONA="$(timedatectl show -p Timezone --value 2>/dev/null || echo desconocida)"
echo
echo "=============================================================================="
if [ "$PRIMERA_VEZ" -eq 1 ]; then echo " Marjin quedó instalado."; else echo " Marjin quedó actualizado."; fi
echo "=============================================================================="
echo " Dirección para la app de escritorio:   http://${IP:-IP-DEL-SERVIDOR}:${PUERTO}"
echo " Estado del servidor:                   sudo bash $DIR_APP/bin/estado.sh"
echo " Registro del servidor:                 journalctl -u marjin-backend -f"
echo " Actualizaciones del servidor:          /etc/marjin/actualizaciones.env (cada 15 minutos si están activadas)"
echo " Guía completa:                         $DIR_APP/README.md"
if [ "$PRIMERA_VEZ" -eq 1 ]; then
    echo
    echo " Pendiente (ver la guía, sección Respaldos):"
    N=1
    if [ "$ZONA" != "America/Guayaquil" ]; then
        echo "  $N. Zona horaria del servidor: ahora es '$ZONA'. Las horas de los respaldos y de las tareas"
        echo "     diarias son las del servidor; para Ecuador:"
        echo "       sudo timedatectl set-timezone America/Guayaquil"
        N=$((N + 1))
    fi
    echo "  $N. Máquinas que recibirán copias de seguridad: instala esta clave pública en cada una"
    echo "     y escribe sus direcciones en $DIR_CONFIG/respaldos.env (BACKUP_DESTINATIONS):"
    echo "       $(cat "$DIR_CONFIG/ssh/id_ed25519.pub")"
    N=$((N + 1))
    echo "  $N. Recomendado: una frase de cifrado (BACKUP_PASSPHRASE)."
    N=$((N + 1))
    echo "  $N. Firewall: permite el puerto $PUERTO solo desde la red de la empresa (ver la guía)."
fi
