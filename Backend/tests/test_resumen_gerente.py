from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.gestion_cliente import CargoMensual, ReciboMensual
from app.models.movimiento_dinero import MovimientoDinero
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.services import resumen_gerente_service as s


@pytest.fixture(autouse=True)
def hoy(monkeypatch):
    class Fecha(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 20)
    monkeypatch.setattr(s, "date", Fecha)


def cargo(db, cliente, monto, anio=2026, mes=11):
    registro = CargoMensual(cliente_id=cliente.id, anio=anio, mes=mes, monto=Decimal(str(monto)))
    db.add(registro); db.flush()
    return registro


def pago(db, mundo, monto, **campos):
    tarea = Tarea(titulo="Servicio ficticio", cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id,
        fecha_asignacion=datetime(2026, 11, 5), fecha_vencimiento=date(2026, 11, 10), **campos)
    db.add(tarea); db.flush()
    registro = Pago(tarea_id=tarea.id, monto=Decimal(str(monto)), estado="pendiente")
    db.add(registro); db.flush()
    return registro


def recibo(db, mundo, cuentas, monto, fecha=date(2026, 11, 10), *, cargo=None, pago=None, anulado=False):
    from uuid import uuid4
    movimiento = MovimientoDinero(cuenta_id=cuentas.caja.id, cliente_id=mundo.cliente_ana.id,
        tipo="ingreso", concepto="cobro", monto=Decimal(str(monto)), fecha=fecha,
        responsable_id=mundo.ana.id, registrado_por_id=mundo.ana.id,
        pago_id=pago.id if pago else None, tarea_id=pago.tarea_id if pago else None, anulado=anulado)
    db.add(movimiento); db.flush()
    if cargo:
        db.add(ReciboMensual(cargo_id=cargo.id, movimiento_id=movimiento.id, solicitud_id=str(uuid4())))
    db.flush()
    return movimiento


def test_separa_prevision_recepcion_y_deuda_sin_inventar_mensualidades(db, mundo, cuentas):
    c = mundo.cliente_ana
    c.inicio_servicio = date(2026, 1, 15); c.tarifa_mensual = Decimal("30")
    p = pago(db, mundo, 50)
    recibo(db, mundo, cuentas, 20, pago=p)
    db.commit()
    r = s.resumen(db, mundo.gerente, 2026, 11)
    assert r["clientes_activos"] == 2
    assert r["previsto"] == {"honorarios": Decimal("30"), "tareas": 0, "total": Decimal("30")}
    assert r["cobrado"]["total"] == r["pendiente"]["total"] == 0
    extras = s.resumen(db, mundo.gerente, 2026, 11, origen="extras")
    assert extras["previsto"]["total"] == Decimal("50")
    assert extras["cobrado"]["total"] == Decimal("20")
    assert extras["pendiente"]["total"] == Decimal("30")
    assert extras["por_preparar"] == extras["por_configurar"] == []
    assert len(r["por_preparar"]) == len(r["por_configurar"]) == 1
    assert db.query(CargoMensual).count() == 0


def test_deuda_acumulada_fecha_real_y_cargo_definido_conserva_importe(db, mundo, cuentas):
    c = mundo.cliente_ana
    c.inicio_servicio = date(2026, 1, 1); c.tarifa_mensual = Decimal("99")
    anterior = cargo(db, c, 30, mes=10)
    actual = cargo(db, c, 20)
    recibo(db, mundo, cuentas, 10, cargo=anterior)
    recibo(db, mundo, cuentas, 5, cargo=actual)
    recibo(db, mundo, cuentas, 500, cargo=actual, anulado=True)
    db.commit()
    r = s.resumen(db, mundo.gerente, 2026, 11)
    assert r["previsto"]["honorarios"] == Decimal("20")
    assert r["cobrado"]["honorarios"] == Decimal("15")
    assert r["pendiente"]["honorarios"] == Decimal("35")
    assert len(r["deudores"][0]["detalle"]) == 2
    assert {p["mes"] for p in r["pagos"]} == {10, 11}
    assert all(p["fecha"] == date(2026, 11, 10) for p in r["pagos"])


def test_historico_no_descuenta_un_pago_recibido_despues_del_corte(db, mundo, cuentas):
    c = cargo(db, mundo.cliente_ana, 30, mes=10)
    recibo(db, mundo, cuentas, 30, fecha=date(2026, 11, 5), cargo=c)
    db.commit()
    octubre = s.resumen(db, mundo.gerente, 2026, 10)
    assert octubre["pendiente"]["honorarios"] == Decimal("30")
    assert octubre["cobrado"]["total"] == 0
    noviembre = s.resumen(db, mundo.gerente, 2026, 11)
    assert noviembre["pendiente"]["honorarios"] == 0
    assert noviembre["cobrado"]["total"] == Decimal("30")


