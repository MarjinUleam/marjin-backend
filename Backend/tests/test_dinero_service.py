from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.pago import Pago
from app.schemas.dinero import (
    CuentaCrear,
    CuentaEditar,
    MovimientoCrear,
    ReciboCrear,
    TransferenciaCrear,
)
from app.schemas.tarea import TareaCrear
from app.services import dinero_service, pago_service, tarea_service


def _movimiento(db, actor, cuenta, tipo="ingreso", concepto="cobro", monto="10.00", **extra):
    return dinero_service.registrar_movimiento(
        db, MovimientoCrear(cuenta_id=cuenta.id, tipo=tipo, concepto=concepto, monto=Decimal(monto), **extra), actor
    )


def _saldos(db, actor):
    return {c.nombre: c.saldo for c in dinero_service.listar_cuentas(db, actor)}


def _tarea_con_pago(db, mundo, monto=50):
    tarea = tarea_service.crear_tarea(
        db,
        TareaCrear(titulo="Trámite", cliente_id=mundo.cliente_ana.id, usuario_asignado_id=mundo.ana.id, monto=monto),
        mundo.gerente,
    )
    pago = db.query(Pago).filter(Pago.tarea_id == tarea.id).one()
    return tarea, pago


# --- cuentas y saldos ---


def test_el_saldo_es_el_inicial_mas_ingresos_menos_egresos(db, mundo, cuentas):
    _movimiento(db, mundo.gerente, cuentas.pichincha, "ingreso", "cobro", "50.00")
    _movimiento(db, mundo.gerente, cuentas.pichincha, "egreso", "gasto", "20.00")
    assert _saldos(db, mundo.gerente)["Banco Pichincha"] == Decimal("130.00")  # 100 + 50 - 20
    assert _saldos(db, mundo.gerente)["Caja"] == Decimal("0")


def test_solo_el_gerente_ve_los_saldos(db, mundo, cuentas):
    _movimiento(db, mundo.gerente, cuentas.caja, monto="15.00")
    de_ana = dinero_service.listar_cuentas(db, mundo.ana)
    assert {c.nombre for c in de_ana} == {"Caja", "Banco Pichincha", "Banco Guayaquil"}
    assert all(c.saldo is None and c.saldo_inicial is None for c in de_ana)


def test_el_administrador_no_maneja_dinero(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        dinero_service.listar_cuentas(db, mundo.admin)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.admin, cuentas.caja)
    assert error.value.status_code == 403


def test_la_caja_aparece_primero_y_las_cuentas_desactivadas_se_pueden_ocultar(db, mundo, cuentas):
    dinero_service.editar_cuenta(db, cuentas.guayaquil.id, CuentaEditar(activa=False), mundo.gerente)
    nombres = [c.nombre for c in dinero_service.listar_cuentas(db, mundo.gerente, solo_activas=True)]
    assert nombres == ["Caja", "Banco Pichincha"]


def test_no_se_repiten_nombres_de_cuenta(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        dinero_service.crear_cuenta(db, CuentaCrear(nombre="Banco Pichincha", tipo="banco"), mundo.gerente)
    assert error.value.status_code == 400
    nueva = dinero_service.crear_cuenta(db, CuentaCrear(nombre="Banco del Austro", tipo="banco"), mundo.gerente)
    assert nueva.saldo == Decimal("0")


def test_una_cuenta_desactivada_no_recibe_movimientos(db, mundo, cuentas):
    dinero_service.editar_cuenta(db, cuentas.guayaquil.id, CuentaEditar(activa=False), mundo.gerente)
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.gerente, cuentas.guayaquil)
    assert error.value.status_code == 400


# --- registrar movimientos ---


def test_una_trabajadora_registra_movimientos_a_su_nombre(db, mundo, cuentas):
    movimiento = _movimiento(db, mundo.ana, cuentas.caja, monto="25.50", fecha=date(2026, 9, 1))
    assert movimiento.responsable_id == mundo.ana.id
    assert movimiento.registrado_por_id == mundo.ana.id
    assert movimiento.fecha == date(2026, 9, 1)


