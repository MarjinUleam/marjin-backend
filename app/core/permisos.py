"""
Permisos que el Administrador puede otorgar, persona por persona, a quien
tiene rol Trabajador. El Gerente los tiene todos por su rol.

Las claves se usan también en el escritorio (src/js/usuarios.js).
"""
from typing import Literal, get_args

Permiso = Literal[
    "cuadre",               # ver saldos y hacer el cuadre diario
    "cobros",               # honorarios, inicio del servicio y mensualidades
    "confirmar_pagos",      # confirmar pagos y anular movimientos
    "cuentas",              # crear y editar la caja y los bancos
    "declarar",             # presentar declaraciones
    "reasignar_clientes",   # cambiar responsable o compartir con el equipo
    "eliminar_tareas",
    "plantillas_archivos",  # tareas frecuentes, archivos y recursos
]
PERMISOS = get_args(Permiso)


def puede(usuario, permiso: Permiso) -> bool:
    rol = usuario.rol.codigo
    if rol == "gerente":
        return True
    return rol == "trabajador" and permiso in (usuario.permisos or [])
