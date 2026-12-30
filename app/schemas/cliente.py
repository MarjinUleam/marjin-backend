from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

from app.core.validaciones import exigir_no_nulos, texto_obligatorio, texto_opcional

TipoContribuyente = Literal["sociedad", "persona_natural"]
RegimenTributario = Literal["general", "rimpe_emprendedor", "rimpe_negocio_popular", "por_confirmar"]

def normalizar_medio_declaracion(valor):
    if isinstance(valor, str):
        return valor.strip() or None
    return valor


MedioDeclaracion = Annotated[
    Annotated[str, StringConstraints(max_length=150)] | None,
    BeforeValidator(normalizar_medio_declaracion),
]


class ClienteBase(BaseModel):
    nombre_cliente: str
    ruc_cedula: str
    tipo_contribuyente: TipoContribuyente | None = None
    regimen_tributario: RegimenTributario | None = None
    medio_declaracion: MedioDeclaracion = None
    sistema_facturacion: str | None = None
    telefono: str | None = None
    email: str | None = None
    inicio_servicio: date | None = None
    dia_atencion: int | None = Field(default=None, ge=1, le=28)
    tarifa_mensual: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    periodicidad_iva: Literal["mensual", "semestral", "no_aplica"] | None = None


class ClienteCrear(ClienteBase):
    nombre_cliente: texto_obligatorio(150)
    ruc_cedula: texto_obligatorio(20)
    sistema_facturacion: texto_opcional(150) = None
    telefono: texto_opcional(20) = None
    email: texto_opcional(150) = None
    usuario_responsable_id: int | None = None
    equipo_responsable: bool = False
    observacion: str | None = Field(default=None, max_length=5000)


class ClienteEditar(BaseModel):
    nombre_cliente: texto_obligatorio(150) | None = None
    ruc_cedula: texto_obligatorio(20) | None = None
    tipo_contribuyente: TipoContribuyente | None = None
    regimen_tributario: RegimenTributario | None = None
    medio_declaracion: MedioDeclaracion = None
    sistema_facturacion: texto_opcional(150) = None
    telefono: texto_opcional(20) = None
    email: texto_opcional(150) = None
    inicio_servicio: date | None = None
    dia_atencion: int | None = Field(default=None, ge=1, le=28)
    tarifa_mensual: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    periodicidad_iva: Literal["mensual", "semestral", "no_aplica"] | None = None

    @model_validator(mode="after")
    def conservar_obligatorios(self):
        return exigir_no_nulos(self, "nombre_cliente", "ruc_cedula")


class ClienteReasignar(BaseModel):
    nuevo_responsable_id: int | None = Field(default=None, gt=0)
    equipo_responsable: bool = False

    @model_validator(mode="after")
    def validar_responsabilidad(self):
        if self.equipo_responsable == (self.nuevo_responsable_id is not None):
            raise ValueError("Selecciona una persona o Todo el equipo")
        return self


class ClienteRespuesta(ClienteBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    usuario_responsable_id: int
    equipo_responsable: bool = False
    creado_por_id: int
    activo: bool
    fecha_registro: datetime
    responsable_nombre: str | None = None
    creador_nombre: str | None = None
    noveno_digito: int | None = None
    dia_vencimiento_referencia: int | None = None
