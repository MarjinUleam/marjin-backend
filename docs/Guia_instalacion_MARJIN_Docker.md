# MARJIN — Guía de instalación con Docker en máquinas virtuales (sin GitHub)

Versión del sistema: 1.0.35 · Guía del 23 de diciembre de 2026

El **servidor** (API + PostgreSQL + tareas diarias + respaldos) corre en contenedores Docker dentro de una VM Linux. La **aplicación de escritorio** se instala como programa normal de Windows en otras VM. Todo se instala con **archivos locales**, sin GitHub.

> **Kit Docker:** el repositorio ya no trae archivos Docker (se retiraron en septiembre de 2026). Esta guía usa el kit nuevo de la carpeta [docker/](docker/): `Dockerfile`, `docker-compose.yml`, `iniciar.sh`, `respaldar.sh`, `tareas-diarias.sh` y `.env.ejemplo`. Se copia dentro del proyecto antes de empaquetar (sección 3.1). No se ha probado en máquinas virtuales: haz la prueba final de la sección 7 antes de usarlo con datos reales.

## 1. Qué se instala y dónde

| Máquina virtual | Sistema | Qué lleva |
| --- | --- | --- |
| **VM-SERVIDOR** | Ubuntu 24.04 LTS (o Debian 12) con Docker | Contenedores: `db` (PostgreSQL 16), `backend` (API), `tareas` (avisos diarios), `respaldo` (copia diaria) |
| **VM-CLIENTE** (una o más) | Windows 10/11 de 64 bits | Aplicación de escritorio MARJIN |
| **PC-COMPILACIÓN** | Windows con Node.js 24 | Genera el instalador `.exe` (puede ser la PC de desarrollo) |

```
 VM-CLIENTE ──┐
 VM-CLIENTE ──┼── http://IP-SERVIDOR:8000 ──► VM-SERVIDOR (Docker)
 VM-CLIENTE ──┘                               ├─ backend  :8000 (único puerto publicado)
                                              ├─ db       (solo red interna de Docker)
                                              ├─ tareas   (07:00 diario)
                                              └─ respaldo (02:00 diario → ./respaldos)
```

Los escritorios hablan solo con la API. PostgreSQL **no** publica ningún puerto.

Recursos mínimos: VM-SERVIDOR 2 núcleos, 2 GB de RAM y 25 GB de disco; VM-CLIENTE 2 núcleos, 4 GB de RAM y 5 GB libres.

## 2. Red (antes de instalar)

1. Adaptador de red en modo **Puente (Bridged)** en todas las VM. Con NAT no se ven entre sí.
2. **IP fija** para VM-SERVIDOR (por ejemplo `192.168.1.10`), por reserva en el router o con netplan.
3. Todas en la misma subred y sin «aislamiento de clientes». Comprueba con `ping`.

| Dato | Ejemplo | Tu valor |
| --- | --- | --- |
| IP de VM-SERVIDOR | 192.168.1.10 | |
| URL para el escritorio | http://192.168.1.10:8000 | |

## 3. Preparar los archivos en la PC de desarrollo

### 3.1 Paquete del servidor

1. Copia la carpeta `outputs\guia-instalacion-maquinas-virtuales\docker` dentro del proyecto, de modo que quede `Marjin\docker\`.
2. En PowerShell:

```powershell
cd "C:\Users\LANF-\OneDrive\Desktop"
tar -czf marjin-servidor.tar.gz `
  --exclude=Marjin/.git --exclude=Marjin/.env --exclude=Marjin/outputs `
  --exclude=Marjin/.claude --exclude=Marjin/Frontend --exclude=Marjin/deploy `
  --exclude=Marjin/docker/.env `
  --exclude=Marjin/Backend/venv --exclude=Marjin/Backend/uploads `
  --exclude=Marjin/Backend/tests --exclude=__pycache__ `
  Marjin
