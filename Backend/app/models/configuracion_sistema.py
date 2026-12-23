from sqlalchemy import Column, Integer

from app.core.database import Base


class ConfiguracionSistema(Base):
    """
    Fila única (id=1) con ajustes globales del sistema, editables por el
    Gerente desde Configuración. No hay una fila por usuario/cliente a
    propósito: son ajustes de negocio compartidos por toda la gestoría, no
    preferencias personales.
    """

    __tablename__ = "configuracion_sistema"

    id = Column(Integer, primary_key=True)
    # Con cuántos días de anticipación se avisa de un vencimiento SRI
    # próximo (usado por app/jobs/vencimientos_sri_job.py y por el KPI
    # "Próximos Vencimientos" del dashboard del Gerente).
    dias_aviso_vencimiento = Column(Integer, nullable=False, default=5)
