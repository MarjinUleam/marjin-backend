import pytest
from fastapi import HTTPException

from app.schemas.cliente import ClienteCrear, ClienteEditar
from app.services import cliente_service


def _crear(db, actor, **extra):
    datos = ClienteCrear(
        nombre_cliente=extra.pop("nombre_cliente", "Cliente de prueba"),
        ruc_cedula=extra.pop("ruc_cedula", "0999999999001"),
        **extra,
    )
    return cliente_service.crear_cliente(db, datos, actor)


def test_el_gerente_crea_un_cliente_y_queda_como_responsable(db, mundo):
    cliente = _crear(db, mundo.gerente)
    assert cliente.usuario_responsable_id == mundo.gerente.id
    assert cliente.creado_por_id == mundo.gerente.id


def test_una_trabajadora_crea_su_propio_cliente(db, mundo):
    """Las trabajadoras añaden sus propios clientes, igual que en el Excel de la oficina."""
    cliente = _crear(db, mundo.ana, nombre_cliente="Cliente nuevo de Ana", ruc_cedula="0998888888001")
    assert cliente.usuario_responsable_id == mundo.ana.id
    assert cliente.creado_por_id == mundo.ana.id


def test_el_administrador_no_crea_clientes(db, mundo):
    with pytest.raises(HTTPException) as error:
        _crear(db, mundo.admin)
    assert error.value.status_code == 403


def test_una_trabajadora_edita_su_propio_cliente(db, mundo):
    editado = cliente_service.editar_cliente(db, mundo.cliente_ana.id, ClienteEditar(telefono="0999111222"), mundo.ana)
    assert editado.telefono == "0999111222"


def test_una_trabajadora_no_edita_el_cliente_de_otra(db, mundo):
    with pytest.raises(HTTPException) as error:
        cliente_service.editar_cliente(db, mundo.cliente_beto.id, ClienteEditar(telefono="0999111222"), mundo.ana)
    assert error.value.status_code == 403


def test_el_gerente_edita_cualquier_cliente(db, mundo):
    editado = cliente_service.editar_cliente(db, mundo.cliente_ana.id, ClienteEditar(telefono="0999111222"), mundo.gerente)
    assert editado.telefono == "0999111222"


def test_el_gerente_ve_todos_los_clientes_y_una_trabajadora_solo_los_suyos(db, mundo):
    todos = cliente_service.listar_clientes_visibles(db, mundo.gerente)
    de_ana = cliente_service.listar_clientes_visibles(db, mundo.ana)

    assert {c.id for c in todos} >= {mundo.cliente_ana.id, mundo.cliente_beto.id}
    assert [c.id for c in de_ana] == [mundo.cliente_ana.id]
