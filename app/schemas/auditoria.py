from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditoriaRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    usuario_nombre: str | None = None
    accion: str
    tabla_afectada: str
    registro_id: int
    detalle: str | None = None
    fecha: datetime
