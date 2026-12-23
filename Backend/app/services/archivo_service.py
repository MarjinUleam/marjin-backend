from sqlalchemy.orm import Session, joinedload

from app.core.security import agregar_token_a_url
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.pago import ComprobantePago, Pago
from app.models.recurso_compartido import RecursoCompartido
from app.models.tarea import Tarea
from app.models.usuario import Usuario
from app.schemas.archivo import ArchivoRespuesta


def listar_archivos(db: Session, tipo: str | None = None, usuario_id: int | None = None) -> list[ArchivoRespuesta]:
    """
    Junta documentos de tareas, comprobantes de pago y recursos compartidos
    en una sola lista ordenada por fecha, para la pantalla de Archivos del
    Gerente. Es de solo lectura: cada archivo se sigue subiendo desde su
    pantalla original (detalle de tarea, pagos, o esta misma para recursos).

    Antes esto hacía SELECT * de TODOS los usuarios y TODAS las tareas del
    sistema (sin filtrar) solo para armar diccionarios de nombres, más 3
    queries lazy extra por cada comprobante (pago -> tarea -> cliente). Ahora
    son siempre 5 queries fijas sin importar cuántas filas haya.
    """
    documentos_q = db.query(DocumentoAdjunto)
    if usuario_id is not None:
        documentos_q = documentos_q.filter(DocumentoAdjunto.usuario_id == usuario_id)
    documentos = documentos_q.all()

    comprobantes_q = db.query(ComprobantePago).options(
        joinedload(ComprobantePago.pago).joinedload(Pago.tarea).joinedload(Tarea.cliente)
    )
    if usuario_id is not None:
        comprobantes_q = comprobantes_q.filter(ComprobantePago.subido_por_id == usuario_id)
    comprobantes = comprobantes_q.all()

    recursos_q = db.query(RecursoCompartido)
    if usuario_id is not None:
        recursos_q = recursos_q.filter(RecursoCompartido.subido_por_id == usuario_id)
    recursos = recursos_q.all()

    ids_tareas = {d.tarea_id for d in documentos}
    tareas_por_id = (
        {t.id: t for t in db.query(Tarea).options(joinedload(Tarea.cliente)).filter(Tarea.id.in_(ids_tareas)).all()}
        if ids_tareas
        else {}
    )

    ids_usuarios = {d.usuario_id for d in documentos} | {c.subido_por_id for c in comprobantes} | {r.subido_por_id for r in recursos}
    nombres_usuarios = (
        {u.id: u.nombre for u in db.query(Usuario).filter(Usuario.id.in_(ids_usuarios)).all()} if ids_usuarios else {}
    )

    archivos: list[ArchivoRespuesta] = []

    for d in documentos:
        tarea = tareas_por_id.get(d.tarea_id)
        archivos.append(ArchivoRespuesta(
            id=f"documento-{d.id}",
            tipo="documento_tarea",
            nombre=d.nombre_original or "Documento adjunto",
            archivo_url=agregar_token_a_url(d.archivo_url),
            subido_por_id=d.usuario_id,
            subido_por_nombre=nombres_usuarios.get(d.usuario_id),
            fecha=d.fecha_subida,
            tarea_id=d.tarea_id,
            tarea_titulo=tarea.titulo if tarea else None,
            cliente_nombre=tarea.cliente_nombre if tarea else None,
        ))

    for c in comprobantes:
        pago = c.pago
        archivos.append(ArchivoRespuesta(
            id=f"comprobante-{c.id}",
            tipo="comprobante_pago",
            nombre=f"Comprobante de pago #{c.pago_id}",
            archivo_url=agregar_token_a_url(c.archivo_url),
            subido_por_id=c.subido_por_id,
            subido_por_nombre=nombres_usuarios.get(c.subido_por_id),
            fecha=c.fecha_subida,
            pago_id=c.pago_id,
            tarea_id=pago.tarea_id if pago else None,
            tarea_titulo=pago.tarea_titulo if pago else None,
            cliente_nombre=pago.cliente_nombre if pago else None,
        ))

    for r in recursos:
        archivos.append(ArchivoRespuesta(
            id=f"recurso-{r.id}",
            tipo="recurso_compartido",
            nombre=r.nombre,
            archivo_url=agregar_token_a_url(r.archivo_url),
            subido_por_id=r.subido_por_id,
            subido_por_nombre=nombres_usuarios.get(r.subido_por_id),
            fecha=r.fecha,
            recurso_id=r.id,
        ))

    if tipo:
        archivos = [a for a in archivos if a.tipo == tipo]

    archivos.sort(key=lambda a: a.fecha, reverse=True)
    return archivos
