import re

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse

from app.core.security import verificar_token_archivo
from app.core.storage import CARPETA_ARCHIVOS

router = APIRouter(prefix="/uploads", tags=["Descargas"])

# Documentos, comprobantes y recursos son datos confidenciales del cliente:
# a diferencia de los avatares (servidos aparte, públicos, ver app/main.py),
# solo se sirven con un token de descarga firmado y de corta duración.
SUBCARPETAS_PROTEGIDAS = {"documentos", "comprobantes", "recursos"}

# guardar_archivo() siempre nombra los archivos como uuid4().hex + extensión;
# validar contra este patrón es una segunda barrera contra path traversal
# además de que FastAPI ya no permite "/" dentro de un segmento de ruta.
PATRON_NOMBRE_ARCHIVO = re.compile(r"^[0-9a-f]{32}\.[A-Za-z0-9]{1,10}$")


@router.get("/{subcarpeta}/{nombre_archivo}")
def descargar_archivo(subcarpeta: str, nombre_archivo: str, token: str):
    if subcarpeta not in SUBCARPETAS_PROTEGIDAS or not PATRON_NOMBRE_ARCHIVO.match(nombre_archivo):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Archivo no encontrado")

    ruta_relativa = f"/uploads/{subcarpeta}/{nombre_archivo}"
    if not verificar_token_archivo(token, ruta_relativa):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Enlace de descarga inválido o expirado")

    ruta_completa = CARPETA_ARCHIVOS / subcarpeta / nombre_archivo
    if not ruta_completa.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Archivo no encontrado")

    return FileResponse(ruta_completa)
