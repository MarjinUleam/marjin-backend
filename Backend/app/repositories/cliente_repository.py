from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.models.cliente import Cliente

# ClienteRespuesta expone responsable_nombre/creador_nombre: sin precargarlas,
# cada fila listada dispara 2 queries extra (N+1) además de la principal.
_RELACIONES_PARA_LISTADO = (joinedload(Cliente.responsable), joinedload(Cliente.creador))


def obtener_todos(db: Session) -> list[Cliente]:
    return db.query(Cliente).options(*_RELACIONES_PARA_LISTADO).filter(Cliente.activo == True).all()  # noqa: E712


def obtener_por_responsable(db: Session, usuario_id: int) -> list[Cliente]:
    return (
        db.query(Cliente)
        .options(*_RELACIONES_PARA_LISTADO)
        .filter(or_(Cliente.usuario_responsable_id == usuario_id, Cliente.equipo_responsable.is_(True)), Cliente.activo.is_(True))
        .all()
    )


def obtener_por_id(db: Session, cliente_id: int) -> Cliente | None:
    return db.query(Cliente).filter(Cliente.id == cliente_id).first()


def guardar(db: Session, cliente: Cliente) -> Cliente:
    db.add(cliente)
    db.commit()
    db.refresh(cliente)
    return cliente
