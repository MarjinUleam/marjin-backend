from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from decimal import Decimal
from typing import Literal
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import requerir_gerente
from app.services import resumen_gerente_service as servicio

router = APIRouter(prefix="/api/v1/resumen-gerente", tags=["Resumen de cobros"])


class MensualidadPrevista(BaseModel):
    cliente_id: int
    monto: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class PrepararMensualidades(BaseModel):
    anio: int = Field(ge=2000, le=2100)
    mes: int = Field(ge=1, le=12)
    clientes: list[MensualidadPrevista]


@router.get("")
def resumen(anio: int = Query(ge=2000, le=2100), mes: int = Query(ge=1, le=12),
            buscar: str = Query(default="", max_length=150), pagina: int = Query(default=1, ge=1),
            origen: Literal["honorarios", "extras"] = "honorarios",
            db: Session = Depends(get_db), usuario=Depends(requerir_gerente)):
    return jsonable_encoder(servicio.resumen(db, usuario, anio, mes, buscar, pagina, origen), custom_encoder={Decimal: str})


@router.post("/preparar-mensualidades")
def preparar(datos: PrepararMensualidades, db: Session = Depends(get_db), usuario=Depends(requerir_gerente)):
    return servicio.preparar_mensualidades(db, usuario, datos.anio, datos.mes, datos.clientes)
