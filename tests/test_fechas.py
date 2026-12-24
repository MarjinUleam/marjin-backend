from datetime import timedelta

import pytest
from fastapi import HTTPException

from app.core.fechas import hoy_ecuador, validar_fecha_nacimiento, validar_fecha_tarea
from app.schemas.tarea import TareaCrear, TareaEditar
from app.services import tarea_service


def test_fecha_de_nacimiento():
    hoy = hoy_ecuador()
    validar_fecha_nacimiento(None)
    validar_fecha_nacimiento(hoy.replace(year=hoy.year - 30, day=1))
    for mala in (hoy, hoy + timedelta(days=1), hoy - timedelta(days=365), hoy.replace(year=1900, day=1)):
        with pytest.raises(HTTPException):
            validar_fecha_nacimiento(mala)


def test_fecha_de_tarea():
    validar_fecha_tarea(None)
    validar_fecha_tarea(hoy_ecuador())
    with pytest.raises(HTTPException):
        validar_fecha_tarea(hoy_ecuador() - timedelta(days=1))


def test_crear_y_editar_tarea_rechazan_fechas_pasadas(db, mundo):
    ayer = hoy_ecuador() - timedelta(days=1)
    datos = dict(titulo="Revisar", usuario_asignado_id=mundo.ana.id)
    with pytest.raises(HTTPException):
        tarea_service.crear_tarea(db, TareaCrear(**datos, fecha_vencimiento=ayer), mundo.gerente)
    tarea = tarea_service.crear_tarea(db, TareaCrear(**datos, fecha_vencimiento=hoy_ecuador()), mundo.gerente)
    with pytest.raises(HTTPException):
        tarea_service.editar_tarea(db, tarea.id, TareaEditar(fecha_vencimiento=ayer), mundo.gerente)

    # Una tarea que ya venció se puede seguir editando sin tocar su fecha.
    tarea.fecha_vencimiento = ayer
    db.commit()
    editada = tarea_service.editar_tarea(
        db, tarea.id, TareaEditar(titulo="Otro título", fecha_vencimiento=ayer), mundo.gerente)
    assert editada.titulo == "Otro título"
