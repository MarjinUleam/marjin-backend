from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.categoria_tarea import CategoriaTarea
from app.models.movimiento_dinero import MovimientoDinero
from app.models.notificacion import Notificacion
from app.models.pago import Pago
from app.schemas.tarea import TareaChecklist, TareaCrear, TareaEditar
from app.services import tarea_service


def _crear(db, m, actor, *, cliente=None, asignado=None, sin_cliente=False, **extra):
    datos = TareaCrear(
        titulo=extra.pop("titulo", "Tarea de prueba"),
        cliente_id=None if sin_cliente else (cliente or m.cliente_ana).id,
        usuario_asignado_id=asignado.id if asignado else None,
        **extra,
    )
    return tarea_service.crear_tarea(db, datos, actor)


def _acciones(db, m, tarea):
    return [h.accion for h in tarea_service.obtener_historial(db, tarea.id, m.gerente)]


def _notificaciones(db, usuario):
    return db.query(Notificacion).filter(Notificacion.usuario_destino_id == usuario.id).all()


# --- crear ---


def test_el_gerente_crea_una_tarea_para_una_trabajadora(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)

    assert tarea.usuario_asignado_id == mundo.ana.id
    assert tarea.asignado_por_id == mundo.gerente.id
    assert tarea.clasificacion == "otro"
    # Es un pendiente a futuro para la trabajadora, no algo que ya se hizo.
    assert tarea.estado == "pendiente"
    assert tarea.fecha_completado is None
    assert _acciones(db, mundo, tarea) == ["creada"]
    assert len(_notificaciones(db, mundo.ana)) == 1


def test_el_gerente_debe_indicar_a_quien_asignarla(db, mundo):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.gerente)
    assert error.value.status_code == 400


def test_una_trabajadora_se_crea_su_propia_tarea_sin_notificarse(db, mundo):
    tarea = _crear(db, mundo, mundo.ana)  # sin usuario_asignado_id: es ella misma

    assert tarea.usuario_asignado_id == mundo.ana.id
    assert tarea.asignado_por_id == mundo.ana.id
    assert _notificaciones(db, mundo.ana) == []


def test_lo_que_una_trabajadora_digita_para_si_misma_ya_queda_completado(db, mundo, cuentas):
    """
    Lo que escribe una trabajadora (un retiro, un depósito o cualquier otra
    tarea) es trabajo que ya hizo, no un pendiente a futuro — a diferencia de
    lo que le asigna el Gerente.
    """
    otra = _crear(db, mundo, mundo.ana, tipo="otro")
    deposito = _crear(db, mundo, mundo.ana, tipo="deposito", cuenta_id=cuentas.guayaquil.id, monto_operacion=Decimal("80"))

    for tarea in (otra, deposito):
        assert tarea.estado == "completada"
        assert tarea.fecha_completado is not None

    # Pero si el Gerente se la asigna a otra, sigue siendo un pendiente normal.
    asignada = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, tipo="otro")
    assert asignada.estado == "pendiente"
    assert asignada.fecha_completado is None


def test_una_declaracion_propia_no_se_autocompleta(db, mundo):
    """Las declaraciones tienen su propio flujo (requisitos -> declarada, solo el Gerente): no se autocompletan al crearlas."""
    tarea = _crear(db, mundo, mundo.ana, tipo="declaracion")
    assert tarea.estado == "pendiente"
    assert tarea.fecha_completado is None


# --- cliente opcional (retiro/depósito/otro) ---


def test_un_retiro_o_deposito_puede_quedar_sin_cliente(db, mundo, cuentas):
    """Alguien que llega a hacer una operación suelta, sin facturarle a ningún cliente de la gestoría."""
    retiro = _crear(db, mundo, mundo.ana, sin_cliente=True, tipo="retiro", cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("20"))
    deposito = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, sin_cliente=True, tipo="deposito", cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("20"))

    for tarea in (retiro, deposito):
        assert tarea.cliente_id is None
        assert tarea.cliente_nombre is None


