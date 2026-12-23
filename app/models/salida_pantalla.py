from sqlalchemy import Column, DateTime, ForeignKey, Integer, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class SalidaPantalla(Base):
    """
    Un registro por cada vez que un trabajador pierde el foco de la ventana
    de Marjin estando en modo kiosko (ver `main.js` del escritorio: solo se
    activa para el rol trabajador). Es autorreportado por el propio cliente
    de escritorio al recuperar el foco — no bloquea nada, solo le da al
    Gerente visibilidad de cuánto tiempo pasó cada trabajador fuera de la
    app (ver el resumen de hoy en Rendimiento del equipo).
    """
    __tablename__ = "salidas_pantalla"

    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, index=True)
    fecha = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    duracion_segundos = Column(Integer, nullable=False)

    usuario = relationship("Usuario")
