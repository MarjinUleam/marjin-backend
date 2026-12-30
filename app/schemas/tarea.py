from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.validaciones import exigir_no_nulos, texto_obligatorio, texto_opcional
from app.schemas.cliente import MedioDeclaracion

TipoTarea = Literal["declaracion", "retiro", "deposito", "otro"]
Clasificacion = Literal["tributario", "bancario", "otro"]
EstadoTablero = Literal["pendiente", "en_proceso", "requisitos_listos", "completada"]


class TareaBase(BaseModel):
    titulo: str
    descripcion: str | None = None
    fecha_vencimiento: date | None = None


class TareaCrear(TareaBase):
    titulo: texto_obligatorio(200)
    descripcion: texto_opcional(5000) = None
    # Nulo para un retiro, un depósito u otro servicio sin cliente registrado;
    # una declaración sí lo exige siempre (se valida en tarea_service).
    cliente_id: int | None = None
    categoria_id: int | None = None
    # Obligatorio para el Gerente (elige a qué trabajadora se la asigna); una
    # trabajadora que crea su propia tarea puede omitirlo: es ella misma.
    usuario_asignado_id: int | None = None
    calendario_vencimiento_id: int | None = None
    tipo: TipoTarea = "otro"
    # Si no se manda, se deduce del tipo (declaracion -> tributario).
    clasificacion: Clasificacion | None = None
    # Pago.monto es Numeric(10, 2); nunca admitir importes negativos o no finitos.
    monto: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2, allow_inf_nan=False)
    # Retiros y depósitos: en qué banco se hace y cuánto. Son obligatorios para
    # esos tipos (y no aplican a los demás); ver tarea_service.
    cuenta_id: int | None = None
    monto_operacion: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)


class TareaEditar(BaseModel):
    titulo: texto_obligatorio(200) | None = None
    descripcion: texto_opcional(5000) = None
    fecha_vencimiento: date | None = None
    categoria_id: int | None = None
    clasificacion: Clasificacion | None = None

    @model_validator(mode="after")
    def conservar_obligatorios(self):
        return exigir_no_nulos(self, "titulo", "clasificacion")


class TareaCambiarEstado(BaseModel):
    estado: EstadoTablero


class TareaObservacion(BaseModel):
    """Cuerpo opcional al completar o marcar requisitos: qué se hizo/qué faltó."""

    observacion: str | None = Field(default=None, max_length=1000)


class TareaDeclarar(TareaObservacion):
    # Si no se manda, se usa el medio configurado en el cliente (o SRI).
    medio_declaracion: MedioDeclaracion = None


class TareaReasignar(BaseModel):
    nuevo_usuario_id: int
    # Obligatorio para todos: es lo que deja la trazabilidad de por qué cambió de manos.
    motivo: texto_obligatorio(500, minimo=3)


class TareaChecklist(BaseModel):
    """Los 4 pasos de una declaración de IVA, en texto libre (ver Tarea)."""

    paso_compras_subidas: texto_opcional(150) = None
    paso_facturas_descargadas: texto_opcional(150) = None
    paso_ventas_registradas: texto_opcional(150) = None
    paso_retenciones: texto_opcional(150) = None


class PersonaAportante(BaseModel):
    id: int
    nombre: str


class TareaRespuesta(TareaBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cliente_id: int | None = None
    categoria_id: int | None
    usuario_asignado_id: int
    asignado_por_id: int
    calendario_vencimiento_id: int | None = None
    periodo_anio: int | None = None
    periodo_mes: int | None = None
    tipo_declaracion_sri: str | None = None  # "iva_mensual" | "iva_semestral" | "renta_anual" | None si es una tarea genérica
    grupo_declaracion: str | None = None  # "empresas" | "mensual" | "semestral" | "otras" | None si no es declaración
    estado: str
    tipo: str = "otro"
    clasificacion: str = "otro"
    fecha_asignacion: datetime
    fecha_completado: datetime | None = None
    requisitos_completos_en: datetime | None = None
    requisitos_completos_por_nombre: str | None = None
    declarado: bool = False
    declarado_en: datetime | None = None
    declarado_por_nombre: str | None = None
    medio_declaracion: str | None = None
    cuenta_id: int | None = None
    cuenta_nombre: str | None = None
    monto_operacion: Decimal | None = None
    paso_compras_subidas: str | None = None
    paso_facturas_descargadas: str | None = None
    paso_ventas_registradas: str | None = None
    paso_retenciones: str | None = None
    cliente_nombre: str | None = None
    cliente_documento: str | None = None  # cédula/RUC: con lo que se identifica al cliente
    cliente_responsable_id: int | None = None  # quien puede abrir la ficha del cliente
    cliente_equipo_responsable: bool = False
    cliente_medio_declaracion: str | None = None  # para pre-llenar el medio al declarar
    cliente_sistema_facturacion: str | None = None  # para la vista "Avances" de Tareas
    categoria_requiere_documentos: bool = True  # para ocultar la tarjeta de Documentos en el detalle
    usuario_asignado_nombre: str | None = None
    asignado_por_nombre: str | None = None
    aportantes: list[PersonaAportante] = Field(default_factory=list)


class TrabajadorOpcion(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str


class ClienteDeclaracionOpcion(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre_cliente: str
    ruc_cedula: str


class HistorialRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarea_id: int
    usuario_id: int
    usuario_nombre: str | None = None
    accion: str
    detalle: str | None = None
    fecha: datetime


class ComentarioCrear(BaseModel):
    comentario: texto_obligatorio(2000)


class ComentarioRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tarea_id: int
    usuario_id: int
    comentario: str
    fecha: datetime
    usuario_nombre: str | None = None
