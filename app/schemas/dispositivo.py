from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.core.validaciones import texto_obligatorio, texto_opcional


class DispositivoRegistrar(BaseModel):
    tipo_dispositivo: Literal["escritorio", "movil"]
    identificador: texto_obligatorio(255)  # UUID generado por la app al instalarse
    nombre: texto_opcional(100) = None


class DispositivoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_id: int
    tipo_dispositivo: str
    identificador: str
    nombre: str | None = None
    activo: bool
    fecha_registro: datetime


class ConfiguracionLocalGuardar(BaseModel):
    clave: texto_obligatorio(100)
    valor: str | None = None


class ConfiguracionLocalRespuesta(ConfiguracionLocalGuardar):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dispositivo_id: int