def test_una_tarea_otro_puede_quedar_sin_cliente(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, sin_cliente=True, tipo="otro")
    assert tarea.cliente_id is None


def test_una_declaracion_no_puede_quedar_sin_cliente(db, mundo):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.ana, sin_cliente=True, tipo="declaracion")
    assert error.value.status_code == 400


def test_una_trabajadora_no_puede_crearle_tareas_a_otra(db, mundo):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.ana, asignado=mundo.beto)
    assert error.value.status_code == 403


def test_una_trabajadora_no_puede_crear_tareas_sobre_clientes_ajenos(db, mundo):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.ana, cliente=mundo.cliente_beto)
    assert error.value.status_code == 403


def test_el_administrador_no_crea_tareas(db, mundo):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.admin, asignado=mundo.ana)
    assert error.value.status_code == 403


def test_la_clasificacion_se_deduce_del_tipo_si_no_se_indica(db, mundo):
    declaracion = _crear(db, mundo, mundo.ana, tipo="declaracion")
    bancaria = _crear(db, mundo, mundo.ana, clasificacion="bancario")

    assert declaracion.clasificacion == "tributario"
    assert bancaria.clasificacion == "bancario"


# --- editar ---


def test_una_trabajadora_no_edita_una_tarea_que_le_asigno_el_gerente(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    with pytest.raises(HTTPException) as error:
        tarea_service.editar_tarea(db, tarea.id, TareaEditar(titulo="Otro"), mundo.ana)
    assert error.value.status_code == 403


def test_una_trabajadora_si_edita_su_propia_tarea_y_queda_en_el_historial(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, titulo="Original")
    tarea = tarea_service.editar_tarea(db, tarea.id, TareaEditar(titulo="Nuevo titulo"), mundo.ana)

    assert tarea.titulo == "Nuevo titulo"
    assert _acciones(db, mundo, tarea) == ["creada", "editada"]


# --- checklist de declaración ---


def test_la_trabajadora_asignada_actualiza_el_checklist_aunque_no_sea_quien_la_creo(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, tipo="declaracion")

    actualizada = tarea_service.actualizar_checklist_declaracion(
        db,
        tarea.id,
        TareaChecklist(paso_compras_subidas="Hasta agosto", paso_retenciones="No tiene"),
        mundo.ana,
    )

    assert actualizada.paso_compras_subidas == "Hasta agosto"
    assert actualizada.paso_retenciones == "No tiene"
    assert actualizada.paso_facturas_descargadas is None
    assert _acciones(db, mundo, tarea) == ["creada", "checklist"]
    assert tarea_service.obtener_historial(db, tarea.id, mundo.gerente)[-1].usuario_id == mundo.ana.id


def test_el_gerente_tambien_actualiza_el_checklist(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, tipo="declaracion")

    actualizada = tarea_service.actualizar_checklist_declaracion(
        db, tarea.id, TareaChecklist(paso_ventas_registradas="Hasta septiembre"), mundo.gerente
    )

    assert actualizada.paso_ventas_registradas == "Hasta septiembre"


def test_otra_trabajadora_continua_el_checklist_sin_reasignar(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, tipo="declaracion")
    actual = tarea_service.actualizar_checklist_declaracion(db, tarea.id, TareaChecklist(paso_compras_subidas="Hasta agosto"), mundo.beto)
    assert actual.paso_compras_subidas == "Hasta agosto"
    assert actual.usuario_asignado_id == mundo.ana.id
    assert [p["id"] for p in actual.aportantes] == [mundo.beto.id]


def test_el_checklist_no_aplica_a_tareas_que_no_son_declaracion(db, mundo):
    tarea = _crear(db, mundo, mundo.ana)  # tipo "otro" por defecto
    with pytest.raises(HTTPException) as error:
        tarea_service.actualizar_checklist_declaracion(db, tarea.id, TareaChecklist(paso_compras_subidas="Hasta agosto"), mundo.ana)
    assert error.value.status_code == 400


# --- estados de una tarea normal ---


def test_completar_una_tarea_normal_guarda_la_observacion_y_avisa_a_quien_la_asigno(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    tarea = tarea_service.completar_tarea(db, tarea.id, mundo.ana, "Se entregó todo al cliente")

    assert tarea.estado == "completada"
    assert tarea.fecha_completado is not None
    historial = tarea_service.obtener_historial(db, tarea.id, mundo.gerente)
    assert historial[-1].accion == "estado"
    assert "Se entregó todo al cliente" in historial[-1].detalle
    assert len(_notificaciones(db, mundo.gerente)) == 1


def test_reabrir_una_tarea_limpia_la_fecha_de_cierre(db, mundo):
    tarea = _crear(db, mundo, mundo.ana)
    tarea_service.completar_tarea(db, tarea.id, mundo.ana)
    tarea = tarea_service.cambiar_estado(db, tarea.id, "en_proceso", mundo.ana)

    assert tarea.estado == "en_proceso"
    assert tarea.fecha_completado is None


# --- flujo de una declaracion: requisitos (trabajadora) -> declara (gerente) ---


def test_la_trabajadora_no_puede_completar_una_declaracion(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, tipo="declaracion")
    with pytest.raises(HTTPException) as error:
        tarea_service.completar_tarea(db, tarea.id, mundo.ana)
    assert error.value.status_code == 403
    assert "Gerente" in error.value.detail


def test_flujo_completo_de_una_declaracion(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, cliente=mundo.cliente_ana, asignado=mundo.ana, tipo="declaracion")

    tarea = tarea_service.marcar_requisitos_listos(db, tarea.id, mundo.ana, "Faltaba una factura y ya llegó")
    assert tarea.estado == "requisitos_listos"
    assert tarea.requisitos_completos_por_id == mundo.ana.id
    assert not tarea.declarado
    assert any(n.tipo == "requisitos_listos" for n in _notificaciones(db, mundo.gerente))

    tarea = tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None, "Presentada sin novedades")
    assert tarea.estado == "completada"
    assert tarea.declarado
    assert tarea.declarado_por_id == mundo.gerente.id
    assert tarea.medio_declaracion == "sri"  # el cliente no tiene medio configurado
    assert any(n.tipo == "tarea_declarada" for n in _notificaciones(db, mundo.ana))
    assert _acciones(db, mundo, tarea) == ["creada", "requisitos_listos", "declarada"]


def test_el_medio_de_declaracion_sale_del_cliente_si_no_se_indica(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, cliente=mundo.cliente_beto, asignado=mundo.beto, tipo="declaracion")
    tarea = tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None)
    assert tarea.medio_declaracion == "omega"


