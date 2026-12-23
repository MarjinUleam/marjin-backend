from sqlalchemy import Boolean, Column, Integer, String

from app.core.database import Base


class SitioPermitido(Base):
    """
    Lista blanca de sitios web que Gerente y Trabajador pueden abrir dentro
    del navegador integrado de la app (pantalla "Navegador"). Solo el
    Administrador la administra — nadie más puede navegar a una URL que no
    esté en esta tabla, ese bloqueo se aplica en el proceso principal de
    Electron (ver main.js) comparando el dominio de destino contra estos
    registros, no solo ocultando la opción en la interfaz.
    """
    __tablename__ = "sitios_permitidos"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100), nullable=False)
    url = Column(String(500), nullable=False)
    activo = Column(Boolean, nullable=False, default=True)
