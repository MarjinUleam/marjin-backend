from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.rol import Rol
from pydantic import BaseModel

router = APIRouter(prefix="/api/v1/roles", tags=["Roles"])


class RolRespuesta(BaseModel):
    id: int
    nombre: str
    # Identificador fijo ("gerente"/"administrador"/"trabajador"): lo que el
    # frontend debe usar para lógica (branching por rol, etiquetaRol), nunca
    # `nombre`, que es solo la etiqueta libre para mostrar en pantalla.
    codigo: str

    class Config:
        from_attributes = True


@router.get("", response_model=list[RolRespuesta])
def listar_roles(db: Session = Depends(get_db), usuario=Depends(get_current_user)):
    return db.query(Rol).all()