def test_el_gerente_puede_elegir_otro_medio_al_declarar(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, cliente=mundo.cliente_beto, asignado=mundo.beto, tipo="declaracion")
    tarea = tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, "sri")
    assert tarea.medio_declaracion == "sri"


def test_solo_el_gerente_declara_y_solo_una_vez(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, tipo="declaracion")
    with pytest.raises(HTTPException) as error:
        tarea_service.declarar_tarea(db, tarea.id, mundo.ana, None)
    assert error.value.status_code == 403

    tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None)
    with pytest.raises(HTTPException) as error:
        tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None)
    assert error.value.status_code == 400


def test_arrastrar_a_completada_una_declaracion_la_declara_si_es_el_gerente(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, tipo="declaracion")
    tarea = tarea_service.cambiar_estado(db, tarea.id, "completada", mundo.gerente)
    assert tarea.declarado


def test_los_requisitos_solo_aplican_a_declaraciones(db, mundo):
    tarea = _crear(db, mundo, mundo.ana)  # tipo "otro"
    with pytest.raises(HTTPException) as error:
        tarea_service.marcar_requisitos_listos(db, tarea.id, mundo.ana)
    assert error.value.status_code == 400


def test_solo_el_gerente_reabre_una_declaracion_y_eso_le_quita_lo_declarado(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, tipo="declaracion")
    tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None)

    with pytest.raises(HTTPException) as error:
        tarea_service.cambiar_estado(db, tarea.id, "en_proceso", mundo.ana)
    assert error.value.status_code == 403

    tarea = tarea_service.cambiar_estado(db, tarea.id, "en_proceso", mundo.gerente)
    assert tarea.estado == "en_proceso"
    assert not tarea.declarado
    assert tarea.medio_declaracion is None


