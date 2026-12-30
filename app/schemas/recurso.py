from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class RecursoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    archivo_url: str
    subido_por_id: int
    fecha: datetime


class PermisoCrear(BaseModel):
    usuario_id: int
    tipo_permiso: Literal["lectura", "edicion"]


class PermisoRespuesta(PermisoCrear):
    model_config = ConfigDict(from_attributes=True)
    id: int
    recurso_id: int