def test_una_trabajadora_no_anota_a_nombre_de_otra_pero_el_gerente_si(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.ana, cuentas.caja, responsable_id=mundo.beto.id)
    assert error.value.status_code == 403

    movimiento = _movimiento(db, mundo.gerente, cuentas.caja, responsable_id=mundo.beto.id)
    assert movimiento.responsable_id == mundo.beto.id
    assert movimiento.registrado_por_id == mundo.gerente.id


def test_el_responsable_debe_ser_alguien_que_maneje_dinero(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.gerente, cuentas.caja, responsable_id=mundo.admin.id)
    assert error.value.status_code == 400


def test_el_concepto_debe_tener_sentido_para_el_tipo(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.gerente, cuentas.caja, "ingreso", "gasto")
    assert error.value.status_code == 400
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.gerente, cuentas.caja, "egreso", "cobro")
    assert error.value.status_code == 400


def test_un_deposito_o_un_retiro_nunca_se_anotan_sueltos():
    # Siempre mueven dinero entre la Caja y un banco: solo existen como transferencia.
    for concepto in ("deposito", "retiro", "transferencia"):
        with pytest.raises(ValueError):
            MovimientoCrear(cuenta_id=1, tipo="ingreso", concepto=concepto, monto=Decimal("5"))


def test_el_monto_debe_ser_positivo():
    with pytest.raises(ValueError):
        MovimientoCrear(cuenta_id=1, tipo="ingreso", concepto="cobro", monto=Decimal("0"))
    with pytest.raises(ValueError):
        MovimientoCrear(cuenta_id=1, tipo="ingreso", concepto="cobro", monto=Decimal("-5"))


def test_un_movimiento_de_un_pago_completa_la_tarea_y_el_cliente(db, mundo, cuentas):
    tarea, pago = _tarea_con_pago(db, mundo)
    movimiento = _movimiento(db, mundo.ana, cuentas.caja, pago_id=pago.id)
    assert movimiento.tarea_id == tarea.id
    assert movimiento.cliente_id == mundo.cliente_ana.id


def test_una_trabajadora_no_vincula_tareas_ni_clientes_ajenos(db, mundo, cuentas):
    tarea, _ = _tarea_con_pago(db, mundo)  # es de Ana
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.beto, cuentas.caja, tarea_id=tarea.id)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.beto, cuentas.caja, cliente_id=mundo.cliente_ana.id)
    assert error.value.status_code == 403
    # Con lo suyo sí.
    propio = _movimiento(db, mundo.beto, cuentas.caja, cliente_id=mundo.cliente_beto.id)
    assert propio.cliente_id == mundo.cliente_beto.id and propio.cliente_documento == "0987654321001"


def test_no_se_mezclan_una_tarea_y_un_cliente_que_no_van_juntos(db, mundo, cuentas):
    tarea, _ = _tarea_con_pago(db, mundo)
    with pytest.raises(HTTPException) as error:
        _movimiento(db, mundo.gerente, cuentas.caja, tarea_id=tarea.id, cliente_id=mundo.cliente_beto.id)
    assert error.value.status_code == 400


# --- transferencias ---


def _transferir(db, actor, origen, destino, monto="40.00", **extra):
    return dinero_service.registrar_transferencia(
        db,
        TransferenciaCrear(cuenta_origen_id=origen.id, cuenta_destino_id=destino.id, monto=Decimal(monto), **extra),
        actor,
    )


def test_un_deposito_baja_el_saldo_del_banco_y_deja_el_efectivo_en_la_caja(db, mundo, cuentas):
    # Un cliente llega a depositar: el efectivo queda en la Caja y el saldo del banco baja.
    salida, entrada = _transferir(db, mundo.ana, cuentas.pichincha, cuentas.caja)

    assert (salida.cuenta_id, entrada.cuenta_id) == (cuentas.pichincha.id, cuentas.caja.id)
    assert (salida.tipo, entrada.tipo) == ("egreso", "ingreso")
    assert salida.concepto == entrada.concepto == "deposito"
    assert salida.grupo_transferencia == entrada.grupo_transferencia is not None
    assert salida.responsable_id == mundo.ana.id
    saldos = _saldos(db, mundo.gerente)
    assert saldos["Caja"] == Decimal("40.00")
    assert saldos["Banco Pichincha"] == Decimal("60.00")  # 100 inicial - 40


