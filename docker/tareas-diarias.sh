#!/bin/sh
# Ejecuta las tareas diarias de MARJIN todos los días a las 07:00 (hora de TZ).
HORA="${HORA_TAREAS:-07:00}"
cd /app || exit 1
while true; do
    ahora=$(date +%s)
    proxima=$(date -d "today $HORA" +%s)
    [ "$proxima" -le "$ahora" ] && proxima=$(date -d "tomorrow $HORA" +%s)
    echo "Próxima ejecución: $(date -d "@$proxima" '+%F %T')"
    sleep $((proxima - ahora))
    echo "=== Tareas diarias $(date '+%F %T') ==="
    # Si la primera falla, la segunda igual se ejecuta; ambas son idempotentes.
    python -m app.jobs.vencimientos_job || echo "AVISO: vencimientos_job falló"
    python -m app.jobs.vencimientos_sri_job || echo "AVISO: vencimientos_sri_job falló"
    sleep 60
done