def test_volver_de_requisitos_listos_a_en_proceso_borra_la_marca_de_requisitos(db, mundo):
    tarea = _crear(db, mundo, mundo.ana, tipo="declaracion")
    tarea_service.marcar_requisitos_listos(db, tarea.id, mundo.ana)
    tarea = tarea_service.cambiar_estado(db, tarea.id, "en_proceso", mundo.ana)

    assert tarea.requisitos_completos_en is None
    assert tarea.requisitos_completos_por_id is None


# --- reasignar ---


def test_una_trabajadora_le_pasa_su_tarea_a_otra_con_motivo(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    tarea = tarea_service.reasignar_tarea(db, tarea.id, mundo.beto.id, "Estoy con licencia médica", mundo.ana)

    assert tarea.usuario_asignado_id == mundo.beto.id
    ultimo = tarea_service.obtener_historial(db, tarea.id, mundo.gerente)[-1]
    assert ultimo.accion == "reasignada"
    assert "Ana Trabajadora" in ultimo.detalle and "Beto Trabajador" in ultimo.detalle
    assert "licencia médica" in ultimo.detalle
    assert any(n.tipo == "tarea_reasignada" for n in _notificaciones(db, mundo.beto))
    assert any(n.tipo == "tarea_reasignada" for n in _notificaciones(db, mundo.gerente))


def test_despues_de_reasignar_la_anterior_pierde_el_acceso(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    tarea_service.reasignar_tarea(db, tarea.id, mundo.beto.id, "Carga de trabajo", mundo.ana)

    with pytest.raises(HTTPException) as error:
        tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.ana)
    assert error.value.status_code == 403


def test_el_gerente_reasigna_y_avisa_a_ambas(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    tarea_service.reasignar_tarea(db, tarea.id, mundo.beto.id, "Reparto de carga", mundo.gerente)

    assert any(n.tipo == "tarea_reasignada" for n in _notificaciones(db, mundo.beto))
    assert any(n.tipo == "tarea_reasignada" for n in _notificaciones(db, mundo.ana))


def test_no_se_reasigna_a_un_gerente_ni_a_la_misma_ni_una_tarea_cerrada(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)

    with pytest.raises(HTTPException) as error:
        tarea_service.reasignar_tarea(db, tarea.id, mundo.gerente.id, "Prueba", mundo.gerente)
    assert error.value.status_code == 400

    with pytest.raises(HTTPException) as error:
        tarea_service.reasignar_tarea(db, tarea.id, mundo.ana.id, "Prueba", mundo.gerente)
    assert error.value.status_code == 400

    tarea_service.completar_tarea(db, tarea.id, mundo.ana)
    with pytest.raises(HTTPException) as error:
        tarea_service.reasignar_tarea(db, tarea.id, mundo.beto.id, "Prueba", mundo.gerente)
    assert error.value.status_code == 400


def test_una_trabajadora_ajena_no_puede_reasignar_la_tarea_de_otra(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    with pytest.raises(HTTPException) as error:
        tarea_service.reasignar_tarea(db, tarea.id, mundo.beto.id, "Me la llevo", mundo.beto)
    assert error.value.status_code == 403


# --- datos de apoyo para la pantalla de detalle ---


def test_la_tarea_expone_el_medio_de_declaracion_configurado_en_el_cliente(db, mundo):
    con_omega = _crear(db, mundo, mundo.gerente, cliente=mundo.cliente_beto, asignado=mundo.beto)
    sin_configurar = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    assert con_omega.cliente_medio_declaracion == "omega"
    assert sin_configurar.cliente_medio_declaracion is None


def test_la_tarea_expone_el_sistema_de_facturacion_del_cliente(db, mundo):
    """Lo necesita la vista "Avances" de Tareas para mostrarlo junto al checklist."""
    cliente_con_sistema = mundo.cliente("Con sistema", "0999999999001", mundo.ana, sistema_facturacion="Omega")
    con_sistema = _crear(db, mundo, mundo.ana, cliente=cliente_con_sistema)
    sin_configurar = _crear(db, mundo, mundo.gerente, asignado=mundo.ana)
    assert con_sistema.cliente_sistema_facturacion == "Omega"
    assert sin_configurar.cliente_sistema_facturacion is None


def test_los_candidatos_a_reasignar_son_solo_trabajadoras_activas(db, mundo):
    nombres = [u.nombre for u in tarea_service.listar_trabajadores_activos(db)]
    assert set(nombres) == {mundo.ana.nombre, mundo.beto.nombre}  # ni el Gerente ni el Administrador

    mundo.beto.activo = False
    db.commit()
    assert [u.id for u in tarea_service.listar_trabajadores_activos(db)] == [mundo.ana.id]


# --- tareas bancarias: retiro / depósito ---


def test_un_retiro_exige_banco_y_monto(db, mundo, cuentas):
    con = dict(asignado=mundo.ana, tipo="retiro")
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.gerente, monto_operacion=Decimal("100"), **con)
    assert error.value.status_code == 400 and "banco" in error.value.detail

    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.gerente, cuenta_id=cuentas.pichincha.id, **con)
    assert error.value.status_code == 400 and "monto" in error.value.detail

    with pytest.raises(HTTPException) as error:  # la Caja no es un banco
        _crear(db, mundo, mundo.gerente, cuenta_id=cuentas.caja.id, monto_operacion=Decimal("100"), **con)
    assert error.value.status_code == 400

    cuentas.guayaquil.activa = False
    db.commit()
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.gerente, cuenta_id=cuentas.guayaquil.id, monto_operacion=Decimal("100"), **con)
    assert error.value.status_code == 400


