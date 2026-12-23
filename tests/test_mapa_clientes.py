from datetime import date, datetime, timedelta
from itertools import count

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.configuracion_sistema import ConfiguracionSistema
from app.models.notificacion import Notificacion
from app.models.tarea import Tarea
from app.schemas.calendario import MapaClientesRespuesta
from app.services.mapa_clientes_service import mapa_clientes

HOY = date(2026, 11, 25)


@pytest.fixture
def vencimiento(db, mundo):
    meses = count(1)
    def crear(cliente=None, fecha=None, estado=None, declarado=False):
        cliente = cliente or mundo.cliente_ana
        v = CalendarioVencimientoSRI(cliente_id=cliente.id, tipo_declaracion='iva_mensual',
            periodo_anio=2026, periodo_mes=next(meses), noveno_digito=7,
            fecha_vencimiento=fecha or HOY)
        db.add(v); db.flush()
        if estado:
            db.add(Tarea(titulo='IVA de prueba', tipo='declaracion', cliente_id=cliente.id,
                usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id,
                calendario_vencimiento_id=v.id, estado=estado,
                declarado_en=datetime(2026, 11, 24) if declarado else None))
        db.commit()
        return v
    return crear


def test_colores_por_proximidad_y_prioridad(db, mundo, vencimiento):
    clientes = [mundo.cliente(f'Cliente {i}', f'{i:010}', mundo.ana) for i in range(100, 104)]
    for c, dias, estado in zip(clientes, [-1, 0, 5, 6], ['en_proceso', None, None, None]):
        vencimiento(c, HOY + timedelta(days=dias), estado)
    mapa = mapa_clientes(db, mundo.gerente, hoy=HOY)
    assert [c['nivel'] for c in mapa['clientes']] == ['vencido', 'urgente', 'proximo', 'programado']
    assert mapa['resumen'] == dict(vencido=1, urgente=1, proximo=1, programado=1)
    assert [c['dias_restantes'] for c in mapa['clientes']] == [-1, 0, 5, 6]
    assert MapaClientesRespuesta.model_validate(mapa).hoy == HOY


def test_agrupa_cliente_una_vez_y_conserva_la_declaracion_mas_cercana(db, mundo, vencimiento):
    tarde = vencimiento(fecha=HOY + timedelta(days=8))
    pronto = vencimiento(fecha=HOY + timedelta(days=2))
    mapa = mapa_clientes(db, mundo.ana, hoy=HOY)
    assert len(mapa['clientes']) == 1
    c = mapa['clientes'][0]
    assert c['vencimiento_id'] == pronto.id and c['vencimiento_id'] != tarde.id
    assert c['declaraciones_pendientes'] == 2
    assert sum(mapa['resumen'].values()) == 1


def test_fecha_acordada_se_usa_antes_del_vencimiento_incluso_fuera_de_la_ventana_legal(db, mundo, vencimiento):
    mundo.cliente_ana.dia_atencion = 1; db.commit()
    v = vencimiento(fecha=date(2026, 12, 28))
    mapa = mapa_clientes(db, mundo.gerente, hoy=HOY)
    assert mapa['hasta'] == date(2026, 12, 25)
    c = mapa['clientes'][0]
    assert c['fecha_atencion'] == date(2026, 12, 1)
    assert c['fecha_vencimiento'] == v.fecha_vencimiento
    assert c['dias_restantes'] == 6


def test_atencion_atrasada_se_alerta_sin_decir_que_el_vencimiento_legal_ya_paso(db, mundo, vencimiento):
    mundo.cliente_ana.dia_atencion = 20; db.commit()
    vencimiento(fecha=date(2026, 11, 28))
    c = mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes'][0]
    assert c['nivel'] == 'urgente' and c['dias_restantes'] == -5
    assert c['fecha_vencimiento'] > HOY


@pytest.mark.parametrize('estado,declarado', [('completada', False), ('pendiente', True), ('cancelada', False)])
def test_declaraciones_terminadas_o_canceladas_no_disparan_alerta(db, mundo, vencimiento, estado, declarado):
    vencimiento(estado=estado, declarado=declarado)
    assert mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes'] == []


