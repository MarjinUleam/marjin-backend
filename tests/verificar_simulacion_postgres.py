"""Comprueba carga y rollback completos usando PostgreSQL temporal, nunca .env."""
import os
from pathlib import Path
import socket
import sys
import tempfile
from datetime import date

from verificar_avances_postgres import BIN, ROOT, run


def verificar(url, carpeta):
    os.environ['DATABASE_URL'] = url
    os.environ['SECRET_KEY'] = 'solo-prueba-aislada'
    sys.path.insert(0, str(ROOT))
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from app.core.database import Base
    from tests.datos_empresa import cargar_demo, verificar_demo

    env = {**os.environ, 'DATABASE_URL': url}
    run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], env=env)
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO roles (nombre, codigo) VALUES ('Dato anterior de prueba', 'anterior')"))
    nombres = ', '.join(engine.dialect.identifier_preparer.quote(t) for t in sorted(Base.metadata.tables))
    try:
        with engine.begin() as conn:
            conn.execute(text('TRUNCATE TABLE ' + nombres))
            with Session(bind=conn, autoflush=False, join_transaction_mode='create_savepoint') as db:
                cargar_demo(db, date(2026, 10, 13), 'SoloPrueba2026!', carpeta / 'rollback')
                verificar_demo(db)
            raise RuntimeError('Fallo simulado antes del commit final')
    except RuntimeError as error:
        assert str(error) == 'Fallo simulado antes del commit final'
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM roles WHERE codigo='anterior'")).scalar_one() == 1
        assert conn.execute(text('SELECT count(*) FROM usuarios')).scalar_one() == 0
    with engine.begin() as conn:
        conn.execute(text('TRUNCATE TABLE ' + nombres))
        with Session(bind=conn, autoflush=False, join_transaction_mode='create_savepoint') as db:
            cargar_demo(db, date(2026, 10, 13), 'SoloPrueba2026!', carpeta / 'commit')
            verificar_demo(db)
    with Session(engine) as db:
        verificar_demo(db)
    engine.dispose()
    print('PostgreSQL: simulación completa y rollback de todos los datos verificados.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='marjin-demo-pg-') as directory:
        carpeta = Path(directory)
        data = str(carpeta / 'data')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        run([str(BIN / 'initdb.exe'), '-D', data, '-U', 'marjin_test', '-A', 'trust', '--no-locale', '--encoding=UTF8'])
        started = False
        try:
            run([str(BIN / 'pg_ctl.exe'), '-D', data, '-l', str(carpeta / 'postgres.log'), '-o', f'-h 127.0.0.1 -p {port} -F', '-w', 'start'])
            started = True
            verificar(f'postgresql+psycopg2://marjin_test@127.0.0.1:{port}/postgres', carpeta)
        finally:
            if started:
                run([str(BIN / 'pg_ctl.exe'), '-D', data, '-m', 'fast', '-w', 'stop'])
