from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Formulario(Base):
    __tablename__ = "formulario"

    id = Column(Integer, primary_key=True, index=True)
    tarea_id = Column(Integer, ForeignKey("tareas.id"), nullable=False, index=True)
    tipo = Column(String(100), nullable=False)
    fecha_generacion = Column(DateTime(timezone=True), server_default=func.now())

    detalles = relationship("FormularioDetalle", back_populates="formulario")


class FormularioDetalle(Base):
    __tablename__ = "formulario_detalle"

    id = Column(Integer, primary_key=True, index=True)
    formulario_id = Column(Integer, ForeignKey("formulario.id"), nullable=False, index=True)
    campo = Column(String(100), nullable=False)
    valor = Column(Text, nullable=True)

    formulario = relationship("Formulario", back_populates="detalles")
