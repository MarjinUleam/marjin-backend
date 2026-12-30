import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.core.deps import requerir_administrador, requerir_gerente_o_administrador
from app.core.fechas import validar_fecha_nacimiento
from app.core.identificacion import es_cedula_valida
from app.core.security import hash_password
from app.core.validaciones import validar_celular, validar_nombre_persona
from app.models.auditoria import Auditoria
from app.models.cliente import Cliente
from app.models.comentario_tarea import ComentarioTarea
from app.models.dispositivo import ConfiguracionLocal, Dispositivo, SesionSync
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.notificacion import Notificacion
from app.models.pago import ComprobantePago, Pago
from app.models.recurso_compartido import PermisoRecurso, RecursoCompartido
from app.models.rol import Rol
from app.models.tarea import Tarea
from app.models.usuario import Usuario
from app.schemas.usuario import (
    UsuarioCrear,
    UsuarioCrearRespuesta,
    UsuarioEditar,
    UsuarioReasignarTodo,
    UsuarioRespuesta,
)

router = APIRouter(prefix="/api/v1/usuarios", tags=["Usuarios"])


def _validar_cedula(cedula: str | None) -> None:
    if not es_cedula_valida(cedula):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="La cédula ingresada no es válida")


def _validar_datos_unicos(db: Session, *, email: str | None = None, cedula: str | None = None, excepto_id: int | None = None) -> None:
    otros = db.query(Usuario.id).filter(Usuario.id != excepto_id) if excepto_id else db.query(Usuario.id)
    if email is not None and otros.filter(func.lower(Usuario.email) == email.lower()).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ese correo ya está registrado")
    if cedula is not None and otros.filter(Usuario.cedula == cedula).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Esa cédula ya está registrada")


def _validar_rol(db: Session, rol_id: int) -> None:
    if db.get(Rol, rol_id) is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="El rol elegido no existe")


def _validar_nuevo_responsable(db: Session, usuario_id: int, nuevo: Usuario) -> None:
    """Quien recibe clientes o tareas debe poder trabajar con ellos; el Administrador no los ve."""
    if nuevo.rol.codigo in ("gerente", "trabajador"):
        return
    if (
        db.query(Cliente.id).filter(Cliente.usuario_responsable_id == usuario_id).first()
        or db.query(Tarea.id).filter(Tarea.usuario_asignado_id == usuario_id).first()
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Elige a un gerente o trabajador: un administrador no maneja clientes ni tareas",
        )


ROLES_PROTEGIDOS_DE_QUEDAR_EN_CERO = {
    "gerente": "Gerente",
    "administrador": "Administrador",
}


def _validar_no_es_el_unico_activo_del_rol(db: Session, usuario: Usuario, accion: str) -> None:
    """
    Bloquea desactivar/eliminar/cambiar de rol al último Gerente o al último
    Administrador activo del sistema. Sin esta validación, el Administrador
    (que es quien administra TODAS las cuentas, incluidas las de Gerente y
    las de otros Administradores) podría dejar a la empresa sin nadie que
    pueda operar el negocio, o sin nadie que pueda volver a administrar
    usuarios — en ambos casos, sin forma de recuperarlo salvo acceso directo
    a la base de datos.
    """
    codigo_rol = usuario.rol.codigo
    etiqueta = ROLES_PROTEGIDOS_DE_QUEDAR_EN_CERO.get(codigo_rol)
    if etiqueta is None:
        return
    activos_de_ese_rol = (
        db.query(Usuario)
        .join(Usuario.rol)
        .filter(Usuario.activo == True, Usuario.rol.has(codigo=codigo_rol))  # noqa: E712
        .count()
    )
    if activos_de_ese_rol <= 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No se puede {accion} al único {etiqueta} activo del sistema. "
            f"Crea o activa otro usuario con rol {etiqueta} antes de continuar.",
        )


@router.get("", response_model=list[UsuarioRespuesta])
def listar_usuarios(db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_gerente_o_administrador)):
    """
    El Gerente necesita esta lista (de solo lectura) para asignar tareas y
    reasignar clientes por nombre; solo el Administrador puede modificarla
    (crear, editar, activar/desactivar, eliminar — ver el resto de rutas).
    """
    return db.query(Usuario).options(joinedload(Usuario.rol)).all()


