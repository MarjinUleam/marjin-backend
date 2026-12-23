from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import relationship

from app.core.database import Base


class Rol(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    # Etiqueta libre para mostrar en pantalla — se puede renombrar sin romper
    # nada (ver `codigo`).
    nombre = Column(String(50), unique=True, nullable=False)
    # Identificador interno FIJO: "gerente" | "administrador" | "trabajador".
    # Todo el código (permisos en el backend, navegación y visibilidad en los
    # frontends) compara contra esto, nunca contra `nombre` — así, renombrar
    # el rol en la base de datos (cambiar cómo se ve) no requiere tocar
    # ninguna lógica de negocio en ningún lado. No se edita desde ninguna UI;
    # solo existen estos 3 valores y no se prevén más.
    codigo = Column(String(50), unique=True, nullable=False)

    usuarios = relationship("Usuario", back_populates="rol")
