from datetime import datetime

from pydantic import BaseModel


class ArchivoRespuesta(BaseModel):
    """
    Vista unificada de solo lectura sobre tres tablas distintas
    (documentos_adjuntos, comprobantes_pago, recurso_compartido) para que el
    Gerente pueda ver en un solo lugar todo lo que se ha subido a la app.
    """

    id: str  # "documento-12" | "comprobante-5" | "recurso-3": único entre las 3 fuentes
    tipo: str  # "documento_tarea" | "comprobante_pago" | "recurso_compartido"
    nombre: str
    archivo_url: str
    subido_por_id: int
    subido_por_nombre: str | None = None
    fecha: datetime

    tarea_id: int | None = None
    tarea_titulo: str | None = None
    cliente_nombre: str | None = None

    pago_id: int | None = None
    recurso_id: int | None = None