@router.post("", response_model=UsuarioCrearRespuesta, status_code=201)
def crear_usuario(datos: UsuarioCrear, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_administrador)):
    """
    Genera una contraseña temporal y la muestra al Administrador una sola
    vez para entregarla a la persona. Deberá cambiarla al iniciar sesión.
    """
    datos.email = datos.email.lower()
    validar_nombre_persona(datos.nombre)
    _validar_cedula(datos.cedula)
    validar_celular(datos.numero_telefonico)
    _validar_datos_unicos(db, email=datos.email, cedula=datos.cedula)
    _validar_rol(db, datos.rol_id)
    validar_fecha_nacimiento(datos.fecha_nacimiento)

    password_temporal = secrets.token_urlsafe(9)

    usuario = Usuario(
        **datos.model_dump(),
        password_hash=hash_password(password_temporal),
        debe_cambiar_password=True,
    )
    db.add(usuario)
    db.flush()
    db.refresh(usuario)
    if usuario.rol.codigo != "trabajador":
        usuario.permisos = []
    db.commit()
    db.refresh(usuario)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="crear", tabla_afectada="usuarios",
        registro_id=usuario.id, detalle=f"Se creó al usuario {usuario.nombre}",
    ))
    db.commit()

    return UsuarioCrearRespuesta(
        **UsuarioRespuesta.model_validate(usuario).model_dump(),
        password_temporal=password_temporal,
    )


@router.put("/{usuario_id}", response_model=UsuarioRespuesta)
def editar_usuario(usuario_id: int, datos: UsuarioEditar, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_administrador)):
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    # Si se está cambiando el rol de alguien que hoy es Gerente o Administrador,
    # hay que asegurarse de que no sea el último activo de ese rol (si no,
    # nadie más podría operar el negocio o administrar el sistema). La función
    # no hace nada si el rol actual del usuario no es uno de esos dos.
    if datos.rol_id is not None and datos.rol_id != usuario.rol_id:
        _validar_no_es_el_unico_activo_del_rol(db, usuario, "cambiar el rol de")

    datos_dict = datos.model_dump(exclude_unset=True)
    if "email" in datos_dict:
        datos_dict["email"] = datos_dict["email"].lower()
    if "rol_id" in datos_dict and datos_dict["rol_id"] != usuario.rol_id:
        _validar_rol(db, datos_dict["rol_id"])
    # Solo si cambia: una cuenta antigua con cédula inválida debe poder editarse.
    if "nombre" in datos_dict and datos_dict["nombre"] != usuario.nombre:
        validar_nombre_persona(datos_dict["nombre"])
    if "numero_telefonico" in datos_dict and datos_dict["numero_telefonico"] != usuario.numero_telefonico:
        validar_celular(datos_dict["numero_telefonico"])
    if "cedula" in datos_dict and datos_dict["cedula"] != usuario.cedula:
        _validar_cedula(datos_dict["cedula"])
    if "fecha_nacimiento" in datos_dict and datos_dict["fecha_nacimiento"] != usuario.fecha_nacimiento:
        validar_fecha_nacimiento(datos_dict["fecha_nacimiento"])
    _validar_datos_unicos(db, email=datos_dict.get("email"), cedula=datos_dict.get("cedula"), excepto_id=usuario.id)

    if "password" in datos_dict:
        password_plano = datos_dict.pop("password")
        if password_plano:
            usuario.password_hash = hash_password(password_plano)
            # Si el Administrador resetea la contraseña de otra cuenta, esa
            # persona debe cambiarla ella misma en su próximo login (nadie
            # más que ella debería conocer su contraseña real por mucho tiempo).
            usuario.debe_cambiar_password = True

    if datos_dict.get("permisos") is None:
        datos_dict.pop("permisos", None)
    permisos_anteriores = sorted(usuario.permisos or [])
    for campo, valor in datos_dict.items():
        setattr(usuario, campo, valor)
    # Los permisos son del rol Trabajador: al cambiar de rol se retiran.
    db.flush()
    db.refresh(usuario)
    if usuario.rol.codigo != "trabajador":
        usuario.permisos = []
    permisos_nuevos = sorted(usuario.permisos or [])

    db.commit()
    db.refresh(usuario)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="editar", tabla_afectada="usuarios",
        registro_id=usuario.id, detalle=f"Se editó al usuario {usuario.nombre}" + (
            f". Permisos: {', '.join(permisos_nuevos) or 'ninguno'}" if permisos_nuevos != permisos_anteriores else ""
        ),
    ))
    db.commit()
    return usuario


