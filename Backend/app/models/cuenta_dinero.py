from sqlalchemy import Boolean, Column, DateTime, Integer, Numeric, String, func

from app.core.database import Base


class CuentaDinero(Base):
    """
    Un lugar donde está el dinero de la gestoría: la Caja (dinero físico) o
    una cuenta bancaria. El saldo NO se guarda: se calcula como saldo_inicial
    + ingresos - egresos de sus movimientos (ver dinero_service), así nunca
    puede quedar desajustado respecto al libro de movimientos.
    """

    __tablename__ = "cuentas_dinero"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100), unique=True, nullable=False)
    tipo = Column(String(10), nullable=False)  # caja | banco
    numero = Column(String(50), nullable=True)  # número de cuenta (bancos)
    saldo_inicial = Column(Numeric(12, 2), nullable=False, default=0, server_default="0")
    # No se borran (los movimientos apuntan a ellas): se desactivan.
    activa = Column(Boolean, nullable=False, default=True, server_default="true")
    creada_en = Column(DateTime(timezone=True), server_default=func.now())