def test_fecha_de_confirmacion_no_inventa_ingreso_y_no_marca_deudor(db, mundo):
    p = pago(db, mundo, 58)
    p.estado = "pagado"; p.fecha_pago = datetime(2026, 11, 12, tzinfo=timezone.utc)
    db.commit()
    assert s.resumen(db, mundo.gerente, 2026, 11)["por_conciliar"] == []
    r = s.resumen(db, mundo.gerente, 2026, 11, origen="extras")
    assert r["cobrado"]["total"] == r["pendiente"]["total"] == 0
    assert r["por_conciliar"][0]["importe"] == Decimal("58")
    assert r["por_conciliar"][0]["tarea_id"] == p.tarea_id


def test_inactivos_conservan_deudas_y_clientes_futuros_no_generan_prevision(db, mundo):
    cargo(db, mundo.cliente_ana, 20)
    mundo.cliente_ana.activo = False
    mundo.cliente_beto.inicio_servicio = date(2027, 1, 1)
    mundo.cliente_beto.tarifa_mensual = Decimal("300")
    db.commit()
    r = s.resumen(db, mundo.gerente, 2026, 11)
    assert r["clientes_activos"] == 1
    assert r["pendiente"]["honorarios"] == Decimal("20")
    assert r["previsto"]["honorarios"] == Decimal("20")
    assert r["por_preparar"] == r["por_configurar"] == []


def test_preparacion_expresa_no_duplica_ni_modifica_importes_anteriores(db, mundo):
    c = mundo.cliente_ana
    c.inicio_servicio = date(2026, 1, 1); c.tarifa_mensual = Decimal("20")
    anterior = cargo(db, c, 10, mes=10)
    db.commit()
    assert s.preparar_mensualidades(db, mundo.gerente, 2026, 11,
        [SimpleNamespace(cliente_id=c.id, monto=Decimal("20"))]) == {"creados": 1}
    assert s.preparar_mensualidades(db, mundo.gerente, 2026, 11, []) == {"creados": 0}
    assert db.query(CargoMensual).count() == 2
    assert db.get(CargoMensual, anterior.id).monto == Decimal("10")


def test_prevision_obsoleta_rechaza_lote_completo(db, mundo):
    for c in (mundo.cliente_ana, mundo.cliente_beto):
        c.inicio_servicio = date(2026, 1, 1); c.tarifa_mensual = Decimal("20")
    db.commit()
    with pytest.raises(HTTPException) as error:
        s.preparar_mensualidades(db, mundo.gerente, 2026, 11,
            [SimpleNamespace(cliente_id=mundo.cliente_ana.id, monto=Decimal("10"))])
    assert error.value.status_code == 409
    assert db.query(CargoMensual).count() == 0


def test_transferencias_no_son_cobros_y_doble_vinculo_no_duplica_totales(db, mundo, cuentas):
    p = pago(db, mundo, 50)
    c = cargo(db, mundo.cliente_ana, 50)
    recibo(db, mundo, cuentas, 10, pago=p, cargo=c)
    extra = recibo(db, mundo, cuentas, 800)
    extra.concepto = "deposito"
    db.commit()
    r = s.resumen(db, mundo.gerente, 2026, 11)
    assert r["cobrado"] == {"honorarios": Decimal("10"), "tareas": 0, "total": Decimal("10")}
    assert len(r["pagos"]) == 1


def test_paginacion_busqueda_y_totales_no_dependen_de_la_pagina(db, mundo, cuentas):
    c = cargo(db, mundo.cliente_ana, 100)
    for _ in range(53):
        recibo(db, mundo, cuentas, 1, cargo=c)
    db.commit()
    r = s.resumen(db, mundo.gerente, 2026, 11, pagina=2)
    assert len(r["pagos"]) == 3 and r["pagos_total"] == 53 and r["paginas"] == 2
    assert r["cobrado"]["total"] == Decimal("53")
    assert s.resumen(db, mundo.gerente, 2026, 11, buscar="nadie")["pagos"] == []
    assert s.resumen(db, mundo.gerente, 2026, 11, buscar="%_%")["pagos"] == []


