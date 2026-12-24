from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, Numeric, Text, UniqueConstraint, func
from sqlalchemy.orm import relationship

from app.core.database import Base


class CuadreCaja(Base):
    """
    El cuadre de UNA cuenta en UN día: cuánto se contó de verdad frente a
    cuánto decía el libro de movimientos en ese momento (saldo_sistema).

    No toca los saldos: solo deja constancia. Volver a cuadrar el mismo día
    reemplaza el registro (el cambio queda en auditoría).
    """

    __tablename__ = "cuadres_caja"
    __table_args__ = (UniqueConstraint("cuenta_id", "fecha", name="uq_cuadres_caja_cuenta_fecha"),)

    id = Column(Integer, primary_key=True, index=True)
    cuenta_id = Column(Integer, ForeignKey("cuentas_dinero.id"), nullable=False)
    fecha = Column(Date, nullable=False, index=True)
    saldo_sistema = Column(Numeric(12, 2), nullable=False)
    saldo_contado = Column(Numeric(12, 2), nullable=False)
    observacion = Column(Text, nullable=True)
    # Nulo si esa persona se elimina: el cuadre se conserva.
    registrado_por_id = Column(Integer, ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    actualizado_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    registrado_por = relationship("Usuario")
