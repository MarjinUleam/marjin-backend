from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.avance import AvanceMensual, HistorialAvance
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.comentario_tarea import ComentarioTarea
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.movimiento_dinero import MovimientoDinero
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.schemas.avance import ColaboradoresActualizar, PasoActualizar
from app.schemas.dinero import MovimientoCrear, ReciboCrear
from app.schemas.tarea import TareaChecklist, TareaCrear, TareaRespuesta
from app.services import avance_service as avances, cliente_service, dinero_service, documento_service, pago_service, tarea_service


def crear_declaracion(db, mundo, tipo=None, cliente=None):
    cliente = cliente or mundo.cliente_ana
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Declaración compartida", tipo="declaracion",
        cliente_id=cliente.id), mundo.gerente)
    if tipo:
        vencimiento = CalendarioVencimientoSRI(cliente_id=cliente.id, tipo_declaracion=tipo,
            periodo_anio=2026, periodo_mes=None if tipo == "renta_anual" else 12 if tipo == "iva_semestral" else 8,
            noveno_digito=7, fecha_vencimiento=date(2026, 12, 20))
        db.add(vencimiento); db.flush()
        tarea.calendario_vencimiento_id = vencimiento.id
        db.commit()
    return tarea


@pytest.mark.parametrize("tipo", [None, "renta_anual", "iva_mensual", "iva_semestral"])
def test_todas_las_declaraciones_se_preparan_sin_colaboradores(db, mundo, tipo):
    tarea = crear_declaracion(db, mundo, tipo)
    assert not tarea.aportantes  # Crear/asignar aún no es preparar.
    assert tarea.id in [t.id for t in tarea_service.listar_tareas_visibles(db, mundo.beto)]
    actual = tarea_service.actualizar_checklist_declaracion(db, tarea.id,
        TareaChecklist(paso_compras_subidas="Continúo con las compras pendientes"), mundo.beto)
    assert actual.usuario_asignado_id == mundo.ana.id
    assert [p["id"] for p in actual.aportantes] == [mundo.beto.id]
    historial = tarea_service.obtener_historial(db, tarea.id, mundo.ana)
    assert historial[-1].usuario_id == mundo.beto.id
    assert "Continúo con las compras pendientes" in historial[-1].detalle
    assert not actual.declarado


@pytest.mark.parametrize("tipo", ["retiro", "deposito", "otro"])
def test_compartir_declaraciones_no_comparte_tareas_bancarias_ni_otros(db, mundo, tipo):
    tarea = Tarea(titulo="Trabajo privado", tipo=tipo, cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id)
    db.add(tarea); db.commit()
    assert tarea.id not in [t.id for t in tarea_service.listar_tareas_visibles(db, mundo.beto)]
    with pytest.raises(HTTPException) as error:
        tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.beto)
    assert error.value.status_code == 403


def test_lectura_y_colaboradores_no_cuentan_como_aporte_y_no_se_pierden_autoras(db, mundo):
    id_cliente = mundo.cliente_ana.id
    fila = avances.colaboradores(db, mundo.gerente, id_cliente, 2026, 8,
        ColaboradoresActualizar(usuario_ids=[mundo.beto.id], version=0))
    assert fila.aportantes == []
    assert avances.obtener(db, mundo.beto, id_cliente, 2026, 8).aportantes == []
    for persona, observacion in ((mundo.ana, "Descargué los XML"), (mundo.beto, "Revisé los XML recibidos")):
        fila = avances.actualizar(db, persona, id_cliente, 2026, 8, PasoActualizar(
            paso="facturas", estado="completado", observacion=observacion, version=fila.version))
    assert {p.id for p in fila.aportantes} == {mundo.ana.id, mundo.beto.id}
    assert fila.pasos["facturas"].usuario_id == mundo.beto.id
    assert avances.obtener(db, mundo.beto, id_cliente, 2026, 9).aportantes == []
    eventos = avances.historial(db, mundo.beto, id_cliente, 2026, 8)
    assert {h.usuario_id for h in eventos if h.accion == "paso"} == {mundo.ana.id, mundo.beto.id}


def test_aportes_de_avances_documentos_y_comentarios_se_agregan_por_periodo(db, mundo):
    tarea = crear_declaracion(db, mundo, "iva_mensual")
    avances.actualizar(db, mundo.beto, mundo.cliente_ana.id, 2026, 8,
        PasoActualizar(paso="facturas", estado="completado", observacion="XML comprobados", version=0))
    db.add(ComentarioTarea(tarea_id=tarea.id, usuario_id=mundo.ana.id, comentario="Completo el soporte"))
    db.add(DocumentoAdjunto(tarea_id=tarea.id, usuario_id=mundo.gerente.id,
        archivo_url="/uploads/documentos/solo-prueba.pdf", nombre_original="Soporte.pdf"))
    db.commit()
    dto = TareaRespuesta.model_validate(tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.beto))
    assert {p.id for p in dto.aportantes} == {mundo.ana.id, mundo.beto.id, mundo.gerente.id}
    fila = avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    assert {p.id for p in fila.aportantes} == {p.id for p in dto.aportantes}
    assert avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 7).aportantes == []


