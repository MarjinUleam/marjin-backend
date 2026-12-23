#!/bin/bash
# Funciones comunes de los scripts de Marjin en el servidor (se cargan con `. lib.sh`).

DIR_APP=/opt/marjin
DIR_DATOS=/var/lib/marjin
DIR_CONFIG=/etc/marjin
DIR_ESTADO="$DIR_DATOS/estado"
DIR_ARCHIVOS="$DIR_DATOS/uploads"
SSH_CONFIG_DIR="$DIR_CONFIG/ssh"

log() {
    printf '%s [marjin] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

# Bytes en texto legible (ej. "12.4 MB").
humano() {
    echo "$1" | awk '{
        if ($1 < 1024) printf "%d B", $1;
        else if ($1 < 1048576) printf "%.1f KB", $1 / 1024;
        else if ($1 < 1073741824) printf "%.1f MB", $1 / 1048576;
        else printf "%.2f GB", $1 / 1073741824 }'
}

tamano() {
    humano "$(stat -c %s "$1")"
}

# --- Configuración ------------------------------------------------------------

# Lee un archivo de configuración CLAVE=VALOR y exporta cada variable, SIN
# ejecutarlo como shell (una contraseña con $ o & no rompe nada). Es el mismo
# formato que entiende systemd en EnvironmentFile=: un valor por línea, los
# comentarios en su propia línea (nunca al final de una línea con valor).
cargar_config() {
    local archivo="$1" linea clave valor
    [ -r "$archivo" ] || return 0
    while IFS= read -r linea || [ -n "$linea" ]; do
        case "$linea" in ''|'#'*) continue ;; esac
        clave="${linea%%=*}"
        valor="${linea#*=}"
        clave="${clave//[[:space:]]/}"
        [[ "$clave" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
        if [[ "$valor" =~ ^\"(.*)\"$ ]] || [[ "$valor" =~ ^\'(.*)\'$ ]]; then
            valor="${BASH_REMATCH[1]}"
        fi
        export "$clave=$valor"
    done < "$archivo"
}

# Carga la configuración del servidor y deja lista la conexión a PostgreSQL
# (variables PG*) a partir de DATABASE_URL, para que pg_dump/pg_restore/psql
# funcionen sin pasar la contraseña por la línea de comandos.
cargar_configuracion() {
    cargar_config "$DIR_CONFIG/marjin.env"
    cargar_config "$DIR_CONFIG/respaldos.env"
    if [ -z "${DATABASE_URL:-}" ]; then
        log "ERROR: falta DATABASE_URL en $DIR_CONFIG/marjin.env"
        return 1
    fi
    eval "$(python3 - <<'PY'
import os, shlex
from urllib.parse import urlparse, unquote
u = urlparse(os.environ["DATABASE_URL"])
for clave, valor in (
    ("PGHOST", u.hostname or "localhost"),
    ("PGPORT", str(u.port or 5432)),
    ("PGUSER", unquote(u.username or "")),
    ("PGPASSWORD", unquote(u.password or "")),
    ("PGDATABASE", (u.path or "/").lstrip("/")),
):
    print(f"export {clave}={shlex.quote(valor)}")
PY
)"
}

# --- SSH hacia las otras máquinas ----------------------------------------------

SSH_ESTADO="$DIR_ESTADO/ssh"

# Opciones de ssh (también las usa rsync con -e). Devuelve una sola línea.
opciones_ssh() {
    mkdir -p "$SSH_ESTADO"
    chmod 700 "$SSH_ESTADO"
    local o="-o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3"

    local clave
    for clave in "$SSH_CONFIG_DIR/id_ed25519" "$SSH_CONFIG_DIR/id_ecdsa" "$SSH_CONFIG_DIR/id_rsa"; do
        if [ -f "$clave" ]; then
            o="$o -i $clave -o IdentitiesOnly=yes"
            break
        fi
    done

    # Si se entrega un known_hosts, se exige que las máquinas coincidan con él
    # (protege de que alguien se haga pasar por una de ellas). Si no, la primera
    # vez se acepta la huella de cada máquina y desde entonces se exige que no cambie.
    if [ -f "$SSH_CONFIG_DIR/known_hosts" ]; then
        o="$o -o UserKnownHostsFile=$SSH_CONFIG_DIR/known_hosts -o StrictHostKeyChecking=yes"
    else
        touch "$SSH_ESTADO/known_hosts"
        o="$o -o UserKnownHostsFile=$SSH_ESTADO/known_hosts -o StrictHostKeyChecking=accept-new"
    fi

    # Opcional: un archivo "config" de ssh para máquinas con puerto o usuario distintos.
    [ -f "$SSH_CONFIG_DIR/config" ] && o="$o -F $SSH_CONFIG_DIR/config"
    # Solo si se pidió un puerto: un -p en la línea de comandos pisaría el "Port"
    # que cada máquina tenga en el archivo config.
    [ -n "${BACKUP_SSH_PORT:-}" ] && o="$o -p $BACKUP_SSH_PORT"
    echo "$o"
}
