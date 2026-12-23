from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_gerente
from app.models.usuario import Usuario
from app.schemas.configuracion import ConfiguracionActualizar, ConfiguracionRespuesta
from app.services import configuracion_service

router = APIRouter(prefix="/api/v1/configuracion", tags=["Configuración del sistema"])


@router.get("", response_model=ConfiguracionRespuesta)
def obtener_configuracion(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    """
    Cualquier usuario autenticado puede leerla: el dashboard del Gerente la
    usa para mostrar 'Próximos Vencimientos (N días)' con el valor real
    configurado, en vez de un número fijo en el código.
    """
    return configuracion_service.obtener(db)


@router.put("", response_model=ConfiguracionRespuesta, dependencies=[Depends(requerir_gerente)])
def actualizar_configuracion(datos: ConfiguracionActualizar, db: Session = Depends(get_db)):
    return configuracion_service.actualizar(db, datos.dias_aviso_vencimiento)