def test_completada_no_se_muestra_aunque_exista_una_tarea_duplicada_abierta(db, mundo, vencimiento):
    v = vencimiento(estado='completada')
    db.add(Tarea(titulo='Duplicada antigua', tipo='declaracion', cliente_id=v.cliente_id,
        usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id,
        calendario_vencimiento_id=v.id, estado='pendiente'))
    db.commit()
    assert mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes'] == []


def test_fechas_historicas_sin_trabajo_no_se_suponen_pendientes(db, mundo, vencimiento):
    vencimiento(fecha=HOY - timedelta(days=100))
    registrado = vencimiento(fecha=HOY - timedelta(days=60), estado='en_proceso')
    c = mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes'][0]
    assert c['vencimiento_id'] == registrado.id and c['declaraciones_pendientes'] == 1
    assert c['nivel'] == 'vencido'


def test_inactivos_y_regimen_sin_confirmar_no_crean_alertas_supuestas(db, mundo, vencimiento):
    mundo.cliente_ana.activo = False
    mundo.cliente_beto.regimen_tributario = 'por_confirmar'; db.commit()
    vencimiento(mundo.cliente_ana)
    vencimiento(mundo.cliente_beto)
    assert mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes'] == []
    vencimiento(mundo.cliente_beto, estado='en_proceso')
    assert len(mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes']) == 1


def test_cambio_de_anio_y_horizonte_configurable(db, mundo, vencimiento):
    db.add(ConfiguracionSistema(id=1, dias_aviso_vencimiento=60)); db.commit()
    vencimiento(fecha=date(2027, 1, 28))
    mapa = mapa_clientes(db, mundo.gerente, hoy=date(2026, 12, 30))
    assert mapa['ventana_dias'] == 60 and mapa['dias_aviso'] == 60
    assert mapa['clientes'][0]['nivel'] == 'proximo'


def test_aplicar_limite_por_dia_de_atencion(db, mundo, vencimiento):
    vencimiento(fecha=HOY + timedelta(days=30))
    vencimiento(mundo.cliente_beto, HOY + timedelta(days=31))
    assert len(mapa_clientes(db, mundo.gerente, hoy=HOY)['clientes']) == 1


def test_consulta_de_equipo_filtrada_por_cliente_y_admin_sin_acceso(db, mundo, vencimiento):
    vencimiento(); vencimiento(mundo.cliente_beto)
    assert len(mapa_clientes(db, mundo.beto, hoy=HOY)['clientes']) == 2
    assert mapa_clientes(db, mundo.beto, cliente_id=mundo.cliente_ana.id, hoy=HOY)['clientes'][0]['cliente_id'] == mundo.cliente_ana.id
    with pytest.raises(HTTPException) as error: mapa_clientes(db, mundo.admin, hoy=HOY)
    assert error.value.status_code == 403


def test_mapa_es_solo_lectura_y_no_tiene_consultas_por_cliente(db, mundo, vencimiento):
    vencimiento(); vencimiento(mundo.cliente_beto)
    assert mundo.gerente.rol.codigo == 'gerente'
    sentencias = []
    def contar(*args): sentencias.append(args[2])
    event.listen(db.bind, 'before_cursor_execute', contar)
    try:
        mapa_clientes(db, mundo.gerente, hoy=HOY)
        assert len(sentencias) == 2
        assert all(s.lstrip().upper().startswith('SELECT') for s in sentencias)
    finally: event.remove(db.bind, 'before_cursor_execute', contar)
    assert db.query(ConfiguracionSistema).count() == 0
    assert db.query(Notificacion).count() == db.query(Tarea).count() == 0


def test_endpoint_valida_filtros_y_roles(db, mundo):
    actor = [mundo.gerente]
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: actor[0]
    try:
        http = TestClient(app)
        r = http.get('/api/v1/vencimientos/mapa-clientes')
        assert r.status_code == 200 and r.json()['clientes'] == []
        for query in ['dias=-1', 'dias=91', 'cliente_id=0']:
            assert http.get('/api/v1/vencimientos/mapa-clientes?' + query).status_code == 422
        actor[0] = mundo.admin
        assert http.get('/api/v1/vencimientos/mapa-clientes').status_code == 403
    finally: app.dependency_overrides.clear()
