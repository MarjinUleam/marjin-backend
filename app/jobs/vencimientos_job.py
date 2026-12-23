"""
Job programado: revisa las tareas cuya fecha de vencimiento está próxima
y genera una notificación tipo "tarea_por_vencer" para el trabajador asignado.

Diseñado para ejecutarse UNA VEZ AL DÍA (no en cada arranque del servidor).

Cómo programarlo en Railway:
  Railway → tu servicio → Settings → "Cron Schedule"
  Comando:  python -m app.jobs.vencimientos_job
  Horario sugerido: "0 7 * * *"  (todos los días a las 7:00 AM)

También se puede correr manualmente para pruebas:
  python -m app.jobs.vencimientos_job
"""
from datetime import date, timedelta

from app.core.database import SessionLocal
from app.models.notificacion import Notificacion
from app.models.tarea import Tarea
from app.services.notificacion_service import crear_notificacion

DIAS_DE_ANTICIPACION = 3  # avisa cuando falten 3 días o menos para vencer


def ya_se_notifico_hoy(db, tarea_id: int) -> bool:
    """Evita mandar la misma alerta de vencimiento varias veces el mismo día."""
    hoy = date.today()
    existe = (
        db.query(Notificacion)
        .filter(
            Notificacion.referencia_id == tarea_id,
            Notificacion.referencia_tipo == "tarea",
            Notificacion.tipo == "tarea_por_vencer",
            Notificacion.fecha_creacion >= hoy,
        )
        .first()
    )
    return existe is not None


def ejecutar():
    db = SessionLocal()
    try:
        limite = date.today() + timedelta(days=DIAS_DE_ANTICIPACION)

        tareas_por_vencer = (
            db.query(Tarea)
            .filter(
                Tarea.fecha_vencimiento.isnot(None),
                Tarea.fecha_vencimiento <= limite,
                Tarea.estado.notin_(["completada", "cancelada"]),
            )
            .all()
        )

        generadas = 0
        for tarea in tareas_por_vencer:
            if ya_se_notifico_hoy(db, tarea.id):
                continue

            dias_restantes = (tarea.fecha_vencimiento - date.today()).days
            texto_dias = "hoy" if dias_restantes <= 0 else f"en {dias_restantes} día(s)"

            crear_notificacion(
                db,
                usuario_destino_id=tarea.usuario_asignado_id,
                tipo="tarea_por_vencer",
                referencia_id=tarea.id,
                referencia_tipo="tarea",
                mensaje=f'La tarea "{tarea.titulo}" vence {texto_dias}',
            )
            generadas += 1

        print(f"Job de vencimientos: {generadas} notificación(es) generada(s).")
    finally:
        db.close()


if __name__ == "__main__":
    ejecutar()