def test_un_retiro_con_banco_y_sin_monto_es_bancario_y_no_genera_un_cobro(db, mundo, cuentas):
    tarea = _crear(
        db, mundo, mundo.gerente, asignado=mundo.ana, tipo="retiro",
        cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("250.00"),
    )
    assert tarea.clasificacion == "bancario"
    assert tarea.cuenta_nombre == "Banco Pichincha" and tarea.monto_operacion == Decimal("250.00")
    assert db.query(Pago).filter(Pago.tarea_id == tarea.id).count() == 0  # nadie indicó un cobro por el servicio
    detalle = tarea_service.obtener_historial(db, tarea.id, mundo.gerente)[0].detalle
    assert "retiro de $250.00 en Banco Pichincha" in detalle


def test_un_retiro_puede_cobrar_aparte_por_el_servicio(db, mundo, cuentas):
    """El monto de la operación (plata del cliente) y el cobro por el servicio (ej. $0.50) son cosas distintas."""
    tarea = _crear(
        db, mundo, mundo.gerente, asignado=mundo.ana, tipo="retiro",
        cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("250.00"), monto=Decimal("0.50"),
    )
    assert tarea.monto_operacion == Decimal("250.00")  # la plata del cliente, intacta
    pago = db.query(Pago).filter(Pago.tarea_id == tarea.id).one()
    assert pago.monto == Decimal("0.50")  # el cobro por el servicio, aparte
    # Se la asignó el Gerente: no se autocompleta, así que tampoco se da por cobrado solo.
    assert db.query(MovimientoDinero).filter(MovimientoDinero.pago_id == pago.id).count() == 0


