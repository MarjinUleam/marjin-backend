from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TipoCuenta = Literal["caja", "banco"]
TipoMovimiento = Literal["ingreso", "egreso"]
# "deposito", "retiro" y "transferencia" no se eligen a mano: los pone el sistema al
# mover dinero entre cuentas (ver dinero_service._concepto_de_transferencia).
ConceptoMovimiento = Literal["cobro", "gasto", "otro"]


class CuentaBase(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    tipo: TipoCuenta
    numero: str | None = Field(default=None, max_length=50)


class CuentaCrear(CuentaBase):
    saldo_inicial: Decimal = Field(default=Decimal("0"), max_digits=12, decimal_places=2)


class CuentaEditar(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    numero: str | None = Field(default=None, max_length=50)
    saldo_inicial: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    activa: bool | None = None


class CuentaRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    tipo: TipoCuenta
    numero: str | None = None
    activa: bool
    # Solo los ve el Gerente: la trabajadora necesita saber a qué cuenta va el
    # dinero, no cuánto hay.
    saldo_inicial: Decimal | None = None
    saldo: Decimal | None = None


class MovimientoCrear(BaseModel):
    cuenta_id: int
    tipo: TipoMovimiento
    concepto: ConceptoMovimiento
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    fecha: date | None = None  # hoy si no se indica
    # Quién manejó el dinero. La trabajadora solo puede ponerse a sí misma;
    # el Gerente puede anotar a nombre de otra persona.
    responsable_id: int | None = None
    cliente_id: int | None = None
    tarea_id: int | None = None
    pago_id: int | None = None
    observacion: str | None = Field(default=None, max_length=500)


class TransferenciaCrear(BaseModel):
    cuenta_origen_id: int
    cuenta_destino_id: int
    operacion: Literal["deposito_caja"] | None = None
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    fecha: date | None = None
    responsable_id: int | None = None
    cliente_id: int | None = None
    tarea_id: int | None = None
    observacion: str | None = Field(default=None, max_length=500)


class MovimientoAnular(BaseModel):
    motivo: str = Field(min_length=3, max_length=500)


class MovimientoRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cuenta_id: int
    cuenta_nombre: str | None = None
    tipo: TipoMovimiento
    concepto: str
    monto: Decimal
    fecha: date
    responsable_id: int
    responsable_nombre: str | None = None
    registrado_por_id: int
    registrado_por_nombre: str | None = None
    cliente_id: int | None = None
    cliente_nombre: str | None = None
    cliente_documento: str | None = None
    tarea_id: int | None = None
    tarea_titulo: str | None = None
    pago_id: int | None = None
    grupo_transferencia: str | None = None
    observacion: str | None = None
    creado_en: datetime | None = None
    anulado: bool = False
    anulado_motivo: str | None = None
    anulado_por_nombre: str | None = None
    anulado_en: datetime | None = None


class ReciboCrear(BaseModel):
    """Dinero recibido por un pago: quién lo recibió, cuánto y en qué cuenta quedó."""

    cuenta_id: int
    monto: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    fecha: date | None = None
    responsable_id: int | None = None
    observacion: str | None = Field(default=None, max_length=500)


class ReciboRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    monto: Decimal
    fecha: date
    cuenta_id: int
    cuenta_nombre: str | None = None
    responsable_id: int
    responsable_nombre: str | None = None
    observacion: str | None = None


class CuadreGuardar(BaseModel):
    saldo_contado: Decimal = Field(max_digits=12, decimal_places=2)
    observacion: str | None = Field(default=None, max_length=500)


class CuadreRegistro(BaseModel):
    saldo_sistema: Decimal  # lo que decía el libro al cuadrar
    saldo_contado: Decimal
    diferencia: Decimal  # positivo sobra, negativo falta
    observacion: str | None = None
    registrado_por_nombre: str | None = None
    actualizado_en: datetime
    desactualizado: bool = False


class CuadreCuenta(BaseModel):
    cuenta_id: int
    nombre: str
    tipo: TipoCuenta
    saldo_anterior: Decimal
    ingresos: Decimal
    egresos: Decimal
    saldo_sistema: Decimal
    cuadre: CuadreRegistro | None = None


class CuadreDia(BaseModel):
    fecha: date
    cuentas: list[CuadreCuenta]
