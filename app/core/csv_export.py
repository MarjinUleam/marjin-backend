import csv
import io
from collections.abc import Callable
from datetime import date, datetime
from typing import Any


def _formatear_valor(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, (datetime, date)):
        return valor.strftime("%d/%m/%Y")
    return str(valor)


def generar_csv(filas: list[Any], columnas: list[tuple[str, Callable[[Any], Any]]]) -> str:
    """
    Genera un CSV (con BOM UTF-8, para que Excel abra tildes/ñ sin corromperlas)
    a partir de una lista de filas y una lista de (encabezado, extractor).
    `extractor` recibe la fila y devuelve el valor crudo (str, número, fecha o
    None); el formateo final a texto ocurre aquí, en un solo lugar.
    """
    buffer = io.StringIO()
    buffer.write("﻿")
    escritor = csv.writer(buffer)
    escritor.writerow([encabezado for encabezado, _ in columnas])
    for fila in filas:
        escritor.writerow([_formatear_valor(extractor(fila)) for _, extractor in columnas])
    return buffer.getvalue()
