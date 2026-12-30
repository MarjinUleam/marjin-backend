-- Crea el usuario y la base de MARJIN si no existen. Lo ejecutan iniciar.sh e iniciar.ps1
-- como superusuario de PostgreSQL. No borra ni modifica datos existentes.
\set ON_ERROR_STOP on
\getenv usuario MARJIN_DB_USER
\getenv clave MARJIN_DB_PASSWORD
\getenv base MARJIN_DB_NAME

SELECT format('CREATE ROLE %I LOGIN', :'usuario')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'usuario') \gexec
SELECT format('ALTER ROLE %I LOGIN PASSWORD %L', :'usuario', :'clave') \gexec
SELECT format('CREATE DATABASE %I OWNER %I ENCODING ''UTF8'' TEMPLATE template0', :'base', :'usuario')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'base') \gexec
