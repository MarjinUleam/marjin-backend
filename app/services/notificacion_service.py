from sqlalchemy.orm import Session

from app.models.notificacion import Notificacion


def crear_notificacion(
    db: Session,
    usuario_destino_id: int,
    tipo: str,
    referencia_id: int,
    referencia_tipo: str,
    mensaje: str,
) -> Notificacion:
    """
    Punto único desde donde se generan TODAS las notificaciones del sistema.
    Se llama desde otros services (tareas, pagos) cuando ocurre un evento
    relevante, nunca directamente desde un router.
    """
    # La columna admite 300 caracteres: un título y un motivo largos la superan juntos.
    if len(mensaje) > 300:
        mensaje = mensaje[:299] + "…"
    notificacion = Notificacion(
        usuario_destino_id=usuario_destino_id,
        tipo=tipo,
        referencia_id=referencia_id,
        referencia_tipo=referencia_tipo,
        mensaje=mensaje,
    )
    db.add(notificacion)
    db.commit()
    db.refresh(notificacion)

    return notificacion


def listar_notificaciones(db: Session, usuario_id: int, solo_no_leidas: bool = False) -> list[Notificacion]:
    query = db.query(Notificacion).filter(Notificacion.usuario_destino_id == usuario_id)
    if solo_no_leidas:
        query = query.filter(Notificacion.leida == False)  # noqa: E712
    return query.order_by(Notificacion.fecha_creacion.desc()).all()


def marcar_como_leida(db: Session, notificacion_id: int, usuario_id: int) -> Notificacion | None:
    notificacion = (
        db.query(Notificacion)
        .filter(Notificacion.id == notificacion_id, Notificacion.usuario_destino_id == usuario_id)
        .first()
    )
    if notificacion:
        notificacion.leida = True
        db.commit()
        db.refresh(notificacion)
    return notificacion


def eliminar_notificacion(db: Session, notificacion_id: int, usuario_id: int) -> bool:
    """
    Filtra por usuario_destino_id == usuario_id (igual que marcar_como_leida)
    para que nadie pueda borrar una notificación ajena solo adivinando su id.
    Devuelve False si no existía o no era del usuario, para que el router
    responda 404 en vez de un 204 engañoso.
    """
    notificacion = (
        db.query(Notificacion)
        .filter(Notificacion.id == notificacion_id, Notificacion.usuario_destino_id == usuario_id)
        .first()
    )
    if notificacion is None:
        return False
    db.delete(notificacion)
    db.commit()
    return True
