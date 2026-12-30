from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_gerente
from app.models.usuario import Usuario
from app.schemas.calendario import CrearTareaDesdeVencimientoRequest, GenerarVencimientosRequest, VencimientoRespuesta, MapaClientesRespuesta
from app.schemas.tarea import TareaRespuesta
from app.services import calendario_service, tarea_service
from app.services.mapa_clientes_service import mapa_clientes

router = APIRouter(prefix="/api/v1/vencimientos", tags=["Calendario SRI"])


@router.get("/mapa-clientes", response_model=MapaClientesRespuesta)
def obtener_mapa_clientes(
    dias: int = Query(default=30, ge=1, le=90),
    cliente_id: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return mapa_clientes(db, usuario, dias, cliente_id)


@router.get("", response_model=list[VencimientoRespuesta])
def listar_vencimientos(
    cliente_id: int | None = None,
    anio: int | None = None,
    tipo_declaracion: str | None = None,
    proximos_dias: int | None = Query(default=None, ge=0, le=730),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    """
    `proximos_dias` es un atajo para "todo lo que vence entre hoy y N días" —
    lo usa la pantalla de Calendario para la vista de alertas próximas.
    """
    desde = None
    hasta = None
    if proximos_dias is not None:
        desde = date.today()
        hasta = date.today() + timedelta(days=proximos_dias)

    return calendario_service.listar_vencimientos(
        db, usuario, cliente_id=cliente_id, anio=anio, tipo_declaracion=tipo_declaracion, desde=desde, hasta=hasta
    )


@router.post("/generar", dependencies=[Depends(requerir_gerente)])
def generar_vencimientos(datos: GenerarVencimientosRequest, db: Session = Depends(get_db)):
    """
    Genera (sin duplicar) las fechas de IVA/Retenciones mensual y, si aplica,
    Impuesto a la Renta anual, para un cliente puntual o para todos. Se llama
    automáticamente al crear/editar un cliente con RUC, pero también queda
    disponible aquí para regenerar en bloque (ej. backfill del año próximo).
    """
    total = calendario_service.generar_vencimientos(db, datos.anio, datos.cliente_id)
    return {"generados": total}


@router.post("/{vencimiento_id}/crear-tarea", response_model=TareaRespuesta, status_code=201)
def crear_tarea_desde_vencimiento(
    vencimiento_id: int,
    datos: CrearTareaDesdeVencimientoRequest,
    db: Session = Depends(get_db),
    usuario_actual: Usuario = Depends(get_current_user),
):
    """
    Convierte un vencimiento en una tarea asignada (por defecto, al
    responsable actual del cliente). El trabajador la ve en su lista de
    tareas igual que cualquier otra, con la fecha límite ya cargada.
    """
    return tarea_service.crear_tarea_desde_vencimiento(db, vencimiento_id, usuario_actual, datos.usuario_asignado_id)