@router.patch("/{usuario_id}/desactivar", response_model=UsuarioRespuesta)
def desactivar_usuario(usuario_id: int, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_administrador)):
    """
    Antes de desactivar, en el flujo real de la app de escritorio se debe
    forzar la reasignación de los clientes de este usuario (ver endpoint
    PATCH /clientes/{id}/reasignar). Aquí solo se marca inactivo.
    """
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.id == usuario_actual.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes desactivar tu propia cuenta")
    _validar_no_es_el_unico_activo_del_rol(db, usuario, "desactivar")

    usuario.activo = False
    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="editar", tabla_afectada="usuarios",
        registro_id=usuario.id, detalle=f"Se desactivó al usuario {usuario.nombre}",
    ))
    db.commit()
    db.refresh(usuario)
    return usuario


@router.patch("/{usuario_id}/activar", response_model=UsuarioRespuesta)
def activar_usuario(usuario_id: int, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_administrador)):
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    usuario.activo = True
    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="editar", tabla_afectada="usuarios",
        registro_id=usuario.id, detalle=f"Se activó al usuario {usuario.nombre}",
    ))
    db.commit()
    db.refresh(usuario)
    return usuario


@router.patch("/{usuario_id}/reasignar", status_code=status.HTTP_200_OK)
def reasignar_todo_usuario(
    usuario_id: int,
    datos: UsuarioReasignarTodo,
    db: Session = Depends(get_db),
    usuario_actual: Usuario = Depends(requerir_administrador),
):
    """
    Reasigna en bloque todos los clientes y tareas de un usuario hacia otro.
    Se usa como paso previo a eliminar_usuario cuando este falla porque el
    usuario todavía tiene clientes o tareas asignadas.
    """
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if datos.nuevo_responsable_id == usuario_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Elige un usuario distinto al que quieres eliminar",
        )

    nuevo_responsable = db.query(Usuario).filter(Usuario.id == datos.nuevo_responsable_id).first()
    if nuevo_responsable is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El usuario destino no existe")
    if not nuevo_responsable.activo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes reasignar a un usuario inactivo")
    _validar_nuevo_responsable(db, usuario_id, nuevo_responsable)

    clientes_reasignados = (
        db.query(Cliente)
        .filter(Cliente.usuario_responsable_id == usuario_id)
        .update({Cliente.usuario_responsable_id: datos.nuevo_responsable_id})
    )
    tareas_reasignadas = (
        db.query(Tarea)
        .filter(Tarea.usuario_asignado_id == usuario_id)
        .update({Tarea.usuario_asignado_id: datos.nuevo_responsable_id})
    )

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="reasignar", tabla_afectada="usuarios",
        registro_id=usuario_id,
        detalle=(
            f"Se reasignaron {clientes_reasignados} clientes y {tareas_reasignadas} tareas "
            f"de {usuario.nombre} a {nuevo_responsable.nombre}"
        ),
    ))
    db.commit()

    return {"clientes_reasignados": clientes_reasignados, "tareas_reasignadas": tareas_reasignadas}


