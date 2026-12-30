from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.validaciones import exigir_no_nulos, texto_obligatorio, texto_opcional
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
    nombre: texto_obligatorio(100)
    descripcion_sugerida: texto_opcional(5000) = None
    precio_sugerido: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)


class CategoriaTareaEditar(BaseModel):
    nombre: texto_obligatorio(100) | None = None
    descripcion_sugerida: texto_opcional(5000) = None
    precio_sugerido: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    tipo: TipoTarea | None = None
    clasificacion: Clasificacion | None = None
    requiere_documentos: bool | None = None
    requiere_comprobante: bool | None = None
    requiere_confirmar_movimiento: bool | None = None
    activo: bool | None = None

    @model_validator(mode="after")
    def conservar_obligatorios(self):
        return exigir_no_nulos(
            self, "nombre", "tipo", "requiere_documentos", "requiere_comprobante", "requiere_confirmar_movimiento", "activo"
        )


class CategoriaTareaRespuesta(CategoriaTareaBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    activo: bool
