"""Descarga autorizada de documentos con almacenamiento temporal real."""
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.api import routes_descargas
from app.core import storage
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.security import generar_token_archivo, verificar_token_archivo
from app.main import app
from app.models.documento_adjunto import DocumentoAdjunto
from app.schemas.tarea import TareaCrear
from app.services import tarea_service


@contextmanager
def cliente_api(db, actor):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: actor[0]
    try:
        with TestClient(app) as cliente:
            yield cliente
    finally:
        app.dependency_overrides.clear()


def pdf_vacio():
    contenido = b"%PDF-1.4\n"
    posiciones = []
    for indice, objeto in enumerate((
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>",
    ), 1):
        posiciones.append(len(contenido))
        contenido += f"{indice} 0 obj\n".encode() + objeto + b"\nendobj\n"
    inicio_xref = len(contenido)
    contenido += b"xref\n0 4\n0000000000 65535 f \n"
    contenido += b"".join(f"{posicion:010d} 00000 n \n".encode() for posicion in posiciones)
    return contenido + f"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{inicio_xref}\n%%EOF\n".encode()


@pytest.fixture()
def archivos_temporales(tmp_path, monkeypatch):
    carpeta = tmp_path / "uploads"
    monkeypatch.setattr(storage, "CARPETA_ARCHIVOS", carpeta)
    monkeypatch.setattr(routes_descargas, "CARPETA_ARCHIVOS", carpeta)
    return carpeta


def test_subida_y_listado_devuelven_firma_descargable_sin_guardarla(db, mundo, archivos_temporales):
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Preparación del IVA", tipo="declaracion",
        cliente_id=mundo.cliente_ana.id), mundo.gerente)
    pdf = pdf_vacio()
    actor = [mundo.beto]  # Puede aportar sin estar asignada ni ser colaboradora.
    with cliente_api(db, actor) as cliente:
        ruta = f"/api/v1/tareas/{tarea.id}/documentos"
        subida = cliente.post(ruta, files={"archivo": ("soporte.pdf", pdf, "application/pdf")})
        assert subida.status_code == 201
        url = subida.json()["archivo_url"]
        partes = urlsplit(url)
        token = parse_qs(partes.query)["token"][0]
        assert verificar_token_archivo(token, partes.path)
        descargado = cliente.get(url)
        assert descargado.status_code == 200
        assert descargado.headers["content-type"] == "application/pdf"
        assert descargado.content == pdf
        # El navegador externo no aporta la sesión; sí necesita la firma.
        assert cliente.get(partes.path).status_code == 422
        assert cliente.get(partes.path + "?token=invalido").status_code == 403
        vencida = generar_token_archivo(partes.path, minutos_validez=-1)
        assert cliente.get(partes.path + "?token=" + vencida).status_code == 403
        otra_ruta = "/uploads/documentos/cccccccccccccccccccccccccccccccc.pdf"
        assert cliente.get(otra_ruta + "?token=" + token).status_code == 403
        for persona in (mundo.ana, mundo.gerente):
            actor[0] = persona
            listado = cliente.get(ruta)
            assert listado.status_code == 200
            assert cliente.get(listado.json()[0]["archivo_url"]).content == pdf
        actor[0] = mundo.admin
        assert cliente.get(ruta).status_code == 403
        db.expire_all()
        documento = db.get(DocumentoAdjunto, subida.json()["id"])
        assert documento.archivo_url == partes.path
        assert "?" not in documento.archivo_url
        assert (archivos_temporales / partes.path.removeprefix("/uploads/")).read_bytes() == pdf


def test_otra_trabajadora_no_obtiene_firma_de_tarea_privada(db, mundo, archivos_temporales):
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Servicio privado", tipo="otro",
        cliente_id=mundo.cliente_ana.id, usuario_asignado_id=mundo.ana.id), mundo.gerente)
    actor = [mundo.ana]
    with cliente_api(db, actor) as cliente:
        ruta = f"/api/v1/tareas/{tarea.id}/documentos"
        subida = cliente.post(ruta, files={"archivo": ("soporte.pdf", pdf_vacio(), "application/pdf")})
        assert subida.status_code == 201
        actor[0] = mundo.beto
        assert cliente.get(ruta).status_code == 403
        actor[0] = mundo.admin
        assert cliente.get(ruta).status_code == 403
