import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.notificacion import Notificacion
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.schemas.avance import ColaboradoresActualizar, PasoActualizar
from app.services import avance_service as avances, calendario_service, tarea_service


def guardar(db, mundo, paso, mes=8, **datos):
    fila = avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, mes)
    return avances.actualizar(db, mundo.ana, mundo.cliente_ana.id, 2026, mes,
        PasoActualizar(paso=paso, version=fila.version, estado="completado", **datos))


def completar(db, mundo, mes=8):
    for paso in avances.PRINCIPALES:
        guardar(db, mundo, paso, mes)


def compartir(db, mundo, mes=8):
    fila = avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, mes)
    return avances.colaboradores(db, mundo.ana, mundo.cliente_ana.id, 2026, mes,
        ColaboradoresActualizar(usuario_ids=[mundo.beto.id], version=fila.version))


def test_responsable_organiza_equipo_pero_colaborador_no_delega(db, mundo):
    compartir(db, mundo)
    with pytest.raises(HTTPException) as error:
        avances.colaboradores(db, mundo.beto, mundo.cliente_ana.id, 2026, 8,
            ColaboradoresActualizar(usuario_ids=[], version=1))
    assert error.value.status_code == 403
    assert avances.obtener(db, mundo.beto, mundo.cliente_ana.id, 2026, 9).version == 0


def test_revision_vincula_calendario_y_tarea_sin_duplicados_ni_cobros(db, mundo):
    completar(db, mundo)
    for _ in range(2):
        fila = avances.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    assert len(fila.declaraciones) == 1
    tarea = db.query(Tarea).one()
    assert tarea.estado == "requisitos_listos" and not tarea.declarado
    assert tarea.usuario_asignado_id == mundo.ana.id
    assert tarea.fecha_vencimiento == tarea.calendario_vencimiento.fecha_vencimiento
    assert db.query(Pago).count() == 0
    assert db.query(Notificacion).filter_by(tipo="requisitos_listos").count() == 1
    assert tarea_service.crear_tarea_desde_vencimiento(db, tarea.calendario_vencimiento_id, mundo.gerente).id == tarea.id


def test_revision_incompleta_no_genera_calendario_ni_tarea(db, mundo):
    guardar(db, mundo, "facturas")
    with pytest.raises(HTTPException):
        avances.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    assert db.query(Tarea).count() == db.query(CalendarioVencimientoSRI).count() == 0


def test_revision_no_inventa_iva_para_cliente_sin_obligacion(db, mundo):
    mundo.cliente_ana.regimen_tributario = "rimpe_negocio_popular"
    db.commit()
    completar(db, mundo)
    with pytest.raises(HTTPException) as error:
        avances.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    assert "obligación" in error.value.detail
    assert db.query(Tarea).count() == 0


@pytest.mark.parametrize("semestral", [False, True])
def test_equipo_accede_tarea_documentos_comentarios_y_calendario_del_periodo(db, mundo, semestral):
    if semestral:
        mundo.cliente_ana.regimen_tributario = "rimpe_emprendedor"
        db.commit()
        for mes in range(7, 13):
            completar(db, mundo, mes)
    else:
        completar(db, mundo)
    avances.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    tarea = db.query(Tarea).one()
    assert tarea.id in [t.id for t in tarea_service.listar_tareas_visibles(db, mundo.beto)]
    assert tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.beto).id == tarea.id
    visibles = calendario_service.listar_vencimientos(db, mundo.beto, cliente_id=mundo.cliente_ana.id)
    assert len(visibles) == (2 if semestral else 12)
    assert all(v.cliente_id == mundo.cliente_ana.id for v in visibles)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: mundo.beto
    try:
        with TestClient(app) as client:
            ruta = f"/api/v1/tareas/{tarea.id}"
            assert client.get(ruta).status_code == 200
            assert client.get(ruta + "/documentos").status_code == 200
            assert client.post(ruta + "/comentarios", json={"comentario": "Continué con los documentos pendientes"}).status_code == 201
            assert client.get(ruta + "/historial").status_code == 200
            assert client.patch(ruta + "/declarar", json={}).status_code == 403
    finally:
        app.dependency_overrides.clear()
    with pytest.raises(HTTPException) as error:
        tarea_service.reasignar_tarea(db, tarea.id, mundo.beto.id, "Apoyo", mundo.beto)
    assert error.value.status_code == 403
    fila = avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    avances.colaboradores(db, mundo.ana, mundo.cliente_ana.id, 2026, 8,
        ColaboradoresActualizar(usuario_ids=[], version=fila.version))
    assert tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.beto).id == tarea.id
    assert tarea.id in [t.id for t in tarea_service.listar_tareas_visibles(db, mundo.beto)]


def test_cambios_en_pasos_diferentes_se_combinan_y_mismo_paso_se_protege(db, mundo):
    inicial = avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    guardar(db, mundo, "facturas")
    datos = PasoActualizar(paso="compras", estado="en_proceso", observacion="Mi borrador", version=0,
        anterior=inicial.pasos["compras"])
    combinado = avances.actualizar(db, mundo.ana, mundo.cliente_ana.id, 2026, 8, datos)
    assert combinado.pasos["facturas"].estado == "completado"
    assert combinado.pasos["compras"].observacion == "Mi borrador"
    # Incluso con la versión global actualizada por la sincronización,
    # un borrador viejo no puede sobrescribir el mismo paso.
    viejo = PasoActualizar(paso="compras", estado="completado", version=combinado.version,
        anterior=inicial.pasos["compras"])
    with pytest.raises(HTTPException) as error:
        avances.actualizar(db, mundo.ana, mundo.cliente_ana.id, 2026, 8, viejo)
    assert error.value.status_code == 409
    assert avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 8).pasos["compras"].observacion == "Mi borrador"
