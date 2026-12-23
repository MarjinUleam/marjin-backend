import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.avance import AvanceMensual, HistorialAvance
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.notificacion import Notificacion
from app.models.tarea import Tarea
from app.schemas.avance import ColaboradoresActualizar, PasoActualizar
from app.services import avance_service as servicio


def completar_octubre(db, mundo):
    mundo.cliente_ana.regimen_tributario = 'rimpe_emprendedor'
    db.commit()
    f = servicio.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 10)
    for paso in servicio.PRINCIPALES:
        f = servicio.actualizar(db, mundo.ana, mundo.cliente_ana.id, 2026, 10,
            PasoActualizar(paso=paso, estado='completado', version=f.version))
    return f


def test_semestre_permite_enviar_y_revisar_solo_octubre(db, mundo):
    f = completar_octubre(db, mundo)
    enviado = servicio.revisar_mes(db, mundo.ana, f.cliente_id, 2026, 10, f.version)
    assert enviado.revision_estado == 'en_revision'
    assert enviado.revision_enviada_por.id == mundo.ana.id
    for mes in (7, 8, 9, 11, 12):
        assert servicio.obtener(db, mundo.ana, f.cliente_id, 2026, mes).revision_estado == 'sin_enviar'
    assert db.query(Tarea).count() == db.query(CalendarioVencimientoSRI).count() == 0
    revisado = servicio.revisar_mes(db, mundo.gerente, f.cliente_id, 2026, 10, enviado.version, aprobar=True)
    assert revisado.revision_estado == 'revisado'
    assert revisado.revision_revisada_por.id == mundo.gerente.id
    assert revisado.revision_revisada_en is not None
    assert db.query(Tarea).count() == 0
    assert servicio.obtener(db, mundo.ana, f.cliente_id, 2026, 10).revision_estado == 'revisado'


def test_revision_mensual_no_omite_validacion_de_declaracion_semestral(db, mundo):
    f = completar_octubre(db, mundo)
    servicio.revisar_mes(db, mundo.ana, f.cliente_id, 2026, 10, f.version)
    with pytest.raises(HTTPException) as error:
        servicio.enviar_revision(db, mundo.ana, f.cliente_id, 2026, 10)
    assert error.value.status_code == 400 and '07/2026' in error.value.detail
    assert db.query(Tarea).count() == 0


def test_envio_y_aprobacion_son_idempotentes_y_notifican_el_mes_correcto(db, mundo):
    f = completar_octubre(db, mundo)
    for _ in range(2):
        enviado = servicio.revisar_mes(db, mundo.ana, f.cliente_id, 2026, 10, f.version)
    assert enviado.version == f.version + 1
    notif = db.query(Notificacion).filter_by(tipo='revision_mes').one()
    assert notif.usuario_destino_id == mundo.gerente.id and notif.referencia_tipo == 'avance'
    ref = servicio.obtener_referencia(db, mundo.gerente, notif.referencia_id)
    assert (ref.cliente_id, ref.anio, ref.mes) == (f.cliente_id, 2026, 10)
    for _ in range(2):
        aprobado = servicio.revisar_mes(db, mundo.gerente, f.cliente_id, 2026, 10, enviado.version, aprobar=True)
    assert aprobado.version == enviado.version + 1
    assert db.query(Notificacion).filter_by(tipo='mes_revisado').count() == 1
    assert db.query(HistorialAvance).filter_by(accion='revision_mes').count() == 1
    assert db.query(HistorialAvance).filter_by(accion='mes_revisado').count() == 1


@pytest.mark.parametrize('aprobar_primero', [False, True])
def test_cambiar_observacion_reabre_revision_aunque_los_pasos_sigan_completos(db, mundo, aprobar_primero):
    f = completar_octubre(db, mundo)
    f = servicio.revisar_mes(db, mundo.ana, f.cliente_id, 2026, 10, f.version)
    if aprobar_primero:
        f = servicio.revisar_mes(db, mundo.gerente, f.cliente_id, 2026, 10, f.version, aprobar=True)
    cambiado = servicio.actualizar(db, mundo.ana, f.cliente_id, 2026, 10,
        PasoActualizar(paso='compras', estado='completado', observacion='Se corrigió una factura', version=f.version))
    assert cambiado.estado == 'listo' and cambiado.revision_estado == 'sin_enviar'
    assert cambiado.revision_enviada_en is cambiado.revision_revisada_en is None
    assert cambiado.revision_enviada_por is cambiado.revision_revisada_por is None
    assert db.query(HistorialAvance).filter_by(accion='revision_reabierta').count() == 1
    with pytest.raises(HTTPException):
        servicio.revisar_mes(db, mundo.gerente, f.cliente_id, 2026, 10, f.version, aprobar=True)


def test_no_envia_mes_incompleto_ni_aprueba_version_no_vista(db, mundo):
    with pytest.raises(HTTPException) as error:
        servicio.revisar_mes(db, mundo.ana, mundo.cliente_ana.id, 2026, 10, 0)
    assert error.value.status_code == 400
    assert db.query(AvanceMensual).count() == 0
    f = completar_octubre(db, mundo)
    with pytest.raises(HTTPException) as error:
        servicio.revisar_mes(db, mundo.ana, f.cliente_id, 2026, 10, 0)
    assert error.value.status_code == 409
    f = servicio.revisar_mes(db, mundo.ana, f.cliente_id, 2026, 10, f.version)
    with pytest.raises(HTTPException) as error:
        servicio.revisar_mes(db, mundo.gerente, f.cliente_id, 2026, 10, f.version-1, aprobar=True)
    assert error.value.status_code == 409


def test_api_equipo_envia_gerente_revisa_y_otro_mes_permanece_independiente(db, mundo):
    f = completar_octubre(db, mundo)
    f = servicio.colaboradores(db, mundo.ana, f.cliente_id, 2026, 10,
        ColaboradoresActualizar(usuario_ids=[mundo.beto.id], version=f.version))
    actor = [mundo.beto]
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: actor[0]
    try:
        with TestClient(app) as cliente:
            ruta = f'/api/v1/avances/{f.cliente_id}/2026/10'
            enviado = cliente.post(ruta+'/revision-mensual', json={'version': f.version})
            assert enviado.status_code == 200 and enviado.json()['revision_estado'] == 'en_revision'
            version = enviado.json()['version']
            assert cliente.post(ruta+'/revisar-mes', json={'version': version}).status_code == 403
            septiembre = ruta.replace('/10', '/9')
            incompleto = cliente.post(septiembre+'/revision-mensual', json={'version': 0})
            assert incompleto.status_code == 400
            assert '09/2026' in incompleto.json()['detail']
            assert cliente.get(septiembre).json()['version'] == 0
            actor[0] = mundo.admin
            assert cliente.post(ruta+'/revisar-mes', json={'version': version}).status_code == 403
            actor[0] = mundo.gerente
            revisado = cliente.post(ruta+'/revisar-mes', json={'version': version})
            assert revisado.status_code == 200 and revisado.json()['revision_estado'] == 'revisado'
            actor[0] = mundo.beto
            referencia = db.query(AvanceMensual).filter_by(cliente_id=f.cliente_id, anio=2026, mes=10).one().id
            assert cliente.get(f'/api/v1/avances/referencia/{referencia}').status_code == 200
    finally:
        app.dependency_overrides.clear()
