from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.gestion_cliente import CargoMensual, ReciboMensual
from app.models.movimiento_dinero import MovimientoDinero
from app.schemas.cliente import ClienteCrear, ClienteEditar
from app.schemas.gestion_cliente import CobroRegistrar, CargoDefinir, NotaCrear
from app.services import gestion_cliente_service as s, dinero_service, cliente_service, calendario_service
from app.services import tarea_service


def datos(cuentas, **cambios):
    return CobroRegistrar(**dict(dict(solicitud_id=uuid4(), cuenta_id=cuentas.caja.id,
        monto="10", importe_mes="20", fecha=date.today()), **cambios))


def test_cobro_idempotente_y_abono_en_cuenta(db, mundo, cuentas):
    d = datos(cuentas)
    uno = s.registrar_cobro(db, mundo.gerente, mundo.cliente_ana.id, 2026, 1, d)
    assert s.registrar_cobro(db, mundo.gerente, mundo.cliente_ana.id, 2026, 1, d) == uno
    assert db.query(MovimientoDinero).count() == db.query(ReciboMensual).count() == 1
    assert dinero_service.listar_cuentas(db, mundo.gerente)[0].saldo == Decimal("10")
    resumen = s.cobros_anuales(db, mundo.gerente, mundo.cliente_ana.id, 2026)
    assert len(resumen) == 12
    assert resumen[0]['estado'] == 'parcial'
    assert resumen[0]['saldo'] == Decimal('10')
    assert resumen[1]['monto'] is None
    s.registrar_cobro(db, mundo.gerente, mundo.cliente_ana.id, 2026, 1, datos(cuentas, cuenta_id=cuentas.pichincha.id))
    resumen = s.cobros_anuales(db, mundo.gerente, mundo.cliente_ana.id, 2026)
    assert resumen[0]['estado'] == 'pagado'
    assert resumen[0]['recibos'][1]['medio'] == 'Transferencia'
    dinero_service.anular_movimiento(db, uno['movimiento_id'], 'Cuenta incorrecta', mundo.gerente)
    assert s.cobros_anuales(db, mundo.gerente, mundo.cliente_ana.id, 2026)[0]['saldo'] == Decimal('10')
    assert dinero_service.listar_cuentas(db, mundo.gerente)[0].saldo == 0


def test_cobro_rechaza_exceso_sin_crear_dinero(db, mundo, cuentas):
    with pytest.raises(HTTPException):
        s.registrar_cobro(db, mundo.gerente, mundo.cliente_ana.id, 2026, 1, datos(cuentas, monto='21'))
    db.rollback()
    assert db.query(MovimientoDinero).count() == db.query(CargoMensual).count() == 0


def test_no_cobrar_futuro_y_no_reusar_solicitud(db, mundo, cuentas):
    with pytest.raises(HTTPException):
        s.registrar_cobro(db, mundo.gerente, mundo.cliente_ana.id, 2026, 1, datos(cuentas, fecha=date.today()+timedelta(days=1)))
    d = datos(cuentas)
    s.registrar_cobro(db, mundo.gerente, mundo.cliente_ana.id, 2026, 1, d)
    with pytest.raises(HTTPException) as error:
        s.registrar_cobro(db, mundo.gerente, mundo.cliente_beto.id, 2026, 1, d)
    assert error.value.status_code == 409


def test_no_rebajar_cargo_pagado_y_respeta_inicio(db, mundo, cuentas):
    c = mundo.cliente_ana
    c.inicio_servicio = date(2026, 3, 20); db.commit()
    with pytest.raises(HTTPException):
        s.definir_cargo(db, mundo.gerente, c.id, 2026, 2, CargoDefinir(monto=20))
    s.registrar_cobro(db, mundo.gerente, c.id, 2026, 3, datos(cuentas))
    with pytest.raises(HTTPException):
        s.definir_cargo(db, mundo.gerente, c.id, 2026, 3, CargoDefinir(monto=5))
    assert s.cobros_anuales(db, mundo.gerente, c.id, 2026)[0]['estado'] == 'anterior'


def test_notas_tienen_autor_y_respetan_acceso(db, mundo):
    c = mundo.cliente_ana
    s.agregar_nota(db, mundo.ana, c.id, NotaCrear(contenido='  Atendido desde marzo; antecedentes anteriores pendientes. '))
    nota = s.notas(db, mundo.gerente, c.id)[0]
    assert nota.autor_nombre == mundo.ana.nombre and nota.creado_en
    assert nota.contenido.startswith('Atendido')
    with pytest.raises(HTTPException):
        s.notas(db, mundo.beto, c.id)


