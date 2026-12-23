from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class DocumentoAdjunto(Base):
    __tablename__ = "documentos_adjuntos"

    id = Column(Integer, primary_key=True, index=True)
    tarea_id = Column(Integer, ForeignKey("tareas.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    archivo_url = Column(String(500), nullable=False)
    nombre_original = Column(String(255), nullable=True)
    fecha_subida = Column(DateTime(timezone=True), server_default=func.now())

    usuario = relationship("Usuario")
