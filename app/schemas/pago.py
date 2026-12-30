from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.dinero import ReciboRespuesta


class ComprobanteRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pago_id: int
    archivo_url: str
    subido_por_id: int
    fecha_subida: datetime


class PagoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarea_id: int
    monto: Decimal
    estado: str
    fecha_pago: datetime | None = None
    marcado_por_id: int | None = None
    tarea_titulo: str | None = None
    cliente_nombre: str | None = None
    cliente_id: int | None = None
    cliente_documento: str | None = None
    usuario_asignado_nombre: str | None = None
    usuario_asignado_id: int | None = None
    # Adjuntos opcionales que la gerente puede consultar al confirmar.
    comprobantes: list[ComprobanteRespuesta] = []
    # Dinero recibido por este pago: quién lo recibió y cuánto (ver dinero_service).
    total_recibido: Decimal = Decimal("0")
    recibos: list[ReciboRespuesta] = []


class PagoMarcar(BaseModel):
    estado: Literal["pagado", "pendiente"]


class PagoCrear(BaseModel):
    monto: Decimal = Field(gt=0, max_digits=10, decimal_places=2, allow_inf_nan=False)
