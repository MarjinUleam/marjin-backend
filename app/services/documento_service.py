from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.storage import eliminar_archivo
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.historial_tarea import HistorialTarea
from app.models.usuario import Usuario
from app.services.tarea_service import obtener_tarea_o_404


def listar_documentos_de_tarea(db: Session, tarea_id: int, usuario_actual: Usuario) -> list[DocumentoAdjunto]:
    obtener_tarea_o_404(db, tarea_id, usuario_actual)  # valida acceso
    return db.query(DocumentoAdjunto).filter(DocumentoAdjunto.tarea_id == tarea_id).all()


def subir_documento(
    db: Session, tarea_id: int, archivo_url: str, nombre_original: str, usuario_actual: Usuario
) -> DocumentoAdjunto:
    obtener_tarea_o_404(db, tarea_id, usuario_actual)  # valida acceso

    if nombre_original and len(nombre_original) > 255:  # se recorta por delante para conservar la extensión
        nombre_original = "…" + nombre_original[-254:]
    documento = DocumentoAdjunto(
        tarea_id=tarea_id,
        usuario_id=usuario_actual.id,
        archivo_url=archivo_url,
        nombre_original=nombre_original,
    )
    db.add(documento)
    db.add(HistorialTarea(tarea_id=tarea_id, usuario_id=usuario_actual.id,
        accion="documento", detalle=f"Documento adjuntado: {nombre_original or 'archivo'}"))
    db.commit()
    db.refresh(documento)
    return documento


def eliminar_documento(db: Session, tarea_id: int, documento_id: int, usuario_actual: Usuario) -> None:
    obtener_tarea_o_404(db, tarea_id, usuario_actual)  # valida acceso a la tarea

    documento = (
        db.query(DocumentoAdjunto)
        .filter(DocumentoAdjunto.id == documento_id, DocumentoAdjunto.tarea_id == tarea_id)
        .first()
    )
    if documento is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Documento no encontrado")

    # Solo quien lo subió o el Gerente puede borrarlo — tener acceso a la
    # tarea (ya validado arriba) no alcanza, si no cualquiera con la tarea
    # asignada podría borrar documentos que subió otra persona.
    if usuario_actual.rol.codigo != "gerente" and documento.usuario_id != usuario_actual.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo quien subió el documento o el Gerente puede borrarlo",
        )

    eliminar_archivo(documento.archivo_url)
    db.add(HistorialTarea(tarea_id=tarea_id, usuario_id=usuario_actual.id,
        accion="documento", detalle=f"Documento eliminado: {documento.nombre_original or 'archivo'}"))
    db.delete(documento)
    db.commit()