@router.post("/{usuario_id}/eliminar-forzado", status_code=status.HTTP_200_OK)
def eliminar_usuario_forzado(
    usuario_id: int,
    datos: UsuarioReasignarTodo,
    db: Session = Depends(get_db),
    usuario_actual: Usuario = Depends(requerir_administrador),
):
    """
    Elimina a un usuario de forma permanente aunque tenga historial asociado
    (a diferencia de eliminar_usuario, que bloquea ante cualquier registro
    relacionado). Dos tipos de dato distintos:
      - Lo que sigue siendo información de negocio útil (clientes, tareas,
        comentarios, documentos, recursos compartidos, comprobantes de pago)
        se REASIGNA a `nuevo_responsable_id`.
      - Lo que es propio e intransferible de este usuario y perdería sentido
        o falsearía el historial si se reasignara (auditoría, notificaciones,
        dispositivos/sesiones, permisos sobre recursos) se BORRA en cascada.
    Es una acción irreversible: se pierde el rastro de auditoría de este usuario.
    """
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.id == usuario_actual.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes eliminar tu propia cuenta")
    _validar_no_es_el_unico_activo_del_rol(db, usuario, "eliminar")

    if datos.nuevo_responsable_id == usuario_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Elige un usuario distinto al que quieres eliminar",
        )

    nuevo_responsable = db.query(Usuario).filter(Usuario.id == datos.nuevo_responsable_id).first()
    if nuevo_responsable is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="El usuario destino no existe")
    if not nuevo_responsable.activo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes reasignar a un usuario inactivo")
    _validar_nuevo_responsable(db, usuario_id, nuevo_responsable)

    nombre_usuario = usuario.nombre
    nid = datos.nuevo_responsable_id

    try:
        # --- Reasignable: sigue siendo información de negocio útil ---
        db.query(Cliente).filter(Cliente.usuario_responsable_id == usuario_id).update(
            {Cliente.usuario_responsable_id: nid}, synchronize_session=False
        )
        db.query(Cliente).filter(Cliente.creado_por_id == usuario_id).update(
            {Cliente.creado_por_id: nid}, synchronize_session=False
        )
        db.query(Tarea).filter(Tarea.usuario_asignado_id == usuario_id).update(
            {Tarea.usuario_asignado_id: nid}, synchronize_session=False
        )
        db.query(Tarea).filter(Tarea.asignado_por_id == usuario_id).update(
            {Tarea.asignado_por_id: nid}, synchronize_session=False
        )
        db.query(ComentarioTarea).filter(ComentarioTarea.usuario_id == usuario_id).update(
            {ComentarioTarea.usuario_id: nid}, synchronize_session=False
        )
        db.query(DocumentoAdjunto).filter(DocumentoAdjunto.usuario_id == usuario_id).update(
            {DocumentoAdjunto.usuario_id: nid}, synchronize_session=False
        )
        db.query(RecursoCompartido).filter(RecursoCompartido.subido_por_id == usuario_id).update(
            {RecursoCompartido.subido_por_id: nid}, synchronize_session=False
        )
        db.query(ComprobantePago).filter(ComprobantePago.subido_por_id == usuario_id).update(
            {ComprobantePago.subido_por_id: nid}, synchronize_session=False
        )

        # --- Intransferible sin falsear el historial: se limpia o se borra ---
        db.query(Pago).filter(Pago.marcado_por_id == usuario_id).update(
            {Pago.marcado_por_id: None}, synchronize_session=False
        )

        dispositivo_ids = [
            fila.id for fila in db.query(Dispositivo.id).filter(Dispositivo.usuario_id == usuario_id).all()
        ]
        if dispositivo_ids:
            db.query(ConfiguracionLocal).filter(ConfiguracionLocal.dispositivo_id.in_(dispositivo_ids)).delete(
                synchronize_session=False
            )
            db.query(SesionSync).filter(SesionSync.dispositivo_id.in_(dispositivo_ids)).delete(
                synchronize_session=False
            )
        db.query(SesionSync).filter(SesionSync.usuario_id == usuario_id).delete(synchronize_session=False)
        db.query(Dispositivo).filter(Dispositivo.usuario_id == usuario_id).delete(synchronize_session=False)

        db.query(PermisoRecurso).filter(PermisoRecurso.usuario_id == usuario_id).delete(synchronize_session=False)
        db.query(Notificacion).filter(Notificacion.usuario_destino_id == usuario_id).delete(synchronize_session=False)
        db.query(Auditoria).filter(Auditoria.usuario_id == usuario_id).delete(synchronize_session=False)

        db.delete(usuario)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se pudo completar el borrado forzado: hay datos relacionados con este usuario que el "
            "sistema no sabe limpiar automáticamente. Revisa los registros del servidor para identificar cuáles.",
        )

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="eliminar", tabla_afectada="usuarios",
        registro_id=usuario_id,
        detalle=(
            f"Se eliminó de forma forzada al usuario {nombre_usuario}: se reasignó su historial de negocio "
            f"a {nuevo_responsable.nombre} y se borraron permanentemente su auditoría, notificaciones, "
            f"dispositivos y permisos."
        ),
    ))
    db.commit()

    return {"message": f"Usuario {nombre_usuario} eliminado permanentemente (borrado forzado)"}


@router.delete("/{usuario_id}", status_code=status.HTTP_200_OK)
def eliminar_usuario(usuario_id: int, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_administrador)):
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.id == usuario_actual.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No puedes eliminar tu propia cuenta")
    _validar_no_es_el_unico_activo_del_rol(db, usuario, "eliminar")

    nombre_usuario = usuario.nombre
    try:
        db.delete(usuario)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No se puede eliminar este usuario porque tiene clientes, tareas u otro historial relacionado "
            "(pagos, documentos, comentarios, auditoría). Reasigna sus clientes y tareas, o desactiva la cuenta si el bloqueo persiste.",
        )
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Ocurrió un error interno inesperado al eliminar el usuario. Intenta de nuevo o revisa los "
            "registros del servidor si el problema persiste.",
        )

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="eliminar", tabla_afectada="usuarios",
        registro_id=usuario_id, detalle=f"Se eliminó permanentemente al usuario {nombre_usuario}",
    ))
    db.commit()
    return {"message": "Usuario eliminado correctamente"}
