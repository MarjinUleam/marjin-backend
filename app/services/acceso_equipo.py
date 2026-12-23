"""El equipo prepara declaraciones; las tareas bancarias conservan su alcance."""
from app.models.tarea import Tarea


def tarea_compartida(usuario_id):
    return Tarea.tipo == "declaracion"
