from datetime import date

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.movimiento_dinero import MovimientoDinero
from app.models.pago import ComprobantePago, Pago
from app.models.tarea import Tarea


def obtener_por_tarea(db: Session, tarea_id: int) -> Pago | None:
    return db.query(Pago).options(joinedload(Pago.comprobantes)).filter(Pago.tarea_id == tarea_id).first()


def obtener_por_id(db: Session, pago_id: int) -> Pago | None:
    return db.query(Pago).options(joinedload(Pago.comprobantes)).filter(Pago.id == pago_id).first()


# PagoRespuesta expone cliente_nombre/usuario_asignado_nombre, que a su vez
# leen tarea.cliente y tarea.usuario_asignado: joinedload(Pago.tarea) solo no
# alcanza, hay que encadenar un nivel más o esas 2 relaciones se cargan lazy
# (2 queries extra por fila). También precarga comprobantes: PagoRespuesta
# los expone para poder verificar si ya se adjuntó alguno.
_TAREA_CON_RELACIONES = joinedload(Pago.tarea).options(
    joinedload(Tarea.cliente), joinedload(Tarea.usuario_asignado)
)


# Colecciones separadas: evita multiplicar comprobantes por recibos en el JOIN
# y evita consultas lazy por cada pago durante PagoRespuesta.model_validate.
_RELACIONES_PARA_LISTADO = (
    _TAREA_CON_RELACIONES,
    selectinload(Pago.comprobantes),
    selectinload(Pago.movimientos).options(
        joinedload(MovimientoDinero.cuenta), joinedload(MovimientoDinero.responsable)
    ),
)


def _con_filtro_fecha(query, fecha_desde: date | None, fecha_hasta: date | None):
    # Se compara por fecha de calendario (func.date, no el timestamp exacto)
    # porque fecha_pago se guarda con hora — un pago pagado a las 23:50 debe
    # seguir contando como "de ese día" al filtrar por rango de fechas.
    if fecha_desde:
        query = query.filter(func.date(Pago.fecha_pago) >= fecha_desde)
    if fecha_hasta:
        query = query.filter(func.date(Pago.fecha_pago) <= fecha_hasta)
    return query


def obtener_todos(
    db: Session,
    estado: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> list[Pago]:
    query = db.query(Pago).options(*_RELACIONES_PARA_LISTADO)
    if estado:
        query = query.filter(Pago.estado == estado)
    query = _con_filtro_fecha(query, fecha_desde, fecha_hasta)
    return query.order_by(Pago.id.desc()).all()


def obtener_por_usuario_asignado(
    db: Session,
    usuario_id: int,
    estado: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> list[Pago]:
    query = (
        db.query(Pago)
        .join(Tarea, Pago.tarea_id == Tarea.id)
        .filter(Tarea.usuario_asignado_id == usuario_id)
        .options(*_RELACIONES_PARA_LISTADO)
    )
    if estado:
        query = query.filter(Pago.estado == estado)
    query = _con_filtro_fecha(query, fecha_desde, fecha_hasta)
    return query.order_by(Pago.id.desc()).all()


def guardar(db: Session, pago: Pago) -> Pago:
    db.add(pago)
    db.commit()
    db.refresh(pago)
    return pago


def guardar_comprobante(db: Session, comprobante: ComprobantePago) -> ComprobantePago:
    db.add(comprobante)
    db.commit()
    db.refresh(comprobante)
    return comprobante