```

Con Docker no se usa la carpeta `deploy/` (es la instalación nativa). El paquete contiene `Backend/` y `docker/`. Incluye `Backend/datos/clientes_preparados.json`, con datos reales de clientes: es confidencial.

### 3.2 Instalador de escritorio

```powershell
cd "C:\Users\LANF-\OneDrive\Desktop\Marjin\Frontend"
npm.cmd ci
npm.cmd run build -- --win --x64
```

El resultado está en `Frontend\dist\` (por ejemplo `Marjin Setup 1.0.35.exe`). No publica nada en GitHub.

## 4. Instalar VM-SERVIDOR

### 4.1 Sistema y Docker

Instala Ubuntu Server 24.04 con OpenSSH, configura la IP fija y la zona horaria. La primera instalación **necesita internet** (paquetes, imágenes `python` y `postgres`, dependencias de `pip`).

```bash
sudo timedatectl set-timezone America/Guayaquil
sudo apt update
sudo apt install -y docker.io docker-compose-v2 curl openssl
sudo systemctl enable --now docker
sudo usermod -aG docker $USER      # cierra sesión y vuelve a entrar para que surta efecto
docker compose version
```

En Debian 12 instala Docker con el repositorio oficial de Docker (`docker-ce` y `docker-compose-plugin`).

### 4.2 Copiar y levantar

Desde la PC de desarrollo:

```powershell
scp "C:\Users\LANF-\OneDrive\Desktop\marjin-servidor.tar.gz" usuario@192.168.1.10:~/
```

En VM-SERVIDOR:

```bash
cd ~
tar -xzf marjin-servidor.tar.gz
cd Marjin/docker
bash iniciar.sh
```

`iniciar.sh`:

- crea `.env` con una contraseña de base y una `SECRET_KEY` aleatorias (solo la primera vez);
- construye la imagen del backend y levanta los cuatro contenedores (`docker compose up -d --build`);
- espera a que la API responda; la API aplica las migraciones antes de arrancar;
- en la primera instalación crea las cuentas de **Gerente** y **Administrador** y **usa la contraseña de prueba `12345678`** (o la que definas en `MARJIN_PASSWORD_INICIAL`).
- imprime la URL para el escritorio.

| Rol | Correo inicial (definido en `Backend/seed.py`) |
| --- | --- |
| Gerente | gerente@example.com |
| Administrador | administrador@example.com |

El primer acceso exige cambiar la contraseña: hazlo antes de exponer el servidor a la red. El Administrador crea después a las trabajadoras desde Usuarios.

### 4.3 Firewall

```bash
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp
sudo ufw enable
```

> **Aviso de Docker y `ufw`:** Docker agrega sus propias reglas y puede saltarse `ufw` para los puertos publicados. Como solo se publica el 8000 y la base de datos no tiene puerto, el riesgo es la exposición del 8000. Si la VM está en una red de confianza no hay problema; si no, limita el acceso en el firewall del router o de la VM.

### 4.4 Verificar

```bash
cd ~/Marjin/docker
docker compose ps                 # cuatro servicios "running"; backend y db "healthy"
curl http://127.0.0.1:8000/
docker compose logs --tail 50 backend
```

Desde una VM-CLIENTE abre `http://192.168.1.10:8000/docs`. Si carga, la red funciona.

El arranque automático tras reiniciar la VM lo da `restart: unless-stopped` más el servicio `docker` habilitado.

## 5. Instalar cada VM-CLIENTE

1. Copia `Marjin Setup 1.0.35.exe` a la VM (USB o carpeta compartida) y ejecútalo como administrador. Si aparece SmartScreen (el instalador no está firmado): «Más información» → «Ejecutar de todas formas».
2. Abre MARJIN. En **Configurar servidor** escribe `http://192.168.1.10:8000`. Usa la IP del servidor, nunca `localhost` ni `127.0.0.1`.
3. Inicia sesión y cambia la contraseña temporal.

