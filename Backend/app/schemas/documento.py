from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_serializer

from app.core.security import agregar_token_a_url


class DocumentoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarea_id: int
    usuario_id: int
    archivo_url: str
    nombre_original: str | None = None
    fecha_subida: datetime

    @field_serializer("archivo_url", when_used="json")
    def firmar_descarga(self, archivo_url: str) -> str:
        # La URL firmada es temporal y solo sale en la respuesta autorizada;
        # ni el objeto ORM ni el valor persistido se modifican.
        return agregar_token_a_url(archivo_url)
