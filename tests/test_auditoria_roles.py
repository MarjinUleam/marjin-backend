"""Regresiones HTTP de roles; almacenamiento sustituido y SQLite en memoria."""
from contextlib import contextmanager
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api import routes_documentos, routes_pagos
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.historial_tarea import HistorialTarea
from app.models.pago import ComprobantePago, Pago
from app.schemas.tarea import TareaCrear
from app.services import documento_service, tarea_service


@contextmanager
def cliente_api(db, actor):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: actor[0]
    try:
        with TestClient(app) as cliente:
            yield cliente
    finally:
        app.dependency_overrides.clear()


def declaracion(db, mundo):
    return tarea_service.crear_tarea(db, TareaCrear(titulo="IVA de auditoría", tipo="declaracion",
        cliente_id=mundo.cliente_ana.id), mundo.gerente)


@pytest.mark.parametrize("rol,existente,estado,escribe", [
    ("ana", True, 201, True),
    ("gerente", True, 201, True),
    ("beto", True, 403, False),
    ("admin", True, 403, False),
    ("ana", False, 404, False),
])
def test_subir_comprobante_valida_permiso_y_existencia_antes_del_archivo(db, mundo, monkeypatch, rol, existente, estado, escribe):
    tarea = declaracion(db, mundo)
    pago = Pago(tarea_id=tarea.id, monto=Decimal("20"), estado="pendiente")
    db.add(pago); db.commit()
    escritos = []
    def guardar(archivo, **opciones):
        escritos.append((archivo.filename, opciones["subcarpeta"]))
        return "/uploads/comprobantes/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.pdf"
    monkeypatch.setattr(routes_pagos, "guardar_archivo", guardar)
    with cliente_api(db, [getattr(mundo, rol)]) as cliente:
        respuesta = cliente.post(f"/api/v1/pagos/{pago.id if existente else 999999}/comprobantes",
            files={"archivo": ("recibo.pdf", b"documento-aislado-de-prueba", "application/pdf")})
    assert respuesta.status_code == estado
    assert bool(escritos) is escribe, "Una petición rechazada no debe escribir un archivo huérfano."
    assert db.query(ComprobantePago).count() == int(escribe)


def test_http_documentos_compartidos_conservan_autora_y_borrado_por_duena_o_gerente(db, mundo, monkeypatch):
    tarea = declaracion(db, mundo)
    escritos, eliminados = [], []
    def guardar(archivo, **opciones):
        escritos.append((archivo.filename, opciones["subcarpeta"]))
        return "/uploads/documentos/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf"
    monkeypatch.setattr(routes_documentos, "guardar_archivo", guardar)
    monkeypatch.setattr(documento_service, "eliminar_archivo", eliminados.append)
    actor = [mundo.beto]
    with cliente_api(db, actor) as cliente:
        ruta = f"/api/v1/tareas/{tarea.id}"
        subida = cliente.post(ruta + "/documentos", files={"archivo": ("compras.pdf", b"soporte-aislado", "application/pdf")})
        assert subida.status_code == 201
        documento_id = subida.json()["id"]
        assert subida.json()["usuario_id"] == mundo.beto.id
        assert {p["id"] for p in cliente.get(ruta).json()["aportantes"]} == {mundo.beto.id}
        actor[0] = mundo.ana
        assert cliente.get(ruta + "/documentos").status_code == 200
        assert cliente.delete(ruta + f"/documentos/{documento_id}").status_code == 403
        assert eliminados == []
        actor[0] = mundo.admin
        assert cliente.get(ruta + "/documentos").status_code == 403
        assert cliente.delete(ruta + f"/documentos/{documento_id}").status_code == 403
        assert cliente.post(ruta + "/documentos", files={"archivo": ("rechazado.pdf", b"sin-escribir", "application/pdf")}).status_code == 403
        assert len(escritos) == 1
        actor[0] = mundo.gerente
        assert cliente.delete(ruta + f"/documentos/{documento_id}").status_code == 204
        assert {p["id"] for p in cliente.get(ruta).json()["aportantes"]} == {mundo.beto.id, mundo.gerente.id}
    assert eliminados == ["/uploads/documentos/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.pdf"]
    assert db.query(DocumentoAdjunto).count() == 0
    eventos = db.query(HistorialTarea).filter_by(tarea_id=tarea.id, accion="documento").all()
    assert [h.usuario_id for h in eventos] == [mundo.beto.id, mundo.gerente.id]


def test_http_presentacion_final_no_se_evade_desde_tablero_y_conserva_preparacion(db, mundo):
    tarea = declaracion(db, mundo)
    actor = [mundo.beto]
    with cliente_api(db, actor) as cliente:
        ruta = f"/api/v1/tareas/{tarea.id}"
        for sufijo, datos in (("/declarar", {}), ("/completar", {}), ("/estado", {"estado": "completada"})):
            assert cliente.patch(ruta + sufijo, json=datos).status_code == 403
        assert not cliente.get(ruta).json()["declarado"]
        actor[0] = mundo.gerente
        assert cliente.patch(ruta + "/declarar", json={}).status_code == 200
        assert cliente.delete(ruta).status_code == 409
        actor[0] = mundo.beto
        assert cliente.patch(ruta + "/estado", json={"estado": "en_proceso"}).status_code == 403
        assert cliente.patch(ruta + "/checklist", json={"paso_compras_subidas": "Sobrescritura rechazada"}).status_code == 409
        actual = cliente.get(ruta).json()
        assert actual["declarado"] and actual["paso_compras_subidas"] is None
