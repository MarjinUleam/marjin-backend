from datetime import date

import pytest
from sqlalchemy import event

from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.tarea import Tarea
from app.schemas.calendario import VencimientoRespuesta
from app.services.calendario_service import listar_vencimientos


def test_listado_serializa_relaciones_sin_consultas_por_fila(db, mundo):
    for cliente in (mundo.cliente_ana, mundo.cliente_beto):
        for mes in (1, 2, 3):
            vencimiento = CalendarioVencimientoSRI(
                cliente_id=cliente.id, tipo_declaracion="iva_mensual",
                periodo_anio=2026, periodo_mes=mes, noveno_digito=7,
                fecha_vencimiento=date(2026, mes, 20),
            )
            db.add(vencimiento)
            db.flush()
            if mes == 1:
                db.add(Tarea(
                    titulo="Declaracion", cliente_id=cliente.id,
                    usuario_asignado_id=cliente.usuario_responsable_id,
                    asignado_por_id=mundo.gerente.id,
                    calendario_vencimiento_id=vencimiento.id,
                    estado="completada" if cliente.id == mundo.cliente_ana.id else "en_proceso",
                ))
    db.commit()
    # Cargar permisos antes de medir, vaciar las relaciones de la identidad ORM.
    assert mundo.gerente.rol.codigo == "gerente"
    assert mundo.ana.rol.codigo == "trabajador"
    gerente, ana = mundo.gerente, mundo.ana
    cliente_ana_id = mundo.cliente_ana.id
    db.expunge_all()
    consultas = []
    def contar(*args):
        consultas.append(args[2])
    event.listen(db.bind, "before_cursor_execute", contar)
    try:
        filas = [VencimientoRespuesta.model_validate(v) for v in listar_vencimientos(db, gerente)]
        assert len(filas) == 6
        assert sum(f.tarea_id is not None for f in filas) == 2
        assert {f.tarea_estado for f in filas if f.tarea_id} == {"completada", "en_proceso"}
        assert all(f.tarea_estado is None for f in filas if not f.tarea_id)
        assert all(f.cliente_nombre for f in filas)
        assert len(consultas) == 1
        consultas.clear()
        propias = listar_vencimientos(db, ana)
        assert len(propias) == 6
        assert {v.cliente_id for v in propias} == {f.cliente_id for f in filas}
        assert len(consultas) == 1
    finally:
        event.remove(db.bind, "before_cursor_execute", contar)


@pytest.mark.parametrize("estado", ["pendiente", "en_proceso", "requisitos_listos", "completada", "cancelada"])
def test_calendario_refleja_estado_actual_de_la_tarea_para_todo_el_equipo(db, mundo, estado):
    vencimiento = CalendarioVencimientoSRI(
        cliente_id=mundo.cliente_ana.id, tipo_declaracion="iva_mensual",
        periodo_anio=2026, periodo_mes=10, noveno_digito=7,
        fecha_vencimiento=date(2026, 11, 22),
    )
    db.add(vencimiento)
    db.flush()
    tarea = Tarea(titulo="Declaracion de prueba", tipo="declaracion", cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id,
        calendario_vencimiento_id=vencimiento.id, estado="pendiente")
    db.add(tarea)
    db.commit()
    tarea.estado = estado
    db.commit()
    for usuario in (mundo.gerente, mundo.ana, mundo.beto):
        filas = listar_vencimientos(db, usuario, cliente_id=mundo.cliente_ana.id)
        respuesta = VencimientoRespuesta.model_validate(filas[0])
        assert respuesta.tarea_id == tarea.id
        assert respuesta.tarea_estado == estado
    assert listar_vencimientos(db, mundo.admin) == []
