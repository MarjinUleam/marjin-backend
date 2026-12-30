from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class VencimientoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cliente_id: int
    cliente_nombre: str | None = None
    tipo_declaracion: str  # "iva_mensual" | "renta_anual"
    periodo_anio: int
    periodo_mes: int | None = None
    noveno_digito: int
    fecha_vencimiento: date
    fecha_atencion: date
    fecha_generacion: datetime
    tarea_id: int | None = None  # si ya se creó una tarea para este vencimiento
    tarea_estado: str | None = None


class GenerarVencimientosRequest(BaseModel):
    anio: int = Field(ge=2000, le=2100)
    cliente_id: int | None = None  # None = todos los clientes activos con RUC


class CrearTareaDesdeVencimientoRequest(BaseModel):
    usuario_asignado_id: int | None = None  # None = usar el responsable actual del cliente


class ClienteMapa(BaseModel):
    cliente_id: int
    cliente_nombre: str
    documento: str
    vencimiento_id: int
    tipo_declaracion: str
    periodo_anio: int
    periodo_mes: int | None
    fecha_atencion: date
    fecha_vencimiento: date
    dias_restantes: int
    nivel: Literal["vencido", "urgente", "proximo", "programado"]
    declaraciones_pendientes: int


class ResumenMapa(BaseModel):
    vencido: int
    urgente: int
    proximo: int
    programado: int


class MapaClientesRespuesta(BaseModel):
    hoy: date
    hasta: date
    ventana_dias: int
    dias_aviso: int
    resumen: ResumenMapa
    clientes: list[ClienteMapa]
