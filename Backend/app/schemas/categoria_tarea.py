from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.tarea import Clasificacion, TipoTarea


class CategoriaTareaBase(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    descripcion_sugerida: str | None = None
    precio_sugerido: Decimal | None = Field(default=None, ge=0)
    tipo: TipoTarea = "otro"
    clasificacion: Clasificacion | None = None
    requiere_documentos: bool = True
    requiere_comprobante: bool = True
    requiere_confirmar_movimiento: bool = True


class CategoriaTareaCrear(CategoriaTareaBase):
    pass


class CategoriaTareaEditar(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    descripcion_sugerida: str | None = None
    precio_sugerido: Decimal | None = Field(default=None, ge=0)
    tipo: TipoTarea | None = None
    clasificacion: Clasificacion | None = None
    requiere_documentos: bool | None = None
    requiere_comprobante: bool | None = None
    requiere_confirmar_movimiento: bool | None = None
    activo: bool | None = None


class CategoriaTareaRespuesta(CategoriaTareaBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    activo: bool
