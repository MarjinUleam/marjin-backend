#!/bin/bash
# Restaura un respaldo de Marjin (base de datos y archivos subidos).
#
#   sudo /opt/marjin/bin/restaurar.sh                 lista los respaldos disponibles
#   sudo /opt/marjin/bin/restaurar.sh MARCA           restaura ese respaldo completo
#       opciones:  --solo-bd  |  --solo-archivos  |  --si (no pedir confirmación)
#
# MARCA es la fecha del respaldo tal como la muestra la lista, por ejemplo
# 2026-09-19_020000. Las copias deben estar en la carpeta de respaldos
# (BACKUP_LOCAL_DIR, /var/backups/marjin por defecto).
#
# ATENCIÓN: restaurar REEMPLAZA los datos actuales. El script apaga el servidor de
# Marjin mientras restaura y lo vuelve a encender al terminar.
set -uo pipefail
. /opt/marjin/bin/lib.sh

if [ "$(id -u)" -ne 0 ]; then
    echo "Este script necesita permisos de administrador: ejecútalo con sudo."
    exit 1
fi
cargar_configuracion || exit 1

DIR="${BACKUP_LOCAL_DIR:-/var/backups/marjin}"
MARCA=""
SOLO_BD=0
SOLO_ARCHIVOS=0
SI=0

for arg in "$@"; do
    case "$arg" in
        --solo-bd) SOLO_BD=1 ;;
        --solo-archivos) SOLO_ARCHIVOS=1 ;;
        --si) SI=1 ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        -*) echo "Opción desconocida: $arg"; exit 2 ;;
        *) MARCA="$arg" ;;
    esac
done

listar() {
    local hay=0 s marca extra total f
    echo "Respaldos completos disponibles en $DIR (el más reciente primero):"
    for s in $(ls -1 "$DIR"/marjin_*.sha256 2>/dev/null | sort -r); do
        marca="$(basename "$s" .sha256)"
        marca="${marca#marjin_}"
        extra=""
        ls "$DIR/marjin_${marca}_"*.enc >/dev/null 2>&1 && extra=" [cifrado]"
        total=0
        for f in "$DIR/marjin_${marca}_"*; do
            total=$((total + $(stat -c %s "$f")))
        done
        echo "  $marca  ($(humano "$total"))$extra"
        hay=1
    done
    [ "$hay" -eq 0 ] && echo "  (ninguno)"
    echo
    echo "Para restaurar uno:  sudo /opt/marjin/bin/restaurar.sh MARCA"
}

if [ -z "$MARCA" ]; then
    listar
    exit 0
fi

SUMAS="$DIR/marjin_${MARCA}.sha256"
if [ ! -f "$SUMAS" ]; then
    echo "No existe un respaldo completo con la marca '$MARCA'."
    listar
    exit 1
fi

# --- Comprobar que los archivos del respaldo no se dañaron -------------------
echo "Comprobando la integridad del respaldo $MARCA ..."
if ! (cd "$DIR" && sha256sum -c "marjin_${MARCA}.sha256" >/dev/null 2>&1); then
    echo "ERROR: el respaldo $MARCA está dañado (no coinciden las huellas sha256). No se restaura."
    exit 1
fi
echo "  correcto."

BD="$(ls "$DIR/marjin_${MARCA}_bd.dump"* 2>/dev/null | head -1)"
ARCH="$(ls "$DIR/marjin_${MARCA}_archivos.tar.gz"* 2>/dev/null | head -1)"

# Si está cifrado se descifra a un archivo temporal (que se borra al terminar).
TMP="$(mktemp -d)"
REINICIAR=0
terminar() {
    rm -rf "$TMP"
    # Si se apagó el servidor para restaurar, se vuelve a encender pase lo que pase.
    if [ "$REINICIAR" -eq 1 ]; then
        echo
        echo "Encendiendo el servidor de Marjin..."
        systemctl start marjin-backend
        for _ in $(seq 1 60); do
            if curl -fsS --max-time 3 "http://127.0.0.1:${MARJIN_PORT:-8000}/" >/dev/null 2>&1; then
                echo "  el servidor responde."
                return
            fi
            sleep 1
        done
        echo "  ATENCIÓN: el servidor no respondió en 60 segundos. Revisa: journalctl -u marjin-backend -n 50 --no-pager"
    fi
}
trap terminar EXIT

