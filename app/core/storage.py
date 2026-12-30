import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

# En desarrollo, los archivos se guardan en esta carpeta local.
# ADVERTENCIA PARA PRODUCCIÓN: Railway usa almacenamiento efímero, es decir,
# los archivos se BORRAN en cada nuevo despliegue. Antes de ir a producción,
# reemplaza esta función por una integración real con un servicio de
# almacenamiento persistente (ej: Cloudinary, AWS S3, o un volumen de Railway).
CARPETA_ARCHIVOS = Path("uploads")
CARPETA_ARCHIVOS.mkdir(exist_ok=True)

# Documentos/comprobantes de gestoría: PDFs, imágenes de comprobantes y
# hojas de cálculo/Office. No se permiten ejecutables, scripts ni otros
# formatos que no tengan uso legítimo en este contexto.
EXTENSIONES_DOCUMENTO_PERMITIDAS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv",
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
}
TAMANO_MAXIMO_BYTES = 15 * 1024 * 1024  # 15 MB


def guardar_archivo(
    archivo: UploadFile,
    subcarpeta: str,
    extensiones_permitidas: set[str] | None = EXTENSIONES_DOCUMENTO_PERMITIDAS,
    tamano_maximo_bytes: int = TAMANO_MAXIMO_BYTES,
) -> str:
    """
    Guarda un archivo subido y devuelve la URL/ruta relativa donde quedó.
    El nombre se reemplaza por un UUID para evitar colisiones y no exponer
    nombres de archivo originales (que podrían tener datos sensibles del cliente).

    Valida extensión y tamaño ANTES de escribir a disco: sin esto, cualquier
    usuario autenticado podría subir ejecutables/scripts o archivos gigantes
    bajo cualquiera de los endpoints que usan esta función.
    """
    extension = Path(archivo.filename or "").suffix.lower()
    if extensiones_permitidas is not None and extension not in extensiones_permitidas:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Tipo de archivo no permitido ({extension or 'sin extensión'}). "
                f"Formatos aceptados: {', '.join(sorted(extensiones_permitidas))}."
            ),
        )

    contenido = archivo.file.read(tamano_maximo_bytes + 1)
    if not contenido:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El archivo está vacío.")
    if len(contenido) > tamano_maximo_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"El archivo supera el tamaño máximo permitido ({tamano_maximo_bytes // (1024 * 1024)} MB).",
        )

    destino = CARPETA_ARCHIVOS / subcarpeta
    destino.mkdir(parents=True, exist_ok=True)

    nombre_guardado = f"{uuid.uuid4().hex}{extension}"
    ruta_completa = destino / nombre_guardado

    with open(ruta_completa, "wb") as f:
        f.write(contenido)

    # Debe coincidir con el mount de StaticFiles en app/main.py.
    return f"/uploads/{subcarpeta}/{nombre_guardado}"


def eliminar_archivo(archivo_url: str) -> None:
    """
    Borra el archivo físico correspondiente a una archivo_url tipo
    "/uploads/<subcarpeta>/<nombre>". Idempotente a propósito: si el archivo
    ya no existe en disco, no es un error — lo que importa de verdad es que
    la fila de la base se borre, no que el archivo físico ya estuviera ahí.
    """
    if not archivo_url.startswith("/uploads/"):
        return

    ruta_completa = (CARPETA_ARCHIVOS / archivo_url.removeprefix("/uploads/")).resolve()
    # Nunca borrar fuera de la carpeta de uploads, por si archivo_url viniera
    # manipulado (defensa adicional; hoy siempre es un valor generado por el
    # propio backend, nunca texto libre del usuario).
    if CARPETA_ARCHIVOS.resolve() not in ruta_completa.parents:
        return

    ruta_completa.unlink(missing_ok=True)