def test_el_cobro_del_servicio_de_un_retiro_propio_entra_solo_a_caja(db, mundo, cuentas):
    """Si ya se cobró al hacer el retiro/depósito (tarea propia, ya completada), no debe quedar pendiente de registrar en Caja."""
    tarea = _crear(
        db, mundo, mundo.ana, tipo="retiro",
        cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("250.00"), monto=Decimal("0.50"),
    )
    pago = db.query(Pago).filter(Pago.tarea_id == tarea.id).one()
    movimiento = db.query(MovimientoDinero).filter(MovimientoDinero.pago_id == pago.id).one()
    assert movimiento.cuenta_id == cuentas.caja.id
    assert movimiento.tipo == "ingreso" and movimiento.concepto == "cobro"
    assert movimiento.monto == Decimal("0.50")
    assert movimiento.responsable_id == mundo.ana.id
    # Sin tarea frecuente, la gerente confirma el cobro; el adjunto es opcional.
    assert pago.estado == "pendiente"


def test_una_tarea_frecuente_sin_comprobante_deja_el_cobro_ya_pagado(db, mundo, cuentas):
    """Una plantilla para trámites chicos (ej. "Retiro" a $0.50) puede saltarse el comprobante por completo."""
    categoria = CategoriaTarea(nombre="Retiro", tipo="retiro", requiere_comprobante=False, requiere_documentos=False)
    db.add(categoria)
    db.commit()
    db.refresh(categoria)

    tarea = _crear(
        db, mundo, mundo.ana, tipo="retiro", categoria_id=categoria.id,
        cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("250.00"), monto=Decimal("0.50"),
    )
    pago = db.query(Pago).filter(Pago.tarea_id == tarea.id).one()
    assert pago.estado == "pagado"
    assert pago.marcado_por_id == mundo.ana.id
    assert tarea.categoria_requiere_documentos is False
    # Sin requiere_confirmar_movimiento=False, el movimiento bancario (el
    # monto de la operación) sigue pidiendo el paso manual de siempre.
    movimientos_operacion = (
        db.query(MovimientoDinero).filter(MovimientoDinero.tarea_id == tarea.id, MovimientoDinero.concepto == "retiro").all()
    )
    assert movimientos_operacion == []


def test_una_tarea_frecuente_sin_confirmar_movimiento_lo_registra_sola(db, mundo, cuentas):
    """El movimiento bancario (el monto de la operación, no el cobro del servicio) también puede quedar automático."""
    categoria = CategoriaTarea(nombre="Retiro exprés", tipo="retiro", requiere_confirmar_movimiento=False)
    db.add(categoria)
    db.commit()
    db.refresh(categoria)

    tarea = _crear(
        db, mundo, mundo.ana, tipo="retiro", categoria_id=categoria.id,
        cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("250.00"),
    )
    egreso = db.query(MovimientoDinero).filter(
        MovimientoDinero.tarea_id == tarea.id, MovimientoDinero.tipo == "egreso"
    ).one()
    ingreso = db.query(MovimientoDinero).filter(
        MovimientoDinero.tarea_id == tarea.id, MovimientoDinero.tipo == "ingreso"
    ).one()
    assert egreso.cuenta_id == cuentas.caja.id and egreso.concepto == "retiro"
    assert ingreso.cuenta_id == cuentas.pichincha.id and ingreso.concepto == "retiro"
    assert egreso.monto == Decimal("250.00") == ingreso.monto
    assert egreso.grupo_transferencia == ingreso.grupo_transferencia


def test_un_deposito_automatico_va_del_banco_a_caja(db, mundo, cuentas):
    categoria = CategoriaTarea(nombre="Depósito exprés", tipo="deposito", requiere_confirmar_movimiento=False)
    db.add(categoria)
    db.commit()
    db.refresh(categoria)

    tarea = _crear(
        db, mundo, mundo.ana, tipo="deposito", categoria_id=categoria.id,
        cuenta_id=cuentas.pichincha.id, monto_operacion=Decimal("100.00"),
    )
    egreso = db.query(MovimientoDinero).filter(MovimientoDinero.tarea_id == tarea.id, MovimientoDinero.tipo == "egreso").one()
    ingreso = db.query(MovimientoDinero).filter(MovimientoDinero.tarea_id == tarea.id, MovimientoDinero.tipo == "ingreso").one()
    assert egreso.cuenta_id == cuentas.pichincha.id  # sale del banco
    assert ingreso.cuenta_id == cuentas.caja.id  # entra a Caja


