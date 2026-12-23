#!/bin/bash
# Respaldo completo de Marjin.
#
#   1. Copia la base de datos (pg_dump) y la comprueba.
#   2. Empaqueta los archivos subidos (documentos, comprobantes, avatares).
#   3. Los cifra si hay BACKUP_PASSPHRASE y calcula sus huellas (sha256).
#   4. Borra las copias locales más viejas que BACKUP_RETENTION_DAYS.
#   5. Envía las copias a las otras máquinas (BACKUP_DESTINATIONS) por SSH.
#   6. Si algo falla, lo deja en el registro y termina con error.
#
# Lo lanza el temporizador marjin-respaldo.timer (todas las noches). A mano:
#   sudo systemctl start marjin-respaldo.service
#   journalctl -u marjin-respaldo -n 30 --no-pager
set -uo pipefail
. /opt/marjin/bin/lib.sh
cargar_configuracion || exit 1

DIR="${BACKUP_LOCAL_DIR:-/var/backups/marjin}"
ESTADO="$DIR_ESTADO"
ARCHIVOS="$DIR_ARCHIVOS"
RET_LOCAL="${BACKUP_RETENTION_DAYS:-14}"
RET_REMOTA="${BACKUP_REMOTE_RETENTION_DAYS:-30}"
DESTINOS_TXT="${BACKUP_DESTINATIONS:-}"

# Las copias tienen datos de clientes: solo el usuario del sistema las lee (y se
# cifran, si se configuró).
umask 077

mkdir -p "$DIR" "$ESTADO"

# Un solo respaldo a la vez (por ejemplo, uno manual mientras corre el programado).
exec 9>"$ESTADO/respaldo.lock"
if ! flock -n 9; then
    log "Ya hay un respaldo en curso; se omite este."
    exit 0
fi

TS="$(date '+%Y-%m-%d_%H%M%S')"
FALLOS=()
RESUMEN=()
falla() {
    FALLOS+=("$1")
    log "ERROR: $1"
}

# Los archivos a medio escribir empiezan con ".tmp_" y solo se les pone su
# nombre definitivo cuando están completos y verificados: así nunca se envía
# ni se conserva un respaldo a medias.
trap 'rm -f "$DIR"/.tmp_marjin_* "$ESTADO"/salida_*.tmp 2>/dev/null' EXIT

log "=== Inicio del respaldo $TS ==="

# --- 1) Base de datos ---------------------------------------------------------
BD="$DIR/marjin_${TS}_bd.dump"
BD_TMP="$DIR/.tmp_marjin_${TS}_bd.dump"
log "Respaldando la base de datos..."
if pg_dump -Fc -f "$BD_TMP" 2>"$ESTADO/salida_bd.tmp"; then
    # Comprobar que el archivo se puede leer de vuelta (no basta con que pg_dump no falle).
    if pg_restore -l "$BD_TMP" >/dev/null 2>&1 && [ "$(stat -c %s "$BD_TMP")" -gt 1024 ]; then
        mv "$BD_TMP" "$BD"
        log "Base de datos respaldada: $(basename "$BD") ($(tamano "$BD"))"
    else
        falla "El respaldo de la base de datos quedó incompleto o ilegible."
    fi
else
    falla "pg_dump falló: $(tr '\n' ' ' < "$ESTADO/salida_bd.tmp")"
fi

# --- 2) Archivos subidos ------------------------------------------------------
ARCH="$DIR/marjin_${TS}_archivos.tar.gz"
ARCH_TMP="$DIR/.tmp_marjin_${TS}_archivos.tar.gz"
log "Empaquetando los archivos subidos..."
if [ -d "$ARCHIVOS" ]; then
    tar -czf "$ARCH_TMP" -C "$DIR_DATOS" uploads 2>"$ESTADO/salida_tar.tmp"
    rc=$?
    # rc=1 significa que algún archivo cambió mientras se leía (alguien subió un
    # documento justo en ese momento): el paquete sirve. rc>=2 es un error de verdad.
    if [ "$rc" -le 1 ] && tar -tzf "$ARCH_TMP" >/dev/null 2>&1; then
        mv "$ARCH_TMP" "$ARCH"
        log "Archivos respaldados: $(basename "$ARCH") ($(tamano "$ARCH"))"
    else
        falla "No se pudieron empaquetar los archivos subidos: $(tr '\n' ' ' < "$ESTADO/salida_tar.tmp")"
    fi
else
    falla "No se encontró la carpeta de archivos subidos ($ARCHIVOS)."
fi

# --- 3) Cifrado (opcional) y huellas -----------------------------------------
if [ "${#FALLOS[@]}" -eq 0 ] && [ -n "${BACKUP_PASSPHRASE:-}" ]; then
    for f in "$BD" "$ARCH"; do
        tmp="$DIR/.tmp_marjin_$(basename "$f").enc"
        if openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE -in "$f" -out "$tmp" 2>/dev/null; then
            mv "$tmp" "$f.enc"
            rm -f "$f"
        else
            falla "No se pudo cifrar $(basename "$f")."
        fi
    done
    [ "${#FALLOS[@]}" -eq 0 ] && log "Copias cifradas con AES-256."
fi

