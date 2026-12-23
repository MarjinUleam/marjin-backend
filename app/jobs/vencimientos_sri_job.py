"""
Job programado: tres cosas, una vez al día.

1. Se asegura de que el calendario SRI (IVA/Retenciones mensual e Impuesto a
   la Renta anual, calculados por noveno dígito de RUC) exista para el año
   actual y el siguiente, para todo cliente activo con RUC. Es un "self
   healing" barato (la generación es idempotente) para no depender de que
   alguien recuerde generar el año nuevo en diciembre.
2. Convierte en tareas reales los vencimientos que ya entraron en el colchón
   de días configurado, asignadas solas (responsable fijo del cliente si
   sigue activo, si no a quien menos carga tenga) — el Gerente ya no tiene
   que entrar al Calendario a crearlas una por una.
3. Para los vencimientos que TODAVÍA no tienen tarea (fuera del colchón, o
   el cliente no tiene responsable utilizable), genera una notificación de
   aviso para el responsable — igual que app/jobs/vencimientos_job.py hace
   con las tareas ya creadas.

Diseñado para ejecutarse UNA VEZ AL DÍA (no en cada arranque del servidor).

Cómo programarlo en Railway:
  Railway → tu servicio → Settings → "Cron Schedule"
  Comando:  python -m app.jobs.vencimientos_sri_job
  Horario sugerido: "0 7 * * *"  (todos los días a las 7:00 AM)

También se puede correr manualmente para pruebas:
  python -m app.jobs.vencimientos_sri_job
"""
from datetime import date, timedelta

from app.core.database import SessionLocal
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.notificacion import Notificacion
from app.services import calendario_service, configuracion_service, tarea_service
from app.services.notificacion_service import crear_notificacion

ETIQUETAS_TIPO = {
    "iva_mensual": "IVA/Retenciones",
    "renta_anual": "Impuesto a la Renta",
}


def ya_se_notifico_hoy(db, vencimiento_id: int) -> bool:
    """Evita mandar la misma alerta de vencimiento SRI varias veces el mismo día."""
    hoy = date.today()
    existe = (
        db.query(Notificacion)
        .filter(
            Notificacion.referencia_id == vencimiento_id,
            Notificacion.referencia_tipo == "vencimiento_sri",
            Notificacion.tipo == "vencimiento_sri_proximo",
            Notificacion.fecha_creacion >= hoy,
        )
        .first()
    )
    return existe is not None


def ejecutar():
    db = SessionLocal()
    try:
        anio_actual = date.today().year
        generados = calendario_service.generar_vencimientos(db, anio_actual)
        generados += calendario_service.generar_vencimientos(db, anio_actual + 1)
        print(f"Job de vencimientos SRI: {generados} fecha(s) de calendario generada(s).")

        dias_anticipacion = configuracion_service.obtener(db).dias_aviso_vencimiento

        creadas = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion)
        print(f"Job de vencimientos SRI: {len(creadas)} tarea(s) creada(s) automáticamente.")

        limite = date.today() + timedelta(days=dias_anticipacion)
        proximos = (
            db.query(CalendarioVencimientoSRI)
            .filter(
                CalendarioVencimientoSRI.fecha_vencimiento >= date.today(),
            )
            .all()
        )

        notificadas = 0
        for vencimiento in proximos:
            if not date.today() <= vencimiento.fecha_atencion <= limite:
                continue
            # Ya tiene tarea (recién creada arriba, o de antes): la notificación de
            # "se te asignó" al crearla y el aviso de "tarea por vencer" más adelante
            # (app/jobs/vencimientos_job.py) ya cubren avisar — repetirlo aquí sería
            # la misma alerta dos veces con otro nombre.
            if vencimiento.tarea is not None:
                continue

            if ya_se_notifico_hoy(db, vencimiento.id):
                continue

            cliente = vencimiento.cliente
            if cliente is None or not cliente.activo:
                continue

            dias_restantes = (vencimiento.fecha_atencion - date.today()).days
            texto_dias = "hoy" if dias_restantes <= 0 else f"en {dias_restantes} día(s)"
            etiqueta = ETIQUETAS_TIPO.get(vencimiento.tipo_declaracion, vencimiento.tipo_declaracion)
            fecha_legible = vencimiento.fecha_vencimiento.strftime("%d/%m/%Y")

            crear_notificacion(
                db,
                usuario_destino_id=cliente.usuario_responsable_id,
                tipo="vencimiento_sri_proximo",
                referencia_id=vencimiento.id,
                referencia_tipo="vencimiento_sri",
                mensaje=f'Atención de {cliente.nombre_cliente}: {etiqueta} {texto_dias}. Vencimiento tributario {fecha_legible}',
            )
            notificadas += 1

        print(f"Job de vencimientos SRI: {notificadas} notificación(es) generada(s).")
    finally:
        db.close()


if __name__ == "__main__":
    ejecutar()
