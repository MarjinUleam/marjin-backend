from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class Mensaje(Base):
    """
    Mensajería interna 1 a 1. No hay tabla de "conversación" aparte: una
    conversación entre dos usuarios se arma agrupando sus mensajes por el
    id del otro participante (ver mensaje_service.listar_conversaciones) —
    a esta escala (un puñado de usuarios) es más simple que modelarlo con
    una tabla extra, y evita mantener sincronizados dos lados de la misma
    relación.
    """

    __tablename__ = "mensajes"

    id = Column(Integer, primary_key=True, index=True)
    remitente_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    destinatario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    contenido = Column(Text, nullable=False)
    fecha_envio = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    leido = Column(Boolean, nullable=False, default=False, index=True)

    remitente = relationship("Usuario", foreign_keys=[remitente_id])
    destinatario = relationship("Usuario", foreign_keys=[destinatario_id])