def test_un_retiro_saca_efectivo_de_la_caja_y_sube_el_saldo_del_banco(db, mundo, cuentas):
    _movimiento(db, mundo.gerente, cuentas.caja, monto="200.00")
    salida, entrada = _transferir(db, mundo.ana, cuentas.caja, cuentas.pichincha)

    assert (salida.cuenta_id, entrada.cuenta_id) == (cuentas.caja.id, cuentas.pichincha.id)
    assert salida.concepto == entrada.concepto == "retiro"
    saldos = _saldos(db, mundo.gerente)
    assert saldos["Caja"] == Decimal("160.00")
    assert saldos["Banco Pichincha"] == Decimal("140.00")  # 100 inicial + 40


def test_entre_dos_bancos_es_una_transferencia(db, mundo, cuentas):
    entre_bancos = _transferir(db, mundo.ana, cuentas.pichincha, cuentas.guayaquil, "10.00")
    assert entre_bancos[0].concepto == "transferencia"


def test_depositar_caja_en_banco_conserva_el_total_y_se_anula_completo(db, mundo, cuentas):
    _movimiento(db, mundo.gerente, cuentas.caja, monto="200.00")
    salida, entrada = _transferir(db, mundo.gerente, cuentas.caja, cuentas.pichincha, "60.00", operacion="deposito_caja")
    assert salida.concepto == entrada.concepto == "deposito_caja"
    assert salida.grupo_transferencia == entrada.grupo_transferencia
    saldos = _saldos(db, mundo.gerente)
    assert saldos["Caja"] == Decimal("140.00")
    assert saldos["Banco Pichincha"] == Decimal("160.00")
    dinero_service.anular_movimiento(db, salida.id, "Banco incorrecto", mundo.gerente)
    saldos = _saldos(db, mundo.gerente)
    assert saldos["Caja"] == Decimal("200.00")
    assert saldos["Banco Pichincha"] == Decimal("100.00")
    db.refresh(entrada)
    assert entrada.anulado


def test_deposito_caja_rechaza_sentido_incorrecto_y_vinculos(db, mundo, cuentas):
    for origen, destino, extra in [
        (cuentas.pichincha, cuentas.caja, {}),
        (cuentas.pichincha, cuentas.guayaquil, {}),
        (cuentas.caja, cuentas.pichincha, {"cliente_id": mundo.cliente_ana.id}),
        (cuentas.caja, cuentas.pichincha, {"tarea_id": 999}),
    ]:
        with pytest.raises(HTTPException) as error:
            _transferir(db, mundo.gerente, origen, destino, operacion="deposito_caja", **extra)
        assert error.value.status_code == 400
    assert dinero_service.listar_movimientos(db, mundo.gerente) == []


