# Funciones compartidas por los scripts de docker/. No se ejecuta solo: se carga con ". ./comun.sh".

leer_env() {  # leer_env VARIABLE [valor por defecto]
    local v
    v="$(grep -E "^$1=" .env 2>/dev/null | head -n 1 | cut -d= -f2- | tr -d '\r')"
    echo "${v:-${2:-}}"
}

# Prepara las variables que leen psql, pg_dump y pg_restore.
cargar_bd() {
    PGHOST="$(leer_env DB_HOST host.docker.internal)"
    # Desde el servidor, "host.docker.internal" es él mismo.
    [ "$PGHOST" = "host.docker.internal" ] && PGHOST=127.0.0.1
    PGPORT="$(leer_env DB_PORT 5432)"
    PGDATABASE="$(leer_env DB_NAME marjin)"
    PGUSER="$(leer_env DB_USER marjin)"
    PGPASSWORD="$(leer_env DB_PASSWORD)"
    export PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD
    export PGCONNECT_TIMEOUT=10
}