def test_confirmado_anticipado_se_revisa_y_cobro_futuro_no_es_deuda_actual(db, mundo):
    p = pago(db, mundo, 50)
    p.tarea.fecha_vencimiento = date(2026, 12, 10)
    p.estado = "pagado"; p.fecha_pago = datetime(2026, 11, 10)
    db.commit()
    r = s.resumen(db, mundo.gerente, 2026, 11, origen="extras")
    assert r["por_conciliar_total"] == 1
    assert r["pendiente"]["total"] == r["previsto"]["tareas"] == 0


def test_instante_utc_se_compara_con_el_dia_de_portoviejo():
    assert s._fecha_local(datetime(2026, 12, 1, 2, tzinfo=timezone.utc)) == date(2026, 11, 30)


def test_cincuenta_honorarios_y_cincuenta_ocho_extra_no_se_mezclan(db, mundo, cuentas):
    c = cargo(db, mundo.cliente_ana, 50)
    p = pago(db, mundo, 58)
    recibo(db, mundo, cuentas, 50, cargo=c)
    recibo(db, mundo, cuentas, 58, pago=p)
    db.commit()
    honorarios = s.resumen(db, mundo.gerente, 2026, 11)
    extras = s.resumen(db, mundo.gerente, 2026, 11, origen="extras")
    assert honorarios["cobrado"]["total"] == Decimal("50")
    assert extras["cobrado"]["total"] == Decimal("58")
    assert len(honorarios["pagos"]) == len(extras["pagos"]) == 1
    assert honorarios["pagos"][0]["tipo"] == "honorarios"
    assert extras["pagos"][0]["tipo"] == "tareas"
    assert db.query(MovimientoDinero).count() == 2


def test_resumen_es_solo_lectura_y_consultas_no_crecen_por_cliente(db, mundo, cuentas):
    c = cargo(db, mundo.cliente_ana, 20)
    recibo(db, mundo, cuentas, 10, cargo=c)
    db.commit()
    assert mundo.gerente.rol.codigo == "gerente"
    consultas = []
    def observar(_conn, _cursor, sentencia, *_):
        consultas.append(sentencia)
    event.listen(db.bind, 'before_cursor_execute', observar)
    try:
        s.resumen(db, mundo.gerente, 2026, 11)
    finally:
        event.remove(db.bind, 'before_cursor_execute', observar)
    assert len(consultas) <= 8
    assert all(q.lstrip().upper().startswith('SELECT') for q in consultas)


def test_fallo_auditoria_revierte_todo_el_lote(db, mundo, monkeypatch):
    from app.models.auditoria import Auditoria
    c = mundo.cliente_ana
    c.inicio_servicio = date(2026, 1, 1); c.tarifa_mensual = Decimal('20')
    db.commit()
    def fallar(_mapper, _connection, _target):
        raise RuntimeError('Fallo ficticio de auditoria')
    event.listen(Auditoria, 'before_insert', fallar)
    try:
        with pytest.raises(RuntimeError):
            s.preparar_mensualidades(db, mundo.gerente, 2026, 11, [SimpleNamespace(cliente_id=c.id, monto=Decimal('20'))])
    finally:
        event.remove(Auditoria, 'before_insert', fallar)
    assert db.query(CargoMensual).count() == 0


def test_api_devuelve_importes_exactos_y_valida_periodos(db, mundo):
    mundo.cliente_ana.inicio_servicio = date(2026, 1, 1)
    mundo.cliente_ana.tarifa_mensual = Decimal('20.15')
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: mundo.gerente
    try:
        with TestClient(app) as client:
            r = client.get('/api/v1/resumen-gerente?anio=2026&mes=11')
            assert r.status_code == 200
            assert r.json()['previsto']['honorarios'] == '20.15'
            assert r.json()['origen'] == 'honorarios'
            extra = client.get('/api/v1/resumen-gerente?anio=2026&mes=11&origen=extras')
            assert extra.json()['origen'] == 'extras'
            assert Decimal(extra.json()['previsto']['total']) == 0
            assert client.get('/api/v1/resumen-gerente?anio=2026&mes=11&origen=ambos').status_code == 422
            assert client.get('/api/v1/resumen-gerente?anio=2026&mes=13').status_code == 422
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("rol", ["ana", "admin"])
def test_rutas_y_servicio_exclusivos_de_gerente(db, mundo, rol):
    usuario = getattr(mundo, rol)
    with pytest.raises(HTTPException):
        s.resumen(db, usuario, 2026, 11)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: usuario
    try:
        with TestClient(app) as client:
            assert client.get('/api/v1/resumen-gerente?anio=2026&mes=11').status_code == 403
            assert client.post('/api/v1/resumen-gerente/preparar-mensualidades', json={"anio": 2026, "mes": 11, "clientes": []}).status_code == 403
    finally:
        app.dependency_overrides.clear()