descifrar() {
    local origen="$1" salida="$2"
    case "$origen" in
        *.enc)
            if [ -z "${BACKUP_PASSPHRASE:-}" ]; then
                echo "ERROR: este respaldo está cifrado y falta BACKUP_PASSPHRASE en $DIR_CONFIG/respaldos.env."
                exit 1
            fi
            if ! openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE -in "$origen" -out "$salida" 2>/dev/null; then
                echo "ERROR: no se pudo descifrar $(basename "$origen"): ¿es la misma BACKUP_PASSPHRASE con la que se cifró?"
                exit 1
            fi
            ;;
        *) cp "$origen" "$salida" ;;
    esac
}

# Descifrar ANTES de apagar nada: si la frase está mal, no se toca el servidor.
[ "$SOLO_ARCHIVOS" -ne 1 ] && { [ -n "$BD" ] || { echo "ERROR: el respaldo $MARCA no trae base de datos."; exit 1; }; descifrar "$BD" "$TMP/bd.dump"; }
[ "$SOLO_BD" -ne 1 ] && { [ -n "$ARCH" ] || { echo "ERROR: el respaldo $MARCA no trae archivos."; exit 1; }; descifrar "$ARCH" "$TMP/archivos.tar.gz"; }

# --- Confirmación --------------------------------------------------------------
if [ "$SI" -ne 1 ]; then
    echo
    echo "Esto REEMPLAZA los datos actuales de Marjin por los del respaldo $MARCA:"
    [ "$SOLO_ARCHIVOS" -ne 1 ] && echo "  - la base de datos '${PGDATABASE}' se borra y se vuelve a crear"
    [ "$SOLO_BD" -ne 1 ] && echo "  - los archivos subidos se copian encima de los actuales"
    echo "  - el servidor de Marjin se apaga unos instantes mientras se restaura"
    printf 'Escribe RESTAURAR para continuar: '
    read -r respuesta
    if [ "$respuesta" != "RESTAURAR" ]; then
        echo "Cancelado. No se cambió nada."
        exit 1
    fi
fi

# --- Apagar el servidor ----------------------------------------------------------
if systemctl is-active --quiet marjin-backend; then
    echo "Apagando el servidor de Marjin..."
    systemctl stop marjin-backend
    REINICIAR=1
fi

# --- Base de datos ---------------------------------------------------------------
if [ "$SOLO_ARCHIVOS" -ne 1 ]; then
    otras="$(psql -tAq -c "select count(*) from pg_stat_activity where datname = current_database() and pid <> pg_backend_pid()" 2>/dev/null || echo "?")"
    if [ "$otras" != "0" ]; then
        echo "ERROR: la base de datos está en uso ($otras conexiones abiertas) por algo que no es Marjin. No se restaura."
        exit 1
    fi

    echo "Restaurando la base de datos (todo o nada: si algo falla, se conservan los datos actuales)..."
    if pg_restore -d "$PGDATABASE" --clean --if-exists --no-owner --no-privileges --single-transaction --exit-on-error "$TMP/bd.dump"; then
        echo "  base de datos restaurada."
    else
        echo "ERROR: no se pudo restaurar la base de datos. Los datos actuales no se modificaron."
        exit 1
    fi
fi

# --- Archivos subidos ------------------------------------------------------------
if [ "$SOLO_BD" -ne 1 ]; then
    echo "Restaurando los archivos subidos..."
    if tar -xzf "$TMP/archivos.tar.gz" -C "$DIR_DATOS" && chown -R marjin:marjin "$DIR_ARCHIVOS"; then
        echo "  archivos restaurados en $DIR_ARCHIVOS."
    else
        echo "ERROR: no se pudieron restaurar los archivos."
        exit 1
    fi
fi

echo
echo "Restauración terminada. (Al encender, el servidor actualiza solo el esquema si el respaldo era de una versión anterior.)"
