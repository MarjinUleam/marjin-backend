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
# Antes de esto solo puede ser un año mal escrito (0026 en vez de 2026).
FECHA_MINIMA = date(2000, 1, 1)
ANIOS_MAXIMOS_TAREA = 5


def hoy_ecuador() -> date:
    return datetime.now(ZONA_ECUADOR).date()


def validar_fecha_tarea(fecha: date | None) -> None:
    if fecha is not None and fecha < hoy_ecuador():
        raise HTTPException(400, "La fecha de vencimiento no puede ser anterior a hoy")
    if fecha is not None and fecha > _sumar_anios(hoy_ecuador(), ANIOS_MAXIMOS_TAREA):
        raise HTTPException(400, f"Revisa el año: la fecha de vencimiento supera los {ANIOS_MAXIMOS_TAREA} años")


def _sumar_anios(fecha: date, anios: int) -> date:
    # Un 29 de febrero pasa al 28 si el año de destino no es bisiesto.
    return fecha.replace(year=fecha.year + anios, day=28 if (fecha.month, fecha.day) == (2, 29) else fecha.day)


def validar_fecha_dinero(fecha: date | None) -> None:
    """El dinero se anota cuando ya se movió: nunca con fecha futura."""
    if fecha is None:
        return
    if fecha > hoy_ecuador():
        raise HTTPException(400, "La fecha del dinero no puede estar en el futuro")
    if fecha < FECHA_MINIMA:
        raise HTTPException(400, "Revisa el año de la fecha")


def validar_inicio_servicio(fecha: date | None) -> None:
    # Se puede acordar un servicio que empieza dentro de unos meses.
    if fecha is not None and not FECHA_MINIMA <= fecha <= _sumar_anios(hoy_ecuador(), 1):
        raise HTTPException(400, "Revisa el inicio del servicio: debe estar entre el año 2000 y un año después de hoy")


def validar_rango(desde: date | None, hasta: date | None) -> None:
    if desde is not None and hasta is not None and desde > hasta:
        raise HTTPException(400, "La fecha inicial no puede ser posterior a la final")


def validar_fecha_nacimiento(fecha: date | None) -> None:
    if fecha is None:
        return
    hoy = hoy_ecuador()
    edad = hoy.year - fecha.year - ((hoy.month, hoy.day) < (fecha.month, fecha.day))
    if not EDAD_MINIMA <= edad <= EDAD_MAXIMA:
        raise HTTPException(
            400, f"Revisa la fecha de nacimiento: la edad debe estar entre {EDAD_MINIMA} y {EDAD_MAXIMA} años"
        )
