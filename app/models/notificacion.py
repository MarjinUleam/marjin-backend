from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Notificacion(Base):
    __tablename__ = "notificaciones"

    id = Column(Integer, primary_key=True, index=True)
    usuario_destino_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    tipo = Column(String(50), nullable=False)
    # tarea_asignada | tarea_completada | tarea_por_vencer | pago_pendiente |
    # pago_realizado | vencimiento_sri_proximo
    referencia_id = Column(Integer, nullable=False)
    referencia_tipo = Column(String(20), nullable=False)  # tarea | pago | vencimiento_sri
    mensaje = Column(String(300), nullable=False)
    leida = Column(Boolean, nullable=False, default=False, index=True)
    fecha_creacion = Column(DateTime(timezone=True), server_default=func.now())

    usuario = relationship("Usuario")
