from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.permisos import puede
from app.core.security import agregar_token_a_url
from app.core.storage import eliminar_archivo
from app.models.pago import ComprobantePago, Pago
from app.models.usuario import Usuario
from app.repositories import pago_repository
from app.schemas.dinero import MovimientoCrear, ReciboCrear
from app.schemas.pago import ComprobanteRespuesta, PagoCrear, PagoRespuesta
from app.services import dinero_service
from app.services.notificacion_service import crear_notificacion
from app.services.tarea_service import obtener_tarea_financiera_o_404


def _comprobante_respuesta(comprobante: ComprobantePago) -> ComprobanteRespuesta:
    return ComprobanteRespuesta(
        id=comprobante.id,
        pago_id=comprobante.pago_id,
        archivo_url=agregar_token_a_url(comprobante.archivo_url),
        subido_por_id=comprobante.subido_por_id,
        fecha_subida=comprobante.fecha_subida,
    )


def _pago_respuesta(pago: Pago) -> PagoRespuesta:
    """
    Construye la respuesta a mano (en vez de dejar que FastAPI serialice el
    ORM directo) para poder firmar la URL de cada comprobante — igual que
    archivo_service/recurso_service con documentos y recursos compartidos.
    """
    respuesta = PagoRespuesta.model_validate(pago)
    respuesta.comprobantes = [_comprobante_respuesta(c) for c in pago.comprobantes]
    return respuesta


def obtener_pago_de_tarea(db: Session, tarea_id: int, usuario_actual: Usuario) -> PagoRespuesta:
    # Reutiliza la validación de acceso a la tarea (gerente o asignado)
    obtener_tarea_financiera_o_404(db, tarea_id, usuario_actual)

    pago = pago_repository.obtener_por_tarea(db, tarea_id)
    if pago is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Esta tarea no tiene un pago registrado")
    return _pago_respuesta(pago)


def crear_pago_para_tarea(db: Session, tarea_id: int, monto: Decimal, usuario_actual: Usuario) -> PagoRespuesta:
    """
    Registra el valor a pagar/declarar de una tarea que todavía no tiene un
    Pago asociado — típicamente porque se creó desde el Calendario SRI
    (donde el monto no se conoce de antemano, se calcula durante la
    declaración) en vez de a mano con un monto ya definido. Cualquiera con
    acceso a la tarea (gerente o el trabajador asignado) puede registrarlo,
    porque normalmente es el trabajador quien recién calculó el valor.
    Es idempotente: si ya existe un Pago, se devuelve ese en vez de crear
    uno nuevo (evita duplicar por doble clic o reintento).
    """
    obtener_tarea_financiera_o_404(db, tarea_id, usuario_actual)

    try:
        monto = PagoCrear(monto=monto).monto
    except ValidationError:
        raise HTTPException(400, "El monto del cobro debe ser positivo, finito y tener como máximo dos decimales") from None
    existente = pago_repository.obtener_por_tarea(db, tarea_id)
    if existente:
        return _pago_respuesta(existente)

    pago = Pago(tarea_id=tarea_id, monto=monto, estado="pendiente")
    pago = pago_repository.guardar(db, pago)
    return _pago_respuesta(pago)


def registrar_recibo(db: Session, pago_id: int, datos: ReciboCrear, usuario_actual: Usuario) -> PagoRespuesta:
    """
    Anota dinero recibido por un pago: cuánto, quién lo recibió y en qué cuenta
    (Caja o un banco) quedó. Puede haber varios (abonos). Cada recibo es un
    ingreso del libro de movimientos, así que también cuenta en los saldos.
    """
    pago = pago_repository.obtener_por_id(db, pago_id)
    if pago is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")
    obtener_tarea_financiera_o_404(db, pago.tarea_id, usuario_actual)

    dinero_service.registrar_movimiento(
        db,
        MovimientoCrear(
            cuenta_id=datos.cuenta_id,
            tipo="ingreso",
            concepto="cobro",
            monto=datos.monto,
            fecha=datos.fecha,
            responsable_id=datos.responsable_id,
            pago_id=pago.id,
            observacion=datos.observacion,
        ),
        usuario_actual,
    )
    db.refresh(pago)
    return _pago_respuesta(pago)