if [ "${#FALLOS[@]}" -eq 0 ]; then
    # El archivo .sha256 marca el respaldo como COMPLETO: restaurar.sh solo
    # ofrece los respaldos que lo tienen.
    (cd "$DIR" && sha256sum marjin_"${TS}"_* > ".tmp_marjin_${TS}.sha256" && mv ".tmp_marjin_${TS}.sha256" "marjin_${TS}.sha256") \
        || falla "No se pudieron calcular las huellas (sha256)."
fi

# Si algo falló al CREAR el respaldo, no se deja nada a medias en disco (por
# ejemplo, una copia sin cifrar de un respaldo que iba a ir cifrado). Los fallos
# de más abajo (envío a otras máquinas) no borran nada: la copia local es buena.
if [ "${#FALLOS[@]}" -gt 0 ]; then
    rm -f "$DIR"/marjin_"${TS}"_* "$DIR/marjin_${TS}.sha256"
fi

# --- 4) Retención local y marca de éxito --------------------------------------
if [ "${#FALLOS[@]}" -eq 0 ]; then
    touch "$ESTADO/ultimo_respaldo_ok"
    RESUMEN+=("Copia local: OK (marjin_${TS}_*)")
    # Solo se limpia después de un respaldo NUEVO y correcto: si los respaldos
    # dejaran de funcionar, las copias viejas no se van borrando solas.
    find "$DIR" -maxdepth 1 -type f -name 'marjin_*' -mtime +"$RET_LOCAL" -delete
fi

# --- 5) Envío a las otras máquinas -------------------------------------------
if [ "${#FALLOS[@]}" -eq 0 ] && [ -n "$DESTINOS_TXT" ]; then
    OPT="$(opciones_ssh)"
    ENVIO_OK=1
    if [ "$RET_REMOTA" -gt 0 ] && [ "$RET_REMOTA" -lt "$RET_LOCAL" ]; then
        log "AVISO: BACKUP_REMOTE_RETENTION_DAYS ($RET_REMOTA) es menor que BACKUP_RETENTION_DAYS ($RET_LOCAL): las copias se reenviarían y borrarían todos los días."
    fi

    IFS=',' read -ra DESTINOS <<< "$DESTINOS_TXT"
    for d in "${DESTINOS[@]}"; do
        d="$(echo "$d" | xargs)"
        [ -z "$d" ] && continue
        log "Enviando las copias a $d ..."
        host="${d%%:*}"
        ruta="${d#*:}"
        # Crear la carpeta de destino si no existe (rsync solo crea el último nivel).
        # Si el usuario remoto no tiene consola, esto falla en silencio y la carpeta
        # debe existir de antemano.
        # shellcheck disable=SC2086
        ssh $OPT "$host" "mkdir -p '$ruta'" >/dev/null 2>&1 || true
        # Se envía la carpeta completa (solo archivos marjin_*) y no solo lo de hoy:
        # si una máquina estuvo apagada ayer, hoy recibe también lo que le faltó.
        # rsync no reenvía lo que la otra máquina ya tiene ni borra nada allá.
        # --chmod: allá los archivos quedan privados (solo el usuario de respaldo),
        # sin heredar los permisos de la carpeta de origen.
        if rsync -rt --partial --timeout=120 --chmod=Du=rwx,Dgo=,Fu=rw,Fgo= \
                --include='marjin_*' --exclude='*' \
                -e "ssh $OPT" "$DIR/" "${d%/}/" 2>"$ESTADO/salida_rsync.tmp"; then
            log "  Copias enviadas a $d."
            RESUMEN+=("Envío a $d: OK")
            # Limpieza de copias viejas en la otra máquina (si el usuario tiene consola).
            if [ "$RET_REMOTA" -gt 0 ] && [ -n "$ruta" ] && [ "$ruta" != "/" ] && [ "$ruta" != "$d" ]; then
                # shellcheck disable=SC2086
                ssh $OPT "$host" "find '$ruta' -maxdepth 1 -type f -name 'marjin_*' -mtime +$RET_REMOTA -delete" \
                    2>/dev/null || log "  (no se pudo limpiar lo viejo en $host; se deja como está)"
            fi
        else
            ENVIO_OK=0
            falla "No se pudieron enviar las copias a $d: $(tr '\n' ' ' < "$ESTADO/salida_rsync.tmp")"
            RESUMEN+=("Envío a $d: FALLÓ")
        fi
    done
    [ "$ENVIO_OK" -eq 1 ] && touch "$ESTADO/ultimo_envio_ok"
fi

# --- 6) Resultado ---------------------------------------------------------------
{
    echo "Respaldo: $TS"
    echo "Terminó:  $(date '+%Y-%m-%d %H:%M:%S')"
    if [ "${#FALLOS[@]}" -eq 0 ]; then
        echo "Resultado: CORRECTO"
    else
        echo "Resultado: CON ERRORES"
        for x in "${FALLOS[@]}"; do echo " - $x"; done
    fi
    for x in "${RESUMEN[@]}"; do echo " * $x"; done
    echo "Copias locales guardadas: $(find "$DIR" -maxdepth 1 -type f -name 'marjin_*.sha256' | wc -l) (se conservan $RET_LOCAL días)"
} > "$ESTADO/estado.txt"

if [ "${#FALLOS[@]}" -gt 0 ]; then
    log "=== Respaldo terminado CON ERRORES (${SECONDS}s) ==="
    exit 1
fi

log "=== Respaldo terminado correctamente (${SECONDS}s) ==="
