from sqlalchemy.orm import Session

from app.models.configuracion_sistema import ConfiguracionSistema

ID_SINGLETON = 1
DIAS_AVISO_POR_DEFECTO = 5


def obtener(db: Session) -> ConfiguracionSistema:
    """
    Get-or-create de la fila única de configuración: no hace falta un seed
    aparte, se crea sola con el valor por defecto la primera vez que alguien
    la pide o la edita.
    """
    config = db.query(ConfiguracionSistema).filter(ConfiguracionSistema.id == ID_SINGLETON).first()
    if config is None:
        config = ConfiguracionSistema(id=ID_SINGLETON, dias_aviso_vencimiento=DIAS_AVISO_POR_DEFECTO)
        db.add(config)
        db.commit()
        db.refresh(config)
    return config


def actualizar(db: Session, dias_aviso_vencimiento: int) -> ConfiguracionSistema:
    """Solo el Gerente puede llamar a esto (se valida en el router)."""
    config = obtener(db)
    config.dias_aviso_vencimiento = dias_aviso_vencimiento
    db.commit()
    db.refresh(config)
    return config
