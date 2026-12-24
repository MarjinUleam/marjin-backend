"""
Reglas para las fechas que escribe una persona.

El escritorio aplica las mismas (src/js/tareas.js y usuarios.js).
"""
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException

# Ecuador continental no cambia de horario. No se usa date.today() porque en un
# servidor en UTC ya es "mañana" desde las 19:00.
ZONA_ECUADOR = timezone(timedelta(hours=-5))
EDAD_MINIMA = 18
EDAD_MAXIMA = 100


def hoy_ecuador() -> date:
    return datetime.now(ZONA_ECUADOR).date()


def validar_fecha_tarea(fecha: date | None) -> None:
    if fecha is not None and fecha < hoy_ecuador():
        raise HTTPException(400, "La fecha de vencimiento no puede ser anterior a hoy")


def validar_fecha_nacimiento(fecha: date | None) -> None:
    if fecha is None:
        return
    hoy = hoy_ecuador()
    edad = hoy.year - fecha.year - ((hoy.month, hoy.day) < (fecha.month, fecha.day))
    if not EDAD_MINIMA <= edad <= EDAD_MAXIMA:
        raise HTTPException(
            400, f"Revisa la fecha de nacimiento: la edad debe estar entre {EDAD_MINIMA} y {EDAD_MAXIMA} años"
        )
