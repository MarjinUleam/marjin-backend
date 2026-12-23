from pydantic import BaseModel, ConfigDict, Field


class ConfiguracionRespuesta(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    dias_aviso_vencimiento: int


class ConfiguracionActualizar(BaseModel):
    # Límite superior arbitrario mas no antojadizo: evita que alguien ponga
    # un número absurdo (ej. 9999) que en la práctica desactive el aviso al
    # notificar "próximo" un vencimiento de dentro de meses.
    dias_aviso_vencimiento: int = Field(ge=1, le=60)