def test_dinero_y_ficha_privada_siguen_restringidos_aun_con_preparacion_compartida(db, mundo, cuentas):
    tarea = crear_declaracion(db, mundo)
    pago = Pago(tarea_id=tarea.id, monto=Decimal("25"), estado="pendiente")
    db.add(pago); db.commit()
    assert tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.beto).id == tarea.id
    acciones = [
        lambda: pago_service.obtener_pago_de_tarea(db, tarea.id, mundo.beto),
        lambda: pago_service.crear_pago_para_tarea(db, tarea.id, Decimal("50"), mundo.beto),
        lambda: pago_service.subir_comprobante(db, pago.id, "/uploads/comprobantes/prueba.pdf", mundo.beto),
        lambda: pago_service.marcar_pago(db, pago.id, "pendiente", mundo.beto),
        lambda: pago_service.registrar_recibo(db, pago.id, ReciboCrear(cuenta_id=cuentas.caja.id, monto=1), mundo.beto),
        lambda: dinero_service.registrar_movimiento(db, MovimientoCrear(cuenta_id=cuentas.caja.id,
            tipo="ingreso", concepto="cobro", monto=1, tarea_id=tarea.id), mundo.beto),
        lambda: dinero_service.registrar_movimiento(db, MovimientoCrear(cuenta_id=cuentas.caja.id,
            tipo="ingreso", concepto="cobro", monto=1, pago_id=pago.id), mundo.beto),
        lambda: cliente_service.obtener_cliente_o_404(db, mundo.cliente_ana.id, mundo.beto),
    ]
    for accion in acciones:
        with pytest.raises(HTTPException) as error:
            accion()
        assert error.value.status_code == 403
    assert db.query(MovimientoDinero).count() == 0
    assert pago.monto == Decimal("25")
    assert pago_service.listar_pagos_visibles(db, mundo.beto) == []
    assert pago_service.obtener_pago_de_tarea(db, tarea.id, mundo.ana).id == pago.id


def test_aportantes_semestrales_no_se_atribuyen_a_otros_meses(db, mundo):
    tarea = crear_declaracion(db, mundo, "iva_semestral")
    avances.actualizar(db, mundo.beto, mundo.cliente_ana.id, 2026, 7,
        PasoActualizar(paso="facturas", estado="completado", version=0))
    actual = tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.ana)
    assert [p["id"] for p in actual.aportantes] == [mundo.beto.id]
    assert [p.id for p in avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 7).aportantes] == [mundo.beto.id]
    assert avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 8).aportantes == []
    assert avances.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 1).aportantes == []


def test_retirar_un_adjunto_no_borra_su_autoria_del_historial(db, mundo, monkeypatch):
    tarea = crear_declaracion(db, mundo)
    eliminados = []
    monkeypatch.setattr(documento_service, "eliminar_archivo", eliminados.append)
    documento = documento_service.subir_documento(db, tarea.id, "/archivo-aislado-sin-escritura.pdf", "Soporte.pdf", mundo.beto)
    with pytest.raises(HTTPException) as error:
        documento_service.eliminar_documento(db, tarea.id, documento.id, mundo.ana)
    assert error.value.status_code == 403
    documento_service.eliminar_documento(db, tarea.id, documento.id, mundo.beto)
    assert eliminados == ["/archivo-aislado-sin-escritura.pdf"]
    actual = tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.ana)
    assert [p["id"] for p in actual.aportantes] == [mundo.beto.id]
    eventos = [h for h in tarea_service.obtener_historial(db, tarea.id, mundo.ana) if h.accion == "documento"]
    assert len(eventos) == 2 and all(h.usuario_id == mundo.beto.id for h in eventos)
    assert "adjuntado" in eventos[0].detalle and "eliminado" in eventos[1].detalle


def test_el_administrador_no_entra_ni_a_tareas_historicamente_asignadas(db, mundo):
    tarea = crear_declaracion(db, mundo)
    tarea.usuario_asignado_id = mundo.admin.id
    db.commit()
    assert tarea_service.listar_tareas_visibles(db, mundo.admin) == []
    for obtener in (tarea_service.obtener_tarea_o_404, tarea_service.obtener_tarea_financiera_o_404):
        with pytest.raises(HTTPException) as error:
            obtener(db, tarea.id, mundo.admin)
        assert error.value.status_code == 403