def listar_pagos_visibles(
    db: Session,
    usuario_actual: Usuario,
    estado: str | None = None,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> list[PagoRespuesta]:
    """
    Gerente ve todos los pagos; Trabajador solo los de las tareas que tiene
    asignadas (un administrador nunca tiene tareas asignadas, así que
    naturalmente no ve ningún pago). fecha_desde/fecha_hasta filtran por
    fecha_pago, así que un pago pendiente (sin fecha_pago) nunca aparece
    cuando se filtra por fecha.
    """
    if usuario_actual.rol.codigo not in ("gerente", "trabajador"):
        return []
    if puede(usuario_actual, "confirmar_pagos"):
        pagos = pago_repository.obtener_todos(db, estado, fecha_desde, fecha_hasta)
    else:
        pagos = pago_repository.obtener_por_usuario_asignado(db, usuario_actual.id, estado, fecha_desde, fecha_hasta)
    return [_pago_respuesta(p) for p in pagos]


def marcar_pago(db: Session, pago_id: int, nuevo_estado: str, usuario_actual: Usuario) -> PagoRespuesta:
    pago = pago_repository.obtener_por_id(db, pago_id)
    if pago is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")

    # Reutiliza la regla de acceso: solo gerente o el trabajador asignado a la tarea
    tarea = obtener_tarea_financiera_o_404(db, pago.tarea_id, usuario_actual)

    if nuevo_estado == "pagado":
        # El pago solo queda confirmado como definitivo cuando el Gerente lo
        # verifica. El comprobante digital es opcional: también se reciben
        # pagos físicos. Confirmar no registra otro ingreso de dinero.
        if not puede(usuario_actual, "confirmar_pagos"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Solo el Gerente puede confirmar un pago como pagado.",
            )

    elif not puede(usuario_actual, "confirmar_pagos"):
        # Deshacer una confirmación exige el mismo permiso que confirmarla.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo el Gerente puede devolver un pago a pendiente.",
        )
    if pago.estado == nuevo_estado:
        return _pago_respuesta(pago)  # doble clic: no repite la fecha ni la notificación

    pago.estado = nuevo_estado
    pago.marcado_por_id = usuario_actual.id
    # Un pago pendiente no tiene fecha de pago: si la conservara, saldría en los reportes por fecha.
    pago.fecha_pago = datetime.now(timezone.utc) if nuevo_estado == "pagado" else None
    pago = pago_repository.guardar(db, pago)

    if nuevo_estado == "pagado":
        crear_notificacion(
            db,
            usuario_destino_id=tarea.asignado_por_id,
            tipo="pago_realizado",
            referencia_id=pago.id,
            referencia_tipo="pago",
            mensaje=f'Se registró el pago de la tarea "{tarea.titulo}" (${pago.monto})',
        )
    return _pago_respuesta(pago)


def subir_comprobante(db: Session, pago_id: int, archivo_url: str, usuario_actual: Usuario) -> ComprobanteRespuesta:
    pago = pago_repository.obtener_por_id(db, pago_id)
    if pago is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")

    obtener_tarea_financiera_o_404(db, pago.tarea_id, usuario_actual)

    comprobante = ComprobantePago(pago_id=pago_id, archivo_url=archivo_url, subido_por_id=usuario_actual.id)
    comprobante = pago_repository.guardar_comprobante(db, comprobante)
    return _comprobante_respuesta(comprobante)


def eliminar_comprobante(db: Session, pago_id: int, comprobante_id: int) -> None:
    """
    Solo el Gerente puede borrar comprobantes (se valida en el router): es el
    respaldo de un pago ya verificado, no algo que el trabajador que lo subió
    deba poder retirar unilateralmente.
    """
    comprobante = (
        db.query(ComprobantePago)
        .filter(ComprobantePago.id == comprobante_id, ComprobantePago.pago_id == pago_id)
        .first()
    )
    if comprobante is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comprobante no encontrado")

    eliminar_archivo(comprobante.archivo_url)
    db.delete(comprobante)
    db.commit()