def test_fecha_atencion_no_altera_vencimiento_y_filtra_agenda(db, mundo):
    c = mundo.cliente_ana; c.dia_atencion = 5
    v = CalendarioVencimientoSRI(cliente_id=c.id, tipo_declaracion='iva_mensual', periodo_anio=2026,
        periodo_mes=9, noveno_digito=6, fecha_vencimiento=date(2026, 10, 20))
    db.add(v); db.commit()
    assert v.fecha_atencion == date(2026, 10, 5) and v.fecha_vencimiento == date(2026, 10, 20)
    assert calendario_service.listar_vencimientos(db, mundo.gerente, desde=date(2026,10,1), hasta=date(2026,10,6)) == [v]
    c.dia_atencion = 28
    assert v.fecha_atencion == v.fecha_vencimiento


def test_tareas_se_preparan_antes_de_atencion_acordada(db, mundo, monkeypatch):
    class Fecha(date):
        @classmethod
        def today(cls):
            return cls(2026,10,3)
    monkeypatch.setattr(tarea_service, 'date', Fecha)
    c=mundo.cliente_ana; c.dia_atencion=5
    db.add(CalendarioVencimientoSRI(cliente_id=c.id,tipo_declaracion='iva_mensual',periodo_anio=2026,
        periodo_mes=9,noveno_digito=6,fecha_vencimiento=date(2026,10,20)))
    db.commit()
    tareas=tarea_service.generar_tareas_automaticas_de_vencimientos(db,5)
    assert len(tareas)==1 and tareas[0].fecha_vencimiento==date(2026,10,20)


def test_general_puede_tener_periodicidad_semestral(db, mundo):
    c = mundo.cliente_ana; c.regimen_tributario = 'general'; c.periodicidad_iva = 'semestral'; db.commit()
    assert calendario_service.generar_vencimientos_de_cliente(db,c,2026) == 2
    db.flush()
    assert {v.periodo_mes for v in db.query(CalendarioVencimientoSRI)} == {6,12}
    c.regimen_tributario='rimpe_negocio_popular'
    assert c.frecuencia_iva == 'no_aplica'


def test_regimen_pendiente_no_inventa_obligaciones(db, mundo):
    c = mundo.cliente_ana
    c.regimen_tributario = 'por_confirmar'
    c.tipo_contribuyente = 'sociedad'
    db.commit()
    assert c.frecuencia_iva == 'pendiente'
    assert calendario_service.generar_vencimientos_de_cliente(db, c, 2026) == 0


def test_crear_asignado_y_duplicado(db, mundo):
    c = cliente_service.crear_cliente(db, ClienteCrear(nombre_cliente='Importado',ruc_cedula='0912345675', usuario_responsable_id=mundo.ana.id), mundo.gerente)
    assert c.usuario_responsable_id == mundo.ana.id
    with pytest.raises(HTTPException) as e:
        cliente_service.crear_cliente(db, ClienteCrear(nombre_cliente='Duplicado',ruc_cedula=c.ruc_cedula), mundo.gerente)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException):
        cliente_service.editar_cliente(db, c.id, ClienteEditar(tarifa_mensual=20), mundo.ana)


def test_observacion_inicial_se_guarda_en_historial(db, mundo):
    c = cliente_service.crear_cliente(db, ClienteCrear(nombre_cliente='Cliente nuevo', ruc_cedula='0912345675',
        observacion='  Atención desde octubre; períodos anteriores pendientes.  '), mundo.ana)
    nota = s.notas(db, mundo.ana, c.id)[0]
    assert nota.contenido == 'Atención desde octubre; períodos anteriores pendientes.'
    assert nota.autor_id == mundo.ana.id and nota.creado_en


@pytest.mark.parametrize('rol',['ana','admin'])
def test_mensualidades_exclusivas_gerente(db, mundo, rol):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: getattr(mundo,rol)
    try:
        with TestClient(app) as client:
            assert client.get(f'/api/v1/clientes/{mundo.cliente_ana.id}/mensualidades/2026').status_code == 403
    finally:
        app.dependency_overrides.clear()
