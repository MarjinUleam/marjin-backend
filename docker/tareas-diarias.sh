#!/bin/bash
# Tareas diarias de MARJIN: avisos de tareas por vencer y calendario SRI.
# Las lanza el servidor a las 07:00 (temporizador marjin-docker-tareas; ver instalar-tareas-servidor.sh).
# Manual:  bash tareas-diarias.sh
set -u
cd "$(dirname "$0")"
FALLO=0
echo "=== Tareas diarias $(date '+%F %T') ==="
# Si la primera falla, la segunda igual se ejecuta; ambas son idempotentes.
for tarea in vencimientos_job vencimientos_sri_job; do
    docker compose exec -T backend python -m "app.jobs.$tarea" || { echo "ERROR: $tarea falló"; FALLO=1; }
done
exit "$FALLO"
