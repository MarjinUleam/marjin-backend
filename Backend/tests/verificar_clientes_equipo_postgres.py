"""Migración con clientes existentes y lote concurrente en PostgreSQL temporal."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import socket
import sys
import tempfile
from threading import Barrier

from verificar_avances_postgres import BIN, ROOT, run


def verificar(url):
    os.environ.update(DATABASE_URL=url, SECRET_KEY='exclusivo-qa-clientes-compartidos')
    sys.path.insert(0, str(ROOT))
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from app.models.usuario import Usuario
    from app.models.cliente import Cliente
    from app.models.rol import Rol
    from app.models.auditoria import Auditoria
    from app.services import cliente_service

    config = Config(str(ROOT / 'alembic.ini'))
    config.set_main_option('script_location', str(ROOT / 'alembic'))
    command.upgrade(config, 'e52026fb0345')
    engine = create_engine(url)
    factory = sessionmaker(bind=engine, autoflush=False)
    try:
        with factory.begin() as db:
            rol = Rol(codigo='gerente', nombre='Gerente QA'); db.add(rol); db.flush()
            gerente = Usuario(rol_id=rol.id, nombre='Gerente QA', cedula='0000000001', email='qa@example.test',
                              password_hash='sin-acceso-real', activo=True)
            db.add(gerente); db.flush(); usuario_id = gerente.id
            for i in range(1, 4):
                db.execute(text('INSERT INTO clientes (nombre_cliente,ruc_cedula,usuario_responsable_id,creado_por_id,activo,tarifa_mensual) '
                                'VALUES (:nombre,:ruc,:usuario,:usuario,:activo,50)'),
                           dict(nombre=f'Cliente QA {i}', ruc=f'{i:010}', usuario=usuario_id, activo=i < 3))
        command.upgrade(config, 'head')
        with factory() as db:
            clientes = db.query(Cliente).order_by(Cliente.id).all()
            assert len(clientes) == 3 and not any(c.equipo_responsable for c in clientes)
            assert all(c.tarifa_mensual == 50 and c.usuario_responsable_id == usuario_id for c in clientes)
        barrera = Barrier(2)
        def compartir(_):
            with factory() as db:
                gerente = db.get(Usuario, usuario_id)
                barrera.wait(timeout=10)
                return cliente_service.compartir_todos(db, gerente)['actualizados']
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(compartir, range(2)))
        assert sorted(resultados) == [0, 2]
        with factory() as db:
            assert db.query(Cliente).filter_by(equipo_responsable=True).count() == 2
            assert db.query(Auditoria).count() == 2
            assert all(c.tarifa_mensual == 50 for c in db.query(Cliente).all())
        command.downgrade(config, 'e52026fb0345')
        with engine.connect() as conn:
            assert conn.execute(text('SELECT count(*) FROM clientes')).scalar_one() == 3
        command.upgrade(config, 'head')
        print('OK: migración con clientes existentes, permisos iniciales conservados, lote concurrente sin auditoría duplicada y downgrade/upgrade. Base real no utilizada.')
    finally:
        engine.dispose()


def main():
    anterior = Path.cwd()
    with tempfile.TemporaryDirectory(prefix='marjin-qa-clientes-equipo-pg-') as temporal:
        carpeta = Path(temporal).resolve()
        assert carpeta.parent == Path(tempfile.gettempdir()).resolve() and carpeta.name.startswith('marjin-qa-clientes-equipo-pg-')
        datos = str(carpeta / 'data')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0)); puerto = sock.getsockname()[1]
        run([str(BIN / 'initdb.exe'), '-D', datos, '-U', 'qa_equipo', '-A', 'trust', '--no-locale', '--encoding=UTF8'])
        iniciado = False
        try:
            iniciado = True
            run([str(BIN / 'pg_ctl.exe'), '-D', datos, '-l', str(carpeta / 'postgres.log'),
                 '-o', f'-h 127.0.0.1 -p {puerto} -F', '-w', 'start'])
            os.chdir(carpeta)
            verificar(f'postgresql://qa_equipo@127.0.0.1:{puerto}/postgres')
        finally:
            if iniciado:
                run([str(BIN / 'pg_ctl.exe'), '-D', datos, '-m', 'fast', '-w', 'stop'])
            os.chdir(anterior)


if __name__ == '__main__':
    main()
