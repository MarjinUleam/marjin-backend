from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator


class NotaCrear(BaseModel):
    contenido: str = Field(min_length=1, max_length=5000)

    @field_validator("contenido")
    @classmethod
    def no_vacia(cls, value):
        if not value.strip():
            raise ValueError("Escribe una observación")
        return value.strip()


class NotaRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    contenido: str
    autor_nombre: str
    creado_en: datetime


class CargoDefinir(BaseModel):
    monto: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class CobroRegistrar(BaseModel):
    solicitud_id: UUID
    cuenta_id: int
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    importe_mes: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    fecha: date
    observacion: str | None = Field(default=None, max_length=500)
