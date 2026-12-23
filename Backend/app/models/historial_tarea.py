from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class HistorialTarea(Base):
    """
    Trazabilidad de una tarea: una fila por cada cosa que le pasó (se creó,
    se reasignó, cambió de estado, se marcaron los requisitos, se declaró...),
    con quién lo hizo y cuándo. Solo se agregan filas, nunca se editan ni se
    borran (salvo cuando se elimina la tarea completa).
    """

    __tablename__ = "historial_tarea"

    id = Column(Integer, primary_key=True, index=True)
    tarea_id = Column(Integer, ForeignKey("tareas.id", ondelete="CASCADE"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    # creada | editada | estado | requisitos_listos | declarada | reasignada
    accion = Column(String(30), nullable=False)
    detalle = Column(Text, nullable=True)
    fecha = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    usuario = relationship("Usuario")

    @property
    def usuario_nombre(self) -> str | None:
        return self.usuario.nombre if self.usuario else None