**Actualizador integrado:** la app consulta GitHub Releases al abrirse. Sin internet solo muestra un aviso. Con internet podría instalar una versión que no coincide con tu servidor y exigir una migración que aún no tiene. Mantén las VM-CLIENTE sin salida a internet, o bloquea `github.com`, y usa siempre la misma versión en servidor y escritorio.

## 6. Respaldos

El contenedor `respaldo` guarda cada noche a las 02:00, en `~/Marjin/docker/respaldos/`:

- `marjin_FECHA_bd.dump` (base de datos, verificada con `pg_restore -l`);
- `marjin_FECHA_archivos.tar.gz` (documentos, comprobantes y avatares).

Conserva 14 días (`BACKUP_RETENTION_DAYS` en `.env`). Respaldo inmediato y comprobación:

```bash
docker compose exec respaldo bash /respaldar.sh una-vez
ls -lh respaldos/
docker compose logs --tail 20 respaldo
```

**Copia a otra máquina (muy recomendable):** una copia en la misma VM no sirve si la VM se pierde. Este kit no la envía solo; usa una tarea del servidor. En VM-SERVIDOR, con una VM-RESPALDO con SSH y `rsync`:

```bash
ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_respaldo
ssh-copy-id -i ~/.ssh/id_respaldo.pub respaldo@192.168.1.20
crontab -e
# agrega esta línea (03:00 todos los días):
0 3 * * * rsync -a -e "ssh -i $HOME/.ssh/id_respaldo" $HOME/Marjin/docker/respaldos/ respaldo@192.168.1.20:/srv/respaldos/marjin/
```

Los respaldos **no están cifrados**; contienen datos de clientes. Protege el disco y el destino.

## 7. Prueba final

- [ ] `http://IP-SERVIDOR:8000/docs` abre desde una VM-CLIENTE.
- [ ] El Gerente y el Administrador inician sesión y cambian la contraseña.
- [ ] El Administrador crea una trabajadora; ella entra desde otra VM-CLIENTE.
- [ ] Se crea un cliente y se sube un documento; se ve desde la otra VM.
- [ ] `docker compose exec respaldo bash /respaldar.sh una-vez` genera los dos archivos en `respaldos/`.
- [ ] Reinicia VM-SERVIDOR: `docker compose ps` muestra todo en marcha sin intervención.
- [ ] `docker compose down` y `docker compose up -d`: los datos y documentos siguen ahí (viven en volúmenes con nombre).

## 8. Actualizar sin GitHub

1. En la PC de desarrollo, genera de nuevo el paquete (3.1) y el `.exe` (3.2).
2. En VM-SERVIDOR, descomprime en una carpeta nueva y **conserva el `.env` y la carpeta `respaldos`**:

```bash
cd ~
tar -xzf marjin-servidor.tar.gz -C /tmp
cp Marjin/docker/.env /tmp/Marjin/docker/.env
cp -r Marjin/docker/respaldos /tmp/Marjin/docker/respaldos
mv Marjin Marjin.anterior && mv /tmp/Marjin ~/Marjin
cd Marjin/docker
bash iniciar.sh
```

`iniciar.sh` hace un respaldo previo, reconstruye la imagen, y la API aplica las migraciones al arrancar. No vuelve a crear usuarios ni cambia contraseñas. Mientras no cambies el nombre del proyecto (`marjin`), la base y los documentos se conservan en sus volúmenes.

3. Instala el nuevo `.exe` en cada VM-CLIENTE. **Primero el servidor, después los escritorios.**

## 8b. Actualización automática desde GitHub (main)

El servidor consulta `main` de `MarjinUleam/marjin-backend` **cada minuto** (solo conexiones de salida; no hay que abrir puertos). Si hay un commit nuevo que toque `Backend/` o `docker/`:

1. hace un respaldo previo (si falla, no actualiza);
2. avanza el checkout con `git merge --ff-only`;
3. reconstruye los contenedores (la API migra la base al arrancar);
4. si la API no responde, vuelve al commit anterior y no reintenta ese commit.

