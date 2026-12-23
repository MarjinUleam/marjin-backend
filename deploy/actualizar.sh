#!/bin/bash
# Actualiza el servidor desde el checkout Git; nunca publica Releases.
# Manual: sudo bash deploy/actualizar.sh --git
set -euo pipefail

falla() { echo "ERROR: $*" >&2; exit 1; }
git_repo() {
    sudo -H -u "$GIT_USER" env GIT_TERMINAL_PROMPT=0 \
        GIT_SSH_COMMAND="ssh -o BatchMode=yes -o ConnectTimeout=15" git -C "$REPO" "$@"
}

main() {
    REPO="$(cd "$(dirname "$0")/.." && pwd)"
    local pull=0 respaldo=1 automatico=0 rama objetivo aplicado marca resultado
    for arg in "$@"; do
        case "$arg" in
            --git) pull=1 ;;
            --sin-respaldo) respaldo=0 ;;
            --automatico) automatico=1 ;;
            -h|--help) echo "sudo bash deploy/actualizar.sh [--git] [--sin-respaldo]"; return ;;
            *) falla "Opción desconocida: $arg" ;;
        esac
    done
    [ "$(id -u)" -eq 0 ] || falla "ejecútalo con sudo"
    [ "$automatico" -eq 0 ] || { [ "$pull" -eq 1 ] && [ "$respaldo" -eq 1 ]; } \
        || falla "La actualización automática exige Git y respaldo previo"
    local estado="${MARJIN_UPDATE_STATE_DIR:-/var/lib/marjin/estado}"
    mkdir -p "$estado"
    exec 9>"$estado/actualizacion.lock"
    if ! flock -n 9; then
        echo "Ya hay una actualización en curso; se omite esta ejecución."
        return
    fi
    GIT_USER="${UPDATE_USER:-${SUDO_USER:-$(stat -c '%U' "$REPO")}}"
    objetivo=""
    if [ "$pull" -eq 1 ]; then
        rama="${UPDATE_BRANCH:-main}"
        [ "$(git_repo branch --show-current)" = "$rama" ] || falla "El checkout debe estar en la rama $rama"
        [ -z "$(git_repo status --porcelain)" ] || falla "El checkout tiene cambios locales; no se sobrescriben"
        if [ "$automatico" -eq 1 ]; then
            case "$(git_repo remote get-url origin)" in
                https://github.com/NAVAS2002/MARJIN-SISTEMA.git|https://github.com/NAVAS2002/MARJIN-SISTEMA|git@github.com:NAVAS2002/MARJIN-SISTEMA.git) ;;
                *) falla "origin no corresponde a NAVAS2002/MARJIN-SISTEMA" ;;
            esac
        fi
        echo "==> Consultando origin/$rama"
        git_repo fetch origin "$rama:refs/remotes/origin/$rama"
        objetivo="$(git_repo rev-parse "refs/remotes/origin/$rama^{commit}")"
        git_repo merge-base --is-ancestor HEAD "$objetivo" || falla "La rama local diverge del remoto; requiere revisión manual"
        aplicado="$(cat "$estado/commit_backend" 2>/dev/null || true)"
        if [ "$automatico" -eq 1 ] && [ "$aplicado" = "$objetivo" ]; then
            echo "El servidor ya está al día ($objetivo)."
            return
        fi
        if [ "$automatico" -eq 1 ] && [[ "$aplicado" =~ ^[0-9a-f]{40}$ ]] && git_repo cat-file -e "$aplicado^{commit}" 2>/dev/null \
            && git_repo merge-base --is-ancestor "$aplicado" "$objetivo" \
            && git_repo diff --quiet "$aplicado" "$objetivo" -- . ':(exclude)docs' ':(exclude)docker' ':(exclude)LICENSE'; then
            git_repo merge --ff-only "$objetivo"
            printf '%s\n' "$objetivo" > "$estado/commit_backend"
            echo "Solo hay cambios fuera del servidor; no se reinicia Marjin."
            return
        fi
    fi
    if [ "$respaldo" -eq 1 ]; then
        echo "==> Respaldo previo de base de datos y archivos"
        marca="$(mktemp "$estado/.pre-respaldo.XXXXXX")"
        trap 'rm -f "$marca"' EXIT
        resultado=0
        systemctl start marjin-respaldo.service || resultado=$?
        # Un servicio que omitió la copia por un bloqueo no basta: exigir
        # el marcador de un respaldo local nuevo, incluso si systemctl dio 0.
        [ -n "$(find "$estado/ultimo_respaldo_ok" -newer "$marca" -print 2>/dev/null)" ] \
            || falla "No se verificó un respaldo local nuevo; no se actualiza nada"
        if [ "$resultado" -ne 0 ]; then
            echo "AVISO: el respaldo local quedó verificado, pero falló el envío remoto."
        fi
        rm -f "$marca"
        trap - EXIT
    fi
    if [ -n "$objetivo" ]; then
        git_repo merge --ff-only "$objetivo"
    fi
    # main se analiza antes del merge: cambiar este archivo en Git no altera
    # las instrucciones que ya se están ejecutando.
    bash "$REPO/deploy/instalar.sh" --sin-seed
    if [ -n "$objetivo" ]; then
        printf '%s\n' "$objetivo" > "$estado/commit_backend"
    fi
}

main "$@"
