"""
Reglas para los textos que escribe una persona y mensajes de error legibles.

Los límites de longitud coinciden con las columnas de la base: SQLite no los
aplica, pero PostgreSQL rechaza el dato y la API respondería con un error 500.
El escritorio aplica las mismas reglas (src/js/validaciones.js).
"""
import re
from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from pydantic import AfterValidator, BeforeValidator, StringConstraints


def _vacio_a_nulo(valor):
    return (valor.strip() or None) if isinstance(valor, str) else valor


def texto_obligatorio(maximo: int, minimo: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=minimo, max_length=maximo)]


def texto_opcional(maximo: int):
    return Annotated[
        Annotated[str, StringConstraints(max_length=maximo)] | None,
        BeforeValidator(_vacio_a_nulo),
    ]


def _validar_password(valor: str) -> str:
    if not valor.strip():
        raise ValueError("La contraseña no puede estar formada solo por espacios")
    # bcrypt ignora en silencio lo que pasa de 72 bytes.
    if len(valor.encode("utf-8")) > 72:
        raise ValueError("La contraseña es demasiado larga (máximo 72 caracteres)")
    return valor


Password = Annotated[str, StringConstraints(min_length=6), AfterValidator(_validar_password)]


def exigir_no_nulos(modelo, *campos: str):
    """Al editar, omitir un campo lo deja igual; enviarlo vacío no puede borrar un dato obligatorio."""
    for campo in campos:
        if campo in modelo.model_fields_set and getattr(modelo, campo) is None:
            raise ValueError(f"{etiqueta_campo(campo)}: es obligatorio")
    return modelo


# --- Reglas que se revisan en el servicio, solo cuando el dato cambia: un
# registro antiguo que no las cumple debe poder editarse. ---------------------


def validar_nombre_persona(nombre: str) -> None:
    # Letras de cualquier idioma, espacios, apóstrofo, guion y punto (D'Angelo, Agüero, Ma. José).
    if len(nombre) < 3 or not re.fullmatch(r"[^\W\d_]+(?:[ .'’-]+[^\W\d_]+)*\.?", nombre):
        raise HTTPException(400, "El nombre solo puede contener letras y debe tener al menos 3 caracteres")


def validar_nombre_cliente(nombre: str) -> None:
    if len(nombre) < 2 or not any(c.isalpha() for c in nombre):
        raise HTTPException(400, "Escribe el nombre del cliente: debe contener letras")


def validar_celular(numero: str | None) -> None:
    """Teléfono de un usuario del sistema: celular de Ecuador."""
    if not re.fullmatch(r"09[0-9]{8}", numero or ""):
        raise HTTPException(400, "El teléfono debe ser un celular de 10 números que empiece con 09")


def validar_telefono_cliente(numero: str | None) -> None:
    """Un cliente puede tener teléfono fijo o del exterior."""
    if numero is not None and not re.fullmatch(r"[0-9]{7,15}", numero):
        raise HTTPException(400, "El teléfono debe contener solo números (entre 7 y 15 dígitos)")


def validar_email_opcional(email: str | None) -> None:
    if email is None:
        return
    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise HTTPException(400, "El correo electrónico no es válido") from None


# --- Errores de formato (422) -------------------------------------------------

