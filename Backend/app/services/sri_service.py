"""
Reglas de fechas límite del SRI (Ecuador) basadas en el noveno dígito del RUC.
Referencia: calendario tributario vigente del SRI para IVA/Retenciones
mensuales e Impuesto a la Renta anual (sociedades y personas naturales).

Estas reglas NO aplican a quien solo tiene cédula (10 dígitos): una cédula
sola identifica a una persona natural sin RUC, es decir, alguien que no está
registrado como contribuyente ante el SRI y por lo tanto no declara nada de
esto — de ahí que `obtener_noveno_digito` devuelva None en ese caso, y el
resto del sistema use eso para decidir si un cliente tiene calendario o no.
"""
from datetime import date

DIA_POR_NOVENO_DIGITO = {
    1: 10, 2: 12, 3: 14, 4: 16, 5: 18,
    6: 20, 7: 22, 8: 24, 9: 26, 0: 28,
}

ETIQUETA_TIPO_DECLARACION = {
    "iva_mensual": "IVA/Retenciones mensual",
    "iva_semestral": "IVA semestral",
    "renta_anual": "Impuesto a la Renta anual",
}

NOMBRES_MES = {
    1: "Enero", 2: "Febrero", 3: "Marzo", 4: "Abril", 5: "Mayo", 6: "Junio",
    7: "Julio", 8: "Agosto", 9: "Septiembre", 10: "Octubre", 11: "Noviembre", 12: "Diciembre",
}


def describir_periodo(tipo_declaracion: str, periodo_anio: int, periodo_mes: int | None) -> str:
    etiqueta = ETIQUETA_TIPO_DECLARACION.get(tipo_declaracion, tipo_declaracion)

    if tipo_declaracion == "iva_semestral" and periodo_mes:
        # periodo_mes guarda el último mes del semestre: 6 = semestre 1
        # (enero-junio), 12 = semestre 2 (julio-diciembre).
        semestre = "1er semestre" if periodo_mes == 6 else "2do semestre"
        return f"{etiqueta} — {semestre} {periodo_anio}"

    if periodo_mes:
        return f"{etiqueta} — {NOMBRES_MES[periodo_mes]} {periodo_anio}"

    return f"{etiqueta} — Ejercicio {periodo_anio}"


def obtener_noveno_digito(ruc_cedula: str) -> int | None:
    """
    Devuelve el noveno dígito (índice 8) si `ruc_cedula` es un RUC válido de
    13 dígitos numéricos. Si son 10 dígitos (cédula) o cualquier otra cosa,
    devuelve None: ese cliente no tiene RUC y no le corresponde calendario.
    """
    valor = (ruc_cedula or "").strip()
    if len(valor) != 13 or not valor.isdigit():
        return None
    return int(valor[8])


def fecha_iva_mensual(noveno_digito: int, anio_periodo: int, mes_periodo: int) -> date:
    """
    La declaración de IVA/Retenciones de un mes se presenta al mes
    siguiente, en el día que le toque según el noveno dígito.
    """
    dia = DIA_POR_NOVENO_DIGITO[noveno_digito]
    mes_declaracion = mes_periodo + 1
    anio_declaracion = anio_periodo
    if mes_declaracion > 12:
        mes_declaracion = 1
        anio_declaracion += 1
    return date(anio_declaracion, mes_declaracion, dia)


def fecha_iva_semestral(noveno_digito: int, anio_periodo: int, semestre: int) -> date:
    """
    RIMPE Emprendedor declara IVA semestral, no mensual: el semestre 1
    (enero-junio) se declara en julio del mismo año; el semestre 2
    (julio-diciembre) se declara en enero del año siguiente. RIMPE Negocio
    Popular no declara el 104 en absoluto (paga cuota fija) — ver
    calendario_service.generar_vencimientos_de_cliente, que ni siquiera
    llama a esta función para ese régimen.
    """
    dia = DIA_POR_NOVENO_DIGITO[noveno_digito]
    if semestre == 1:
        return date(anio_periodo, 7, dia)
    return date(anio_periodo + 1, 1, dia)


def fecha_renta_anual(noveno_digito: int, anio_fiscal: int, tipo_contribuyente: str) -> date:
    """
    El Impuesto a la Renta del ejercicio fiscal `anio_fiscal` se declara al
    año siguiente: en marzo si es persona natural, en abril si es sociedad.
    """
    dia = DIA_POR_NOVENO_DIGITO[noveno_digito]
    mes = 3 if tipo_contribuyente == "persona_natural" else 4
    return date(anio_fiscal + 1, mes, dia)