def test_referencia_inactiva_no_impide_crear_desde_api_ni_calendario(db, mundo):
    mundo.ana.activo = False; db.commit()
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Declaración", tipo="declaracion",
        cliente_id=mundo.cliente_ana.id), mundo.beto)
    assert tarea.usuario_asignado_id == mundo.beto.id
    vencimiento = CalendarioVencimientoSRI(cliente_id=mundo.cliente_ana.id, tipo_declaracion="renta_anual",
        periodo_anio=2026, noveno_digito=7, fecha_vencimiento=date(2027, 3, 22))
    db.add(vencimiento); db.commit()
    creada = tarea_service.crear_tarea_desde_vencimiento(db, vencimiento.id, mundo.beto)
    assert creada.usuario_asignado_id == mundo.beto.id
    assert tarea_service.crear_tarea_desde_vencimiento(db, vencimiento.id, mundo.gerente).id == creada.id


def test_gerente_puede_preparar_sin_trabajadoras_activas(db, mundo):
    mundo.ana.activo = mundo.beto.activo = False; db.commit()
    tarea = crear_declaracion(db, mundo)
    assert tarea.usuario_asignado_id == mundo.gerente.id


def test_presentacion_y_eliminacion_siguen_protegidas(db, mundo):
    tarea = crear_declaracion(db, mundo)
    with pytest.raises(HTTPException) as error:
        tarea_service.declarar_tarea(db, tarea.id, mundo.beto, None)
    assert error.value.status_code == 403
    tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None)
    for accion in (
        lambda: tarea_service.actualizar_checklist_declaracion(db, tarea.id,
            TareaChecklist(paso_compras_subidas="Cambio posterior"), mundo.beto),
        lambda: tarea_service.eliminar_tarea(db, tarea.id, mundo.gerente),
    ):
        with pytest.raises(HTTPException) as error:
            accion()
        assert error.value.status_code == 409
    assert tarea_service.obtener_tarea_o_404(db, tarea.id, mundo.beto).declarado


def test_opciones_de_clientes_compartidas_son_minimas_y_no_dan_ficha(db, mundo):
    inactivo = mundo.cliente("Inactivo", "0999999999001", mundo.ana, activo=False)
    sesion = [mundo.beto]
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: sesion[0]
    try:
        with TestClient(app) as cliente:
            ruta = "/api/v1/tareas/opciones/clientes-declaraciones"
            respuesta = cliente.get(ruta)
            assert respuesta.status_code == 200
            opciones = respuesta.json()
            assert {c["id"] for c in opciones} == {mundo.cliente_ana.id, mundo.cliente_beto.id}
            assert all(set(c) == {"id", "nombre_cliente", "ruc_cedula"} for c in opciones)
            assert inactivo.id not in {c["id"] for c in opciones}
            assert cliente.get(f"/api/v1/clientes/{mundo.cliente_ana.id}").status_code == 403
            sesion[0] = mundo.gerente
            assert cliente.get(ruta).status_code == 200
            sesion[0] = mundo.admin
            assert cliente.get(ruta).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_api_calendario_inicia_renta_compartida_sin_elegir_trabajadora(db, mundo):
    vencimiento = CalendarioVencimientoSRI(cliente_id=mundo.cliente_ana.id, tipo_declaracion="renta_anual",
        periodo_anio=2026, noveno_digito=7, fecha_vencimiento=date(2027, 3, 22))
    db.add(vencimiento); db.commit()
    sesion = [mundo.beto]
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: sesion[0]
    try:
        with TestClient(app) as cliente:
            ruta = f"/api/v1/vencimientos/{vencimiento.id}/crear-tarea"
            creada = cliente.post(ruta, json={})
            assert creada.status_code == 201, creada.text
            assert creada.json()["tipo_declaracion_sri"] == "renta_anual"
            assert creada.json()["usuario_asignado_id"] == mundo.ana.id
            assert creada.json()["aportantes"] == []
            sesion[0] = mundo.admin
            assert cliente.post(ruta, json={}).status_code == 403
            sesion[0] = mundo.gerente
            assert cliente.post(ruta, json={}).json()["id"] == creada.json()["id"]
            assert db.query(Tarea).count() == 1
    finally:
        app.dependency_overrides.clear()


def test_listado_de_tareas_carga_aportantes_por_lote(db, mundo):
    for indice in range(6):
        tarea = crear_declaracion(db, mundo)
        db.add(ComentarioTarea(tarea_id=tarea.id, usuario_id=mundo.beto.id, comentario=f"Soporte {indice}"))
    db.commit()
    usuario = mundo.beto
    assert usuario.rol.codigo == "trabajador"
    db.expunge_all()
    consultas = []
    def contar(*args):
        consultas.append(args[2])
    event.listen(db.bind, "before_cursor_execute", contar)
    try:
        filas = [TareaRespuesta.model_validate(t) for t in tarea_service.listar_tareas_visibles(db, usuario)]
        assert len(filas) == 6
        assert all([p.id for p in f.aportantes] == [usuario.id] for f in filas)
        assert len(consultas) == 2
    finally:
        event.remove(db.bind, "before_cursor_execute", contar)