ETIQUETAS = {
    "anio": "Año", "archivo": "Archivo", "categoria_id": "Tarea frecuente", "cedula": "Cédula",
    "clasificacion": "Clasificación", "cliente_id": "Cliente", "comentario": "Comentario",
    "concepto": "Concepto", "contenido": "Observación", "cuenta_destino_id": "Cuenta de destino",
    "cuenta_id": "Cuenta", "cuenta_origen_id": "Cuenta de origen", "descripcion": "Descripción",
    "descripcion_sugerida": "Descripción", "desde": "Fecha inicial", "dia_atencion": "Día acordado",
    "dias_aviso_vencimiento": "Días de aviso", "email": "Correo electrónico", "estado": "Estado",
    "fecha": "Fecha", "fecha_desde": "Fecha inicial", "fecha_hasta": "Fecha final",
    "fecha_nacimiento": "Fecha de nacimiento", "fecha_vencimiento": "Fecha de vencimiento",
    "genero": "Género", "hasta": "Fecha final", "importe_mes": "Importe del mes",
    "inicio_servicio": "Inicio del servicio", "medio_declaracion": "Medio de declaración", "mes": "Mes",
    "monto": "Monto", "monto_operacion": "Monto de la operación", "motivo": "Motivo", "nombre": "Nombre",
    "nombre_cliente": "Nombre del cliente", "nuevo_responsable_id": "Nuevo responsable",
    "nuevo_usuario_id": "Persona asignada", "numero": "Número de cuenta", "numero_telefonico": "Teléfono",
    "observacion": "Observación", "password": "Contraseña", "paso_compras_subidas": "Compras",
    "paso_facturas_descargadas": "Facturas", "paso_retenciones": "Retenciones",
    "paso_ventas_registradas": "Ventas", "periodicidad_iva": "Declaración de IVA", "permisos": "Permisos",
    "precio_sugerido": "Precio sugerido", "regimen_tributario": "Régimen tributario", "rol_id": "Rol",
    "ruc_cedula": "RUC o cédula", "saldo_contado": "Saldo contado", "saldo_inicial": "Saldo inicial",
    "sistema_facturacion": "Sistema de facturación", "tarifa_mensual": "Honorarios mensuales",
    "telefono": "Teléfono", "tipo": "Tipo", "tipo_contribuyente": "Tipo de contribuyente",
    "tipo_permiso": "Permiso", "titulo": "Título", "usuario_asignado_id": "Persona asignada",
    "usuario_id": "Usuario", "username": "Correo electrónico",
}


def etiqueta_campo(campo: str) -> str:
    return ETIQUETAS.get(campo, campo.replace("_", " ").capitalize())


def _describir(error: dict) -> str:
    tipo, ctx = error["type"], error.get("ctx") or {}
    if tipo == "missing":
        return "es obligatorio"
    if tipo == "string_too_short":
        return "es obligatorio" if ctx["min_length"] == 1 else f"debe tener al menos {ctx['min_length']} caracteres"
    if tipo == "string_too_long":
        return f"admite como máximo {ctx['max_length']} caracteres"
    if tipo == "greater_than":
        return f"debe ser mayor que {ctx['gt']}"
    if tipo == "greater_than_equal":
        return f"debe ser {ctx['ge']} o más"
    if tipo == "less_than_equal":
        return f"debe ser {ctx['le']} o menos"
    if tipo == "decimal_max_places":
        return f"admite como máximo {ctx['decimal_places']} decimales"
    if tipo in ("decimal_max_digits", "decimal_whole_digits"):
        return "es una cantidad demasiado grande"
    if tipo in ("literal_error", "enum"):
        return "no es una opción válida"
    if tipo.startswith(("date", "time")):
        return "no es una fecha válida"
    if tipo.startswith(("int", "decimal", "float", "finite")):
        return "no es un número válido"
    return "no es válido"


def mensaje_de_errores(errores: list[dict]) -> str:
    """Convierte los errores de Pydantic en una frase que se puede mostrar tal cual en pantalla."""
    mensajes = []
    for error in errores:
        if error["type"] == "value_error" and "error" in (error.get("ctx") or {}):
            texto = str(error["ctx"]["error"])  # mensaje propio, escrito en un validador
        else:
            campos = [p for p in error["loc"] if isinstance(p, str) and p not in ("body", "query", "path")]
            # Con un tipo compuesto Pydantic añade detalles internos tras el nombre del campo.
            campo = next((p for p in reversed(campos) if p in ETIQUETAS), campos[0] if campos else None)
            texto = f"{etiqueta_campo(campo)}: {_describir(error)}" if campo else "Los datos enviados no son válidos"
        if texto not in mensajes:
            mensajes.append(texto)
    return ". ".join(mensajes)