def test_una_transferencia_necesita_dos_cuentas_distintas_y_activas(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        _transferir(db, mundo.ana, cuentas.caja, cuentas.caja)
    assert error.value.status_code == 400
    dinero_service.editar_cuenta(db, cuentas.guayaquil.id, CuentaEditar(activa=False), mundo.gerente)
    with pytest.raises(HTTPException) as error:
        _transferir(db, mundo.ana, cuentas.caja, cuentas.guayaquil)
    assert error.value.status_code == 400


# --- anular ---


def test_anular_un_movimiento_lo_saca_de_los_saldos_pero_lo_deja_en_el_libro(db, mundo, cuentas):
    movimiento = _movimiento(db, mundo.ana, cuentas.caja, monto="30.00")
    anulado = dinero_service.anular_movimiento(db, movimiento.id, "Me equivoqué de monto", mundo.gerente)

    assert anulado.anulado and anulado.anulado_motivo == "Me equivoqué de monto"
    assert anulado.anulado_por_id == mundo.gerente.id and anulado.anulado_en is not None
    assert _saldos(db, mundo.gerente)["Caja"] == Decimal("0")
    assert [m.id for m in dinero_service.listar_movimientos(db, mundo.gerente)] == [movimiento.id]
    assert dinero_service.listar_movimientos(db, mundo.gerente, incluir_anulados=False) == []


def test_no_se_anula_dos_veces(db, mundo, cuentas):
    movimiento = _movimiento(db, mundo.ana, cuentas.caja)
    dinero_service.anular_movimiento(db, movimiento.id, "Duplicado", mundo.gerente)
    with pytest.raises(HTTPException) as error:
        dinero_service.anular_movimiento(db, movimiento.id, "Otra vez", mundo.gerente)
    assert error.value.status_code == 400


def test_anular_una_transferencia_anula_sus_dos_movimientos(db, mundo, cuentas):
    salida, entrada = _transferir(db, mundo.ana, cuentas.caja, cuentas.pichincha)
    dinero_service.anular_movimiento(db, entrada.id, "Se depositó en otro banco", mundo.gerente)

    db.refresh(salida)
    db.refresh(entrada)
    assert salida.anulado and entrada.anulado
    saldos = _saldos(db, mundo.gerente)
    assert saldos["Caja"] == Decimal("0") and saldos["Banco Pichincha"] == Decimal("100.00")


# --- consultar el libro ---


def test_una_trabajadora_solo_ve_su_dinero_y_el_de_sus_tareas(db, mundo, cuentas):
    tarea_de_ana, _ = _tarea_con_pago(db, mundo)
    propio = _movimiento(db, mundo.ana, cuentas.caja)
    de_beto = _movimiento(db, mundo.beto, cuentas.caja)
    anotado_por_gerente_en_su_tarea = _movimiento(db, mundo.gerente, cuentas.caja, tarea_id=tarea_de_ana.id)
    ajeno_del_gerente = _movimiento(db, mundo.gerente, cuentas.caja)

    ids_ana = {m.id for m in dinero_service.listar_movimientos(db, mundo.ana)}
    assert ids_ana == {propio.id, anotado_por_gerente_en_su_tarea.id}
    assert de_beto.id not in ids_ana and ajeno_del_gerente.id not in ids_ana
    assert len(dinero_service.listar_movimientos(db, mundo.gerente)) == 4


def test_el_libro_se_filtra_por_cuenta_fecha_y_responsable(db, mundo, cuentas):
    _movimiento(db, mundo.ana, cuentas.caja, fecha=date(2026, 9, 1))
    _movimiento(db, mundo.ana, cuentas.pichincha, fecha=date(2026, 9, 10))
    de_beto = _movimiento(db, mundo.beto, cuentas.pichincha, fecha=date(2026, 9, 20))

    en_pichincha = dinero_service.listar_movimientos(db, mundo.gerente, cuenta_id=cuentas.pichincha.id)
    assert len(en_pichincha) == 2
    assert [m.id for m in dinero_service.listar_movimientos(db, mundo.gerente, desde=date(2026, 9, 15))] == [de_beto.id]
    assert len(dinero_service.listar_movimientos(db, mundo.gerente, hasta=date(2026, 9, 10))) == 2
    assert len(dinero_service.listar_movimientos(db, mundo.gerente, responsable_id=mundo.ana.id)) == 2


def test_lo_mas_reciente_sale_primero(db, mundo, cuentas):
    viejo = _movimiento(db, mundo.ana, cuentas.caja, fecha=date(2026, 8, 1))
    nuevo = _movimiento(db, mundo.ana, cuentas.caja, fecha=date(2026, 9, 1))
    assert [m.id for m in dinero_service.listar_movimientos(db, mundo.gerente)] == [nuevo.id, viejo.id]


# --- recibos de pagos: quién recibió cuánto ---


def test_un_pago_lleva_la_cuenta_de_quien_recibio_y_cuanto(db, mundo, cuentas):
    _, pago = _tarea_con_pago(db, mundo, monto=50)
    respuesta = pago_service.registrar_recibo(db, pago.id, ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("30.00")), mundo.ana)
    respuesta = pago_service.registrar_recibo(
        db,
        pago.id,
        ReciboCrear(cuenta_id=cuentas.pichincha.id, monto=Decimal("20.00"), observacion="Transferencia del cliente"),
        mundo.gerente,
    )

    assert respuesta.total_recibido == Decimal("50.00")
    assert respuesta.cliente_id == mundo.cliente_ana.id and respuesta.cliente_documento == "0912345678001"
    assert [(r.responsable_nombre, r.cuenta_nombre, r.monto) for r in respuesta.recibos] == [
        (mundo.ana.nombre, "Caja", Decimal("30.00")),
        (mundo.gerente.nombre, "Banco Pichincha", Decimal("20.00")),
    ]
    # ...y el dinero también cuenta en los saldos.
    saldos = _saldos(db, mundo.gerente)
    assert saldos["Caja"] == Decimal("30.00") and saldos["Banco Pichincha"] == Decimal("120.00")


