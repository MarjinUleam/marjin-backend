from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class RecursoCompartido(Base):
    __tablename__ = "recurso_compartido"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(200), nullable=False)
    archivo_url = Column(String(500), nullable=False)
    subido_por_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    fecha = Column(DateTime(timezone=True), server_default=func.now())

    permisos = relationship("PermisoRecurso", back_populates="recurso")


class PermisoRecurso(Base):
    __tablename__ = "permiso_recurso"
    __table_args__ = (UniqueConstraint("recurso_id", "usuario_id", name="uq_recurso_usuario"),)

    id = Column(Integer, primary_key=True, index=True)
    recurso_id = Column(Integer, ForeignKey("recurso_compartido.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    tipo_permiso = Column(String(20), nullable=False)  # "lectura" | "edicion"

    recurso = relationship("RecursoCompartido", back_populates="permisos")
    usuario = relationship("Usuario")
