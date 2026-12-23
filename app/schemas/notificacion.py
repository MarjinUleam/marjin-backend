from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificacionRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tipo: str
    referencia_id: int
    referencia_tipo: str
    mensaje: str
    leida: bool
    fecha_creacion: datetime