def test_un_recibo_anulado_deja_de_contar_en_el_pago(db, mundo, cuentas):
    _, pago = _tarea_con_pago(db, mundo)
    pago_service.registrar_recibo(db, pago.id, ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("30.00")), mundo.ana)
    recibo = dinero_service.listar_movimientos(db, mundo.gerente, pago_id=pago.id)[0]
    dinero_service.anular_movimiento(db, recibo.id, "Lo anoté en el pago equivocado", mundo.gerente)

    respuesta = pago_service.obtener_pago_de_tarea(db, pago.tarea_id, mundo.gerente)
    assert respuesta.total_recibido == 0 and respuesta.recibos == []


def test_cobro_completo_repetido_no_duplica_el_saldo_de_caja(db, mundo, cuentas):
    _, pago = _tarea_con_pago(db, mundo, monto=58)
    datos = ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("58.00"))
    pago_service.registrar_recibo(db, pago.id, datos, mundo.ana)
    with pytest.raises(HTTPException) as error:
        pago_service.registrar_recibo(db, pago.id, datos, mundo.ana)
    assert error.value.status_code == 409
    db.rollback()
    assert _saldos(db, mundo.gerente)["Caja"] == Decimal("58.00")
    respuesta = pago_service.obtener_pago_de_tarea(db, pago.tarea_id, mundo.gerente)
    assert len(respuesta.recibos) == 1
    assert respuesta.total_recibido == Decimal("58.00")


def test_cobro_desde_movimientos_tambien_respeta_pendiente_del_pago(db, mundo, cuentas):
    _, pago = _tarea_con_pago(db, mundo, monto=50)
    pago_service.registrar_recibo(db, pago.id,
        ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("30.00")), mundo.ana)
    with pytest.raises(HTTPException) as error:
        dinero_service.registrar_movimiento(db, MovimientoCrear(
            cuenta_id=cuentas.pichincha.id, tipo="ingreso", concepto="cobro",
            pago_id=pago.id, monto=Decimal("20.01")), mundo.gerente)
    assert error.value.status_code == 409
    db.rollback()
    respuesta = pago_service.registrar_recibo(db, pago.id,
        ReciboCrear(cuenta_id=cuentas.pichincha.id, monto=Decimal("20.00")), mundo.gerente)
    assert respuesta.total_recibido == Decimal("50.00")


def test_anular_recibo_permite_registrar_el_importe_correcto(db, mundo, cuentas):
    _, pago = _tarea_con_pago(db, mundo, monto=58)
    datos = ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("58.00"))
    respuesta = pago_service.registrar_recibo(db, pago.id, datos, mundo.ana)
    dinero_service.anular_movimiento(db, respuesta.recibos[0].id,
        "Cuenta incorrecta, se vuelve a registrar", mundo.gerente)
    corregido = pago_service.registrar_recibo(db, pago.id,
        ReciboCrear(cuenta_id=cuentas.pichincha.id, monto=Decimal("58.00")), mundo.gerente)
    assert corregido.total_recibido == Decimal("58.00")
    assert _saldos(db, mundo.gerente)["Caja"] == Decimal("0.00")


def test_solo_quien_tiene_acceso_a_la_tarea_registra_recibos(db, mundo, cuentas):
    _, pago = _tarea_con_pago(db, mundo)  # tarea de Ana
    with pytest.raises(HTTPException) as error:
        pago_service.registrar_recibo(db, pago.id, ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("5")), mundo.beto)
    assert error.value.status_code == 403


# --- integridad del libro ---


def test_no_se_elimina_una_tarea_con_dinero_registrado(db, mundo, cuentas):
    tarea, pago = _tarea_con_pago(db, mundo)
    movimiento = _movimiento(db, mundo.ana, cuentas.caja, pago_id=pago.id)
    dinero_service.anular_movimiento(db, movimiento.id, "Prueba", mundo.gerente)  # ni anulado se pierde

    with pytest.raises(HTTPException) as error:
        tarea_service.eliminar_tarea(db, tarea.id, mundo.gerente)
    assert error.value.status_code == 400
