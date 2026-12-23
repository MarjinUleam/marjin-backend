from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class ComentarioTarea(Base):
    __tablename__ = "comentarios_tarea"

    id = Column(Integer, primary_key=True, index=True)
    tarea_id = Column(Integer, ForeignKey("tareas.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    comentario = Column(Text, nullable=False)
    fecha = Column(DateTime(timezone=True), server_default=func.now())

    usuario = relationship("Usuario")

    @property
    def usuario_nombre(self) -> str | None:
        return self.usuario.nombre if self.usuario else None