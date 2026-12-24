"""
Validación de cédula y RUC de Ecuador.

La cédula tiene 10 dígitos: los dos primeros son la provincia (01-24, o 30
para quienes se registraron en el exterior), el tercero va de 0 a 5 y el
último es el verificador (módulo 10).

El mismo algoritmo está en el escritorio (src/js/identificacion.js).
"""
import re


def _provincia_valida(valor: str) -> bool:
    provincia = int(valor[:2])
    return 1 <= provincia <= 24 or provincia == 30


def es_cedula_valida(valor: str) -> bool:
    if not re.fullmatch(r"[0-9]{10}", valor or ""):
        return False
    if not _provincia_valida(valor) or int(valor[2]) > 5:
        return False
    suma = 0
    for posicion, digito in enumerate(valor[:9]):
        producto = int(digito) * (2 if posicion % 2 == 0 else 1)
        suma += producto - 9 if producto > 9 else producto
    return (10 - suma % 10) % 10 == int(valor[9])


def es_ruc_valido(valor: str) -> bool:
    """
    El RUC de persona natural es su cédula más el establecimiento (001...).
    En sociedades (tercer dígito 9) y entidades públicas (6) solo se revisa
    la estructura: el SRI emite RUC que no cumplen el dígito verificador y
    rechazarlos impediría registrar contribuyentes reales.
    """
    if not re.fullmatch(r"[0-9]{13}", valor or "") or not _provincia_valida(valor):
        return False
    tercero = int(valor[2])
    if tercero <= 5:
        return es_cedula_valida(valor[:10]) and valor[10:] != "000"
    if tercero == 6:
        return valor[9:] != "0000"
    return tercero == 9 and valor[10:] != "000"


def es_documento_valido(valor: str) -> bool:
    """Para clientes, que pueden registrarse con cédula o con RUC."""
    return es_cedula_valida(valor) or es_ruc_valido(valor)
