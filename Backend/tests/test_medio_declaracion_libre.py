from pathlib import Path
from runpy import run_path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from pydantic import ValidationError
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, inspect, select

from app.models.cliente import Cliente
from app.models.tarea import Tarea
from app.schemas.cliente import ClienteCrear, ClienteEditar, ClienteRespuesta
from app.schemas.tarea import TareaCrear, TareaDeclarar, TareaRespuesta
from app.services import cliente_service, tarea_service


@pytest.mark.parametrize("esquema,extras", [
    (ClienteCrear, {"nombre_cliente": "Cliente", "ruc_cedula": "0999999999001"}),
    (ClienteEditar, {}),
    (TareaDeclarar, {}),
])
def test_medio_libre_opcional_y_longitud(esquema, extras):
    for entrada, esperado in [(None, None), ("  \n ", None),
                              ("  Portal propio de la oficina  ", "Portal propio de la oficina"),
                              ("sri", "sri"), ("omega", "omega"), ("otro", "otro"),
                              ("a" * 150, "a" * 150)]:
        assert esquema(**extras, medio_declaracion=entrada).medio_declaracion == esperado
    with pytest.raises(ValidationError):
        esquema(**extras, medio_declaracion="a" * 151)


def test_cliente_guarda_medio_largo_y_permite_dejarlo_vacio(db, mundo):
    medio = "Portal de declaraciones del cliente desde su sistema contable"
    cliente = cliente_service.crear_cliente(db, ClienteCrear(
        nombre_cliente="Cliente con medio propio", ruc_cedula="0999999999001",
        regimen_tributario="por_confirmar", medio_declaracion=f"  {medio}  ",
    ), mundo.gerente)
    db.refresh(cliente)
    assert ClienteRespuesta.model_validate(cliente).medio_declaracion == medio

    cliente = cliente_service.editar_cliente(db, cliente.id,
        ClienteEditar(medio_declaracion="  "), mundo.gerente)
    db.refresh(cliente)
    assert cliente.medio_declaracion is None


def test_declaracion_conserva_medio_libre_del_cliente_y_admite_otro(db, mundo):
    medio_cliente = "Portal propio de declaraciones del cliente"
    cliente_service.editar_cliente(db, mundo.cliente_ana.id,
        ClienteEditar(medio_declaracion=medio_cliente), mundo.gerente)
    tarea = tarea_service.crear_tarea(db, TareaCrear(
        titulo="Declaración del mes", cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, tipo="declaracion",
    ), mundo.gerente)
    assert TareaRespuesta.model_validate(tarea).cliente_medio_declaracion == medio_cliente
    tarea = tarea_service.declarar_tarea(db, tarea.id, mundo.gerente, None)
    assert TareaRespuesta.model_validate(tarea).medio_declaracion == medio_cliente

    otra = tarea_service.crear_tarea(db, TareaCrear(
        titulo="Otra declaración", cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, tipo="declaracion",
    ), mundo.gerente)
    datos = TareaDeclarar(medio_declaracion="  Otro portal elegido al declarar  ")
    otra = tarea_service.declarar_tarea(db, otra.id, mundo.gerente, datos.medio_declaracion)
    assert otra.medio_declaracion == "Otro portal elegido al declarar"
    assert any("Otro portal elegido al declarar" in h.detalle
               for h in tarea_service.obtener_historial(db, otra.id, mundo.gerente))


def test_migracion_amplia_ambos_campos_sin_perder_valores():
    motor = create_engine("sqlite://")
    metadata = MetaData()
    tablas = [Table(nombre, metadata, Column("id", Integer, primary_key=True),
                    Column("medio_declaracion", String(20)))
              for nombre in ("clientes", "tareas")]
    metadata.create_all(motor)
    migracion = run_path(str(Path(__file__).resolve().parents[1]
                            / "alembic/versions/e52026fb0345_medio_declaracion_libre.py"))
    with motor.begin() as conexion:
        for tabla in tablas:
            conexion.execute(tabla.insert(), [{"id": i + 1, "medio_declaracion": medio}
                                             for i, medio in enumerate([None, "sri", "omega", "otro"])])
        with Operations.context(MigrationContext.configure(conexion)):
            migracion["upgrade"]()
        for tabla in tablas:
            columnas = {c["name"]: c for c in inspect(conexion).get_columns(tabla.name)}
            assert columnas["medio_declaracion"]["type"].length == 150
            assert conexion.execute(select(tabla.c.medio_declaracion).order_by(tabla.c.id)).scalars().all() == [None, "sri", "omega", "otro"]
    assert Cliente.__table__.c.medio_declaracion.type.length == 150
    assert Tarea.__table__.c.medio_declaracion.type.length == 150
    motor.dispose()
