from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PasoAvance = Literal["facturas", "compras", "ventas", "retenciones", "conciliacion", "contabilidad"]
EstadoPaso = Literal["pendiente", "en_proceso", "completado", "sin_documentos", "no_aplica", "bloqueado"]


class PasoRespuesta(BaseModel):
    estado: EstadoPaso
    observacion: str = ""
    usuario_id: int | None = None
    usuario_nombre: str | None = None
    actualizado_en: datetime | None = None


class PasoActualizar(BaseModel):
    paso: PasoAvance
    estado: EstadoPaso
    observacion: str = Field(default="", max_length=2000)
    version: int = Field(ge=0)
    anterior: PasoRespuesta | None = None

    @model_validator(mode="after")
    def exigir_motivo(self):
        self.observacion = self.observacion.strip()
        if self.estado == "bloqueado" and not self.observacion:
            raise ValueError("Indica qué impide continuar con este paso")
        return self


class ColaboradoresActualizar(BaseModel):
    usuario_ids: list[int] = Field(default_factory=list, max_length=30)
    version: int = Field(ge=0)


class RevisionMes(BaseModel):
    version: int = Field(ge=0)


class PersonaAvance(BaseModel):
    id: int
    nombre: str


class DeclaracionAvance(BaseModel):
    id: int
    titulo: str
    estado: str
    declarado: bool
    puede_abrir: bool
    periodo: str
    fecha_vencimiento: str | None = None


class NotaAnterior(BaseModel):
    tarea_id: int
    titulo: str
    notas: dict[str, str]


class AvanceRespuesta(BaseModel):
    cliente_id: int
    cliente_nombre: str
    ruc: str
    sistema_facturacion: str | None = None
    grupo: str
    anio: int
    mes: int
    version: int
    responsable: PersonaAvance
    colaboradores: list[PersonaAvance]
    aportantes: list[PersonaAvance] = Field(default_factory=list)
    pasos: dict[str, PasoRespuesta]
    estado: str
    completados: int
    total_pasos: int
    actualizado_en: datetime | None = None
    revision_estado: Literal["sin_enviar", "en_revision", "revisado"] = "sin_enviar"
    revision_enviada_en: datetime | None = None
    revision_enviada_por: PersonaAvance | None = None
    revision_revisada_en: datetime | None = None
    revision_revisada_por: PersonaAvance | None = None
    declaraciones: list[DeclaracionAvance]
    notas_anteriores: list[NotaAnterior]
    puede_vincular: bool = False
    editable: bool


class HistorialAvanceRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    usuario_id: int
    usuario_nombre: str | None
    accion: str
    paso: str | None
    anterior: dict | None
    nuevo: dict | None
    detalle: str
    fecha: datetime
