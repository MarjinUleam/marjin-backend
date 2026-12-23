from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DispositivoRegistrar(BaseModel):
    tipo_dispositivo: str  # "escritorio" | "movil"
    identificador: str  # UUID generado por la app al instalarse
    nombre: str | None = None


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
    clave: str
    valor: str | None = None


class ConfiguracionLocalRespuesta(ConfiguracionLocalGuardar):
    model_config = ConfigDict(from_attributes=True)
    id: int
    dispositivo_id: int