def test_una_trabajadora_se_crea_su_propio_deposito(db, mundo, cuentas):
    tarea = _crear(db, mundo, mundo.ana, tipo="deposito", cuenta_id=cuentas.guayaquil.id, monto_operacion=Decimal("80"))
    assert tarea.usuario_asignado_id == mundo.ana.id and tarea.clasificacion == "bancario"


def test_el_banco_y_el_monto_de_operacion_no_aplican_a_otros_tipos(db, mundo, cuentas):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo, mundo.gerente, asignado=mundo.ana, tipo="otro", cuenta_id=cuentas.pichincha.id)
    assert error.value.status_code == 400


# --- ficha del cliente: filtrar y identificar por documento ---


def test_las_tareas_se_filtran_por_cliente_y_traen_su_documento(db, mundo):
    de_ana = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, cliente=mundo.cliente_ana)
    _crear(db, mundo, mundo.gerente, asignado=mundo.beto, cliente=mundo.cliente_beto)

    del_cliente = tarea_service.listar_tareas_visibles(db, mundo.gerente, cliente_id=mundo.cliente_ana.id)
    assert [t.id for t in del_cliente] == [de_ana.id]
    assert del_cliente[0].cliente_documento == "0912345678001"
    assert len(tarea_service.listar_tareas_visibles(db, mundo.gerente)) == 2


def test_una_trabajadora_filtra_por_cliente_solo_entre_sus_tareas(db, mundo):
    mia = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, cliente=mundo.cliente_ana)
    _crear(db, mundo, mundo.gerente, asignado=mundo.beto, cliente=mundo.cliente_ana)  # mismo cliente, tarea de Beto
    assert [t.id for t in tarea_service.listar_tareas_visibles(db, mundo.ana, cliente_id=mundo.cliente_ana.id)] == [mia.id]


# --- Calendario SRI: generación automática de tareas (job diario) ---


def _vencimiento(db, cliente, *, dias_desde_hoy, tipo="iva_mensual", periodo_mes=9):
    v = CalendarioVencimientoSRI(
        cliente_id=cliente.id,
        tipo_declaracion=tipo,
        periodo_anio=date.today().year,
        periodo_mes=periodo_mes,
        noveno_digito=5,
        fecha_vencimiento=date.today() + timedelta(days=dias_desde_hoy),
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return v


def test_el_job_crea_sola_la_tarea_para_el_responsable_activo_dentro_del_colchon(db, mundo):
    v = _vencimiento(db, mundo.cliente_ana, dias_desde_hoy=2)

    creadas = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion=5)

    assert len(creadas) == 1
    tarea = creadas[0]
    assert tarea.usuario_asignado_id == mundo.ana.id
    assert tarea.tipo == "declaracion"
    assert tarea.calendario_vencimiento_id == v.id
    assert tarea.asignado_por_id == mundo.gerente.id  # queda a nombre de un gerente, no de nadie
    assert _notificaciones(db, mundo.ana)  # se le avisó igual que si se la asignaran a mano


def test_el_job_no_toca_vencimientos_fuera_del_colchon_de_dias(db, mundo):
    _vencimiento(db, mundo.cliente_ana, dias_desde_hoy=10)

    creadas = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion=5)

    assert creadas == []


def test_el_job_es_idempotente(db, mundo):
    _vencimiento(db, mundo.cliente_ana, dias_desde_hoy=1)

    primera = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion=5)
    segunda = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion=5)

    assert len(primera) == 1
    assert segunda == []  # el vencimiento ya tiene tarea, no se duplica


def test_el_job_no_crea_tarea_para_un_cliente_inactivo(db, mundo):
    inactivo = mundo.cliente("Cliente inactivo", "0911111111001", mundo.ana, activo=False)
    _vencimiento(db, inactivo, dias_desde_hoy=1)

    creadas = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion=5)

    assert creadas == []


