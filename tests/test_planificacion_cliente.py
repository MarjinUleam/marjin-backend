from datetime import date

import pytest
from fastapi import HTTPException

from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.cliente import Cliente
from app.schemas.cliente import ClienteCrear, ClienteEditar, ClienteRespuesta
from app.services import calendario_service, cliente_service, tarea_service


@pytest.mark.parametrize("noveno,dia", [(1, 10), (2, 12), (3, 14), (4, 16), (5, 18),
                                        (6, 20), (7, 22), (8, 24), (9, 26), (0, 28)])
def test_referencia_de_planificacion_usa_el_noveno_del_ruc(noveno, dia):
    cliente = Cliente(ruc_cedula=f"09123456{noveno}0001")
    assert cliente.noveno_digito == noveno
    assert cliente.dia_vencimiento_referencia == dia


@pytest.mark.parametrize("documento", ["0912345678", "", None, "091234567800X"])
def test_sin_ruc_valido_no_hay_referencia_de_planificacion(documento):
    cliente = Cliente(ruc_cedula=documento)
    assert cliente.noveno_digito is None
    assert cliente.dia_vencimiento_referencia is None


def test_ficha_incluye_referencia_del_ruc_y_dia_personalizado(db, mundo):
    cliente = cliente_service.editar_cliente(db, mundo.cliente_ana.id, ClienteEditar(dia_atencion=5), mundo.gerente)
    respuesta = ClienteRespuesta.model_validate(cliente)
    assert (respuesta.noveno_digito, respuesta.dia_vencimiento_referencia, respuesta.dia_atencion) == (7, 22, 5)


def test_al_crear_no_se_acepta_un_dia_posterior_al_corte(db, mundo):
    with pytest.raises(HTTPException) as error:
        cliente_service.crear_cliente(db, ClienteCrear(nombre_cliente="Cliente anticipado",
            ruc_cedula="0912345618001", regimen_tributario="por_confirmar", dia_atencion=11), mundo.gerente)
    assert error.value.status_code == 400
    assert "1 y 10" in error.value.detail
    assert db.query(Cliente).filter_by(ruc_cedula="0912345618001").first() is None


@pytest.mark.parametrize("dia", [1, 22, None])
def test_se_guarda_el_dia_anticipado_o_se_restaura_segun_ruc(db, mundo, dia):
    cliente = cliente_service.editar_cliente(db, mundo.cliente_ana.id, ClienteEditar(dia_atencion=dia), mundo.gerente)
    assert cliente.dia_atencion == dia


def test_un_dia_explicito_fuera_del_corte_no_modifica_el_cliente(db, mundo):
    cliente = mundo.cliente_ana
    with pytest.raises(HTTPException) as error:
        cliente_service.editar_cliente(db, cliente.id, ClienteEditar(dia_atencion=23, telefono="052345678"), mundo.gerente)
    assert error.value.status_code == 400
    assert cliente.dia_atencion is None and cliente.telefono is None


def test_un_dia_historico_no_impide_editar_otros_campos(db, mundo):
    cliente = mundo.cliente_ana
    cliente.dia_atencion = 28
    db.commit()
    cliente_service.editar_cliente(db, cliente.id, ClienteEditar(telefono="052345678"), mundo.gerente)
    assert cliente.dia_atencion == 28 and cliente.telefono == "052345678"


def test_el_dia_se_valida_con_el_ruc_nuevo_si_se_editan_juntos(db, mundo):
    with pytest.raises(HTTPException) as error:
        cliente_service.editar_cliente(db, mundo.cliente_ana.id,
            ClienteEditar(ruc_cedula="0912345618001", dia_atencion=15), mundo.gerente)
    assert error.value.status_code == 400
    assert mundo.cliente_ana.ruc_cedula == "0912345678001"


def test_planificar_el_cliente_no_cambia_su_vencimiento_ni_su_tarea(db, mundo):
    vencimiento = CalendarioVencimientoSRI(cliente_id=mundo.cliente_ana.id, tipo_declaracion="iva_mensual",
        periodo_anio=2026, periodo_mes=9, noveno_digito=7, fecha_vencimiento=date(2026, 10, 22))
    db.add(vencimiento)
    db.commit()
    tarea = tarea_service.crear_tarea_desde_vencimiento(db, vencimiento.id, mundo.gerente)
    cliente_service.editar_cliente(db, mundo.cliente_ana.id, ClienteEditar(dia_atencion=5), mundo.gerente)
    assert vencimiento.fecha_atencion == date(2026, 10, 5)
    assert vencimiento.fecha_vencimiento == tarea.fecha_vencimiento == date(2026, 10, 22)
    assert calendario_service.listar_vencimientos(db, mundo.gerente,
        desde=date(2026, 10, 5), hasta=date(2026, 10, 5)) == [vencimiento]


def test_el_job_recupera_atencion_pasada_sin_crear_tareas_historicas(db, mundo, monkeypatch):
    class Fecha(date):
        @classmethod
        def today(cls):
            return cls(2026, 10, 12)

    monkeypatch.setattr(tarea_service, "date", Fecha)
    cliente = mundo.cliente_ana
    cliente.dia_atencion = 5
    vigente = CalendarioVencimientoSRI(cliente_id=cliente.id, tipo_declaracion="iva_mensual",
        periodo_anio=2026, periodo_mes=9, noveno_digito=7, fecha_vencimiento=date(2026, 10, 22))
    historico = CalendarioVencimientoSRI(cliente_id=cliente.id, tipo_declaracion="iva_mensual",
        periodo_anio=2026, periodo_mes=8, noveno_digito=7, fecha_vencimiento=date(2026, 9, 22))
    futuro = CalendarioVencimientoSRI(cliente_id=cliente.id, tipo_declaracion="iva_mensual",
        periodo_anio=2026, periodo_mes=10, noveno_digito=7, fecha_vencimiento=date(2026, 11, 22))
    db.add_all([vigente, historico, futuro])
    db.commit()

    creadas = tarea_service.generar_tareas_automaticas_de_vencimientos(db, 5)
    assert len(creadas) == 1
    assert creadas[0].calendario_vencimiento_id == vigente.id
    assert creadas[0].fecha_vencimiento == vigente.fecha_vencimiento
    assert tarea_service.generar_tareas_automaticas_de_vencimientos(db, 5) == []