Instalación (el servidor debe haberse **clonado con `git clone`**):

```bash
git clone https://github.com/MarjinUleam/marjin-backend.git ~/Marjin
cd ~/Marjin/docker && bash iniciar.sh
sudo bash instalar-actualizacion-auto.sh
tail -f /var/log/marjin-actualizacion.log
```

Límites: el checkout debe estar limpio y en `main`; las migraciones ya aplicadas no se deshacen si hay que volver atrás; los cambios de `marjin-desktop` no afectan al servidor. Usa Pull Requests y protege `main`: cualquier cosa que llegue a `main` se despliega en un minuto.

## 9. Restaurar un respaldo

Esto **reemplaza** los datos actuales. Desde `~/Marjin/docker`:

```bash
ls respaldos/                                     # elige la marca, p. ej. 2026-12-23_020000
docker compose stop backend tareas

# Base de datos
docker compose exec -T db psql -U marjin -d postgres -c "DROP DATABASE marjin WITH (FORCE);" -c "CREATE DATABASE marjin OWNER marjin;"
docker compose exec -T db pg_restore -U marjin -d marjin --no-owner < respaldos/marjin_MARCA_bd.dump

# Archivos subidos
docker run --rm -v marjin_backend_uploads:/datos -v "$PWD/respaldos:/b:ro" alpine \
  sh -c "rm -rf /datos/uploads/* && tar -xzf /b/marjin_MARCA_archivos.tar.gz -C /tmp && cp -a /tmp/uploads/. /datos/ && chown -R 10001:10001 /datos"

docker compose start backend tareas
```

Para recuperar una VM perdida: instala una nueva (sección 4), copia el `.env` y los respaldos guardados fuera de la VM antes de ejecutar `iniciar.sh`, y aplica este procedimiento. Guarda una copia del `.env`: contiene la `SECRET_KEY`.

## 10. Comandos de uso diario (en `~/Marjin/docker`)

| Acción | Comando |
| --- | --- |
| Estado | `docker compose ps` |
| Registro de la API | `docker compose logs -f backend` |
| Reiniciar la API | `docker compose restart backend` |
| Tareas diarias (registro) | `docker compose logs --tail 30 tareas` |
| Ejecutar las tareas ahora | `docker compose exec backend python -m app.jobs.vencimientos_job` y `... vencimientos_sri_job` |
| Detener todo | `docker compose stop` |
| Espacio usado por Docker | `docker system df` |

## 11. Problemas frecuentes

| Síntoma | Causa y solución |
| --- | --- |
| `permission denied` al usar `docker` | Falta el grupo: `sudo usermod -aG docker $USER` y volver a iniciar sesión. |
| `iniciar.sh` falla al construir | Sin internet en la VM-SERVIDOR (necesita descargar imágenes y paquetes). |
| «`\r`: orden no encontrada» | Finales de línea de Windows: `sed -i 's/\r$//' *.sh`. |
| `backend` reinicia en bucle | `docker compose logs backend`: normalmente un error de migración o de conexión a la base. |
| El escritorio no conecta | URL con `localhost`, IP errónea, adaptador NAT o firewall. Prueba `/docs` en el navegador de la VM-CLIENTE. |
| Se pierden documentos al actualizar | Se cambió el nombre del proyecto o se ejecutó `docker compose down -v` (borra los volúmenes). Nunca uses `-v`. |
| Todos deben iniciar sesión otra vez | Cambió `SECRET_KEY`. Es esperado. |
| La hora de respaldos/tareas es incorrecta | Revisa `TZ` en `.env` y reinicia: `docker compose up -d`. |

## 12. Dónde queda cada cosa

| Elemento | Ubicación |
| --- | --- |
| Configuración y claves | `~/Marjin/docker/.env` (confidencial) |
| Base de datos | Volumen Docker `marjin_postgres_data` |
| Documentos y avatares | Volumen Docker `marjin_backend_uploads` |
| Respaldos | `~/Marjin/docker/respaldos/` |