def test_el_job_reparte_a_quien_tiene_menos_tareas_abiertas_si_el_responsable_no_esta_activo(db, mundo):
    from app.models.rol import Rol
    from app.models.usuario import Usuario

    rol_trabajador = db.query(Rol).filter(Rol.codigo == "trabajador").one()
    responsable_inactivo = Usuario(
        rol_id=rol_trabajador.id, nombre="Carla de baja", cedula="0000000099",
        email="carla@empresa.test", password_hash="x", activo=False,
        debe_cambiar_password=False,
    )
    db.add(responsable_inactivo)
    db.commit()
    db.refresh(responsable_inactivo)

    cliente = mundo.cliente("Cliente de Carla", "0922222222001", responsable_inactivo)
    v = _vencimiento(db, cliente, dias_desde_hoy=1)

    # Beto ya tiene una tarea abierta; Ana no tiene ninguna — debe tocarle a Ana.
    _crear(db, mundo, mundo.gerente, asignado=mundo.beto, tipo="otro")

    creadas = tarea_service.generar_tareas_automaticas_de_vencimientos(db, dias_anticipacion=5)

    assert len(creadas) == 1
    assert creadas[0].usuario_asignado_id == mundo.ana.id
    assert creadas[0].calendario_vencimiento_id == v.id


# --- grupo_declaracion: a cuál de las 3 hojas del Excel (EMPRESAS/MENSUAL/SEMESTRAL) cae ---


def test_grupo_declaracion_none_si_no_es_una_declaracion(db, mundo):
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, tipo="otro")
    assert tarea.grupo_declaracion is None


def test_grupo_declaracion_empresas_para_una_sociedad_creada_a_mano(db, mundo):
    sociedad = mundo.cliente("Constructora X", "0933333333001", mundo.ana, tipo_contribuyente="sociedad", regimen_tributario="general")
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, cliente=sociedad, tipo="declaracion")
    assert tarea.grupo_declaracion == "empresas"


def test_grupo_declaracion_mensual_para_persona_natural_creada_a_mano(db, mundo):
    natural = mundo.cliente("Juan Pérez", "0944444444001", mundo.ana, tipo_contribuyente="persona_natural", regimen_tributario="general")
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, cliente=natural, tipo="declaracion")
    assert tarea.grupo_declaracion == "mensual"


def test_grupo_declaracion_semestral_para_rimpe_emprendedor_creada_a_mano(db, mundo):
    rimpe = mundo.cliente("Tienda Chica", "0955555555001", mundo.ana, regimen_tributario="rimpe_emprendedor")
    tarea = _crear(db, mundo, mundo.gerente, asignado=mundo.ana, cliente=rimpe, tipo="declaracion")
    assert tarea.grupo_declaracion == "semestral"


def test_grupo_declaracion_viene_del_vencimiento_cuando_nace_del_calendario(db, mundo):
    sociedad = mundo.cliente("Constructora Y", "0966666666001", mundo.ana, tipo_contribuyente="sociedad", regimen_tributario="general")
    v_mensual = _vencimiento(db, sociedad, dias_desde_hoy=1, tipo="iva_mensual")
    tarea_mensual = tarea_service.crear_tarea_desde_vencimiento(db, v_mensual.id, mundo.gerente, mundo.ana.id)
    assert tarea_mensual.grupo_declaracion == "empresas"

    v_semestral = _vencimiento(db, sociedad, dias_desde_hoy=2, tipo="iva_semestral")
    tarea_semestral = tarea_service.crear_tarea_desde_vencimiento(db, v_semestral.id, mundo.gerente, mundo.ana.id)
    assert tarea_semestral.grupo_declaracion == "semestral"

    v_renta = _vencimiento(db, sociedad, dias_desde_hoy=3, tipo="renta_anual", periodo_mes=None)
    tarea_renta = tarea_service.crear_tarea_desde_vencimiento(db, v_renta.id, mundo.gerente, mundo.ana.id)
    assert tarea_renta.grupo_declaracion == "otras"
