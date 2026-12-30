# MARJIN — Guía de instalación con Docker en máquinas virtuales (sin GitHub)

Versión del sistema: 1.0.35 · Guía del 23 de diciembre de 2026

El **servidor** es una VM Linux: la API corre en un contenedor Docker, y PostgreSQL, las tareas diarias, los respaldos y la actualización automática funcionan directamente en la VM. La **aplicación de escritorio** se instala como programa normal de Windows en otras VM. Todo se instala con **archivos locales**, sin GitHub.

> **Kit Docker:** esta guía usa el kit de la carpeta [docker/](../docker/): `Dockerfile`, `docker-compose.yml`, `iniciar.sh`, `instalar-tareas-servidor.sh`, `respaldar.sh`, `tareas-diarias.sh`, `crear-base.sql` y `.env.ejemplo`. Está en el repositorio `marjin-backend`. No se ha probado en máquinas virtuales: haz la prueba final de la sección 7 antes de usarlo con datos reales.

## 1. Qué se instala y dónde

| Máquina virtual | Sistema | Qué lleva |
| --- | --- | --- |
| **VM-SERVIDOR** | Ubuntu 24.04 LTS (o Debian 12) con Docker y PostgreSQL | Contenedor `backend` (API). En la VM: PostgreSQL, avisos diarios y copia diaria (systemd) |
| **VM-CLIENTE** (una o más) | Windows 10/11 de 64 bits | Aplicación de escritorio MARJIN |
| **PC-COMPILACIÓN** | Windows con Node.js 24 | Genera el instalador `.exe` (puede ser la PC de desarrollo) |

```
 VM-CLIENTE ──┐
 VM-CLIENTE ──┼── http://IP-SERVIDOR:8000 ──► VM-SERVIDOR
 VM-CLIENTE ──┘                               ├─ backend    :8000 (contenedor Docker)
                                              ├─ PostgreSQL :5432 (en la VM; cerrado a la red)
                                              ├─ tareas     (systemd, 07:00 diario)
                                              └─ respaldo   (systemd, 02:00 diario → ./respaldos)
```

Los escritorios hablan solo con la API. PostgreSQL solo acepta conexiones de la propia VM y de la red interna de Docker.

Recursos mínimos: VM-SERVIDOR 2 núcleos, 2 GB de RAM y 25 GB de disco; VM-CLIENTE 2 núcleos, 4 GB de RAM y 5 GB libres.

## 2. Red (antes de instalar)

1. Adaptador de red en modo **Puente (Bridged)** en todas las VM. Con NAT no se ven entre sí.
2. **IP fija** para VM-SERVIDOR (por ejemplo `192.168.1.10`), por reserva en el router o con netplan.
3. Todas en la misma subred y sin «aislamiento de clientes». Comprueba con `ping`.

| Dato | Ejemplo | Tu valor |
| --- | --- | --- |
| IP de VM-SERVIDOR | 192.168.1.10 | |
| URL para el escritorio | http://192.168.1.10:8000 | |

## 3. Obtener el código

El código está en dos repositorios públicos de la organización MarjinUleam:

| Repositorio | Contiene | Va en |
| --- | --- | --- |
| `marjin-backend` | API, `docker/`, `deploy/`, `docs/` | VM-SERVIDOR |
| `marjin-desktop` | Aplicación de escritorio (Electron) | PC-COMPILACIÓN |

### 3.1 Servidor

Se clona directamente en VM-SERVIDOR (sección 4.2). Es necesario clonar con `git clone` (no copiar archivos) para que funcione la actualización automática.

### 3.2 Instalador de escritorio

En la PC de compilación, con Git y Node.js 24:

```powershell
git clone https://github.com/MarjinUleam/marjin-desktop.git
cd marjin-desktop
npm.cmd ci
npm.cmd run build -- --win --x64
```

El resultado está en `dist\` (por ejemplo `Marjin Setup 1.0.35.exe`). No publica nada en GitHub.

## 4. Instalar VM-SERVIDOR

### 4.1 Sistema y Docker

Instala Ubuntu Server 24.04 con OpenSSH, configura la IP fija y la zona horaria. La primera instalación **necesita internet** (paquetes, imagen `python`, dependencias de `pip`).

```bash
sudo timedatectl set-timezone America/Guayaquil
sudo apt update
sudo apt install -y docker.io docker-compose-v2 postgresql curl openssl
sudo systemctl enable --now docker
sudo usermod -aG docker $USER      # cierra sesión y vuelve a entrar para que surta efecto
docker compose version
```

En Debian 12 instala Docker con el repositorio oficial de Docker (`docker-ce` y `docker-compose-plugin`).

### 4.2 Clonar y levantar

En VM-SERVIDOR:

```bash
git clone https://github.com/MarjinUleam/marjin-backend.git ~/Marjin
cd ~/Marjin/docker
bash iniciar.sh
```

`iniciar.sh`:

- crea `.env` con una contraseña de base y una `SECRET_KEY` aleatorias (solo la primera vez);
- crea el usuario y la base `marjin` en PostgreSQL, y le permite aceptar conexiones de la red interna de Docker (`172.16.0.0/12`); reinicia PostgreSQL;
- construye la imagen del backend y levanta el contenedor (`docker compose up -d --build`);
- espera a que la API responda; la API aplica las migraciones antes de arrancar;
- en la primera instalación crea las cuentas de **Gerente** y **Administrador** con la contraseña de prueba `12345678` (o la que definas en `MARJIN_PASSWORD_INICIAL`);
- programa en systemd las tareas diarias (07:00) y el respaldo (02:00);
- imprime la URL para el escritorio.

| Rol | Correo inicial (o el de `MARJIN_CORREO_GERENTE` / `MARJIN_CORREO_ADMINISTRADOR`) |
| --- | --- |
| Gerente | gerente@example.com |
| Administrador | administrador@example.com |

El primer acceso exige cambiar la contraseña: hazlo antes de exponer el servidor a la red. El Administrador crea después a las trabajadoras desde Usuarios.

### 4.3 Firewall

```bash
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp
sudo ufw allow from 172.16.0.0/12 to any port 5432 proto tcp    # la API (Docker) hacia PostgreSQL
sudo ufw enable
```

No abras el 5432 al resto de la red.

> **Aviso de Docker y `ufw`:** Docker agrega sus propias reglas y puede saltarse `ufw` para los puertos publicados. Como Docker solo publica el 8000, el riesgo es la exposición del 8000. Si la VM está en una red de confianza no hay problema; si no, limita el acceso en el firewall del router o de la VM.

### 4.4 Verificar

```bash
cd ~/Marjin/docker
docker compose ps                 # backend "healthy"
systemctl list-timers 'marjin-*'  # tareas y respaldo programados
curl http://127.0.0.1:8000/
docker compose logs --tail 50 backend
```

Desde una VM-CLIENTE abre `http://192.168.1.10:8000/docs`. Si carga, la red funciona.

El arranque automático tras reiniciar la VM lo da `restart: unless-stopped` más los servicios `docker` y `postgresql` habilitados.

## 5. Instalar cada VM-CLIENTE

1. Copia `Marjin Setup 1.0.35.exe` a la VM (USB o carpeta compartida) y ejecútalo como administrador. Si aparece SmartScreen (el instalador no está firmado): «Más información» → «Ejecutar de todas formas».
2. Abre MARJIN. En **Configurar servidor** escribe `http://192.168.1.10:8000`. Usa la IP del servidor, nunca `localhost` ni `127.0.0.1`.
3. Inicia sesión y cambia la contraseña temporal.

**Actualizador integrado:** la app consulta GitHub Releases al abrirse. Sin internet solo muestra un aviso. Con internet podría instalar una versión que no coincide con tu servidor y exigir una migración que aún no tiene. Mantén las VM-CLIENTE sin salida a internet, o bloquea `github.com`, y usa siempre la misma versión en servidor y escritorio.

## 6. Respaldos

El temporizador `marjin-docker-respaldo` del servidor guarda cada noche a las 02:00, en `~/Marjin/docker/respaldos/`:

- `marjin_FECHA_bd.dump` (base de datos, verificada con `pg_restore -l`);
- `marjin_FECHA_archivos.tar.gz` (documentos, comprobantes y avatares).

Conserva 14 días (`BACKUP_RETENTION_DAYS` en `.env`). Respaldo inmediato y comprobación:

```bash
bash respaldar.sh
ls -lh respaldos/
journalctl -u marjin-docker-respaldo -n 20 --no-pager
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
- [ ] `bash respaldar.sh` genera los dos archivos en `respaldos/`.
- [ ] Reinicia VM-SERVIDOR: `docker compose ps` muestra todo en marcha sin intervención.
- [ ] `docker compose down` y `docker compose up -d`: los datos y documentos siguen ahí (la base está en la VM y los documentos en un volumen con nombre).

## 8. Actualizar manualmente

Si no usas la actualización automática (sección 8b):

```bash
cd ~/Marjin && git pull --ff-only
cd docker && bash iniciar.sh
```

`iniciar.sh` hace un respaldo previo, reconstruye la imagen y la API aplica las migraciones al arrancar. No vuelve a crear usuarios ni cambia contraseñas; la base y los documentos se conservan. Para el escritorio, vuelve a compilar el `.exe` (sección 3.2) e instálalo en cada VM-CLIENTE. **Primero el servidor, después los escritorios.**

## 8b. Actualización automática desde GitHub (main)

El servidor consulta `main` de `MarjinUleam/marjin-backend` **cada minuto** (solo conexiones de salida; no hay que abrir puertos). Si hay un commit nuevo que toque el código del servidor o `docker/`:

1. hace un respaldo previo (si falla, no actualiza);
2. avanza el checkout con `git merge --ff-only`;
3. reconstruye el contenedor de la API (la API migra la base al arrancar);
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
MARCA=2026-12-23_020000
docker compose stop backend

# Base de datos
sudo -u postgres psql -c "DROP DATABASE marjin WITH (FORCE)" -c "CREATE DATABASE marjin OWNER marjin"
. ./comun.sh && cargar_bd
pg_restore -d marjin --no-owner respaldos/marjin_${MARCA}_bd.dump

# Archivos subidos
docker run --rm -v marjin_backend_uploads:/datos -v "$PWD/respaldos:/b:ro" alpine \
  sh -c "rm -rf /datos/* && tar -xzf /b/marjin_${MARCA}_archivos.tar.gz -C /tmp && cp -a /tmp/uploads/. /datos/ && chown -R 10001:10001 /datos"

docker compose start backend
```

Para recuperar una VM perdida: instala una nueva (sección 4), copia el `.env` y los respaldos guardados fuera de la VM antes de ejecutar `iniciar.sh`, y aplica este procedimiento. Guarda una copia del `.env`: contiene la `SECRET_KEY`.

## 9b. Pasar la base de Docker al servidor

Solo para instalaciones anteriores, que tenían PostgreSQL en el contenedor `db`. Hazlo **antes** de actualizar el código, con los contenedores antiguos en marcha:

1. Pausa la actualización automática: `sudo systemctl stop marjin-actualizacion.timer`.
2. Respalda: `docker compose exec respaldo bash /respaldar.sh una-vez` y comprueba que los dos archivos están en `respaldos/`.
3. Instala PostgreSQL en el servidor (sección 4.1) y actualiza el código con `git pull --ff-only`.
4. En `.env`, sustituye la línea `POSTGRES_PASSWORD=...` por estas y conserva `SECRET_KEY`:

   ```text
   DB_HOST=host.docker.internal
   DB_PORT=5432
   DB_NAME=marjin
   DB_USER=marjin
   DB_PASSWORD=la-misma-clave-que-tenía-POSTGRES_PASSWORD
   ```

5. Ejecuta `docker compose rm -sf backend` y después `bash iniciar.sh`. Crea la base nueva y retira los contenedores antiguos; los documentos se conservan.
6. Restaura **solo la base de datos** del paso 2 (sección 9), comprueba los datos y reactiva: `sudo systemctl start marjin-actualizacion.timer`.

El volumen antiguo `marjin_postgres_data` no se borra. Elimínalo solo cuando hayas comprobado que todo está en la base nueva.

## 10. Comandos de uso diario (en `~/Marjin/docker`)

| Acción | Comando |
| --- | --- |
| Estado | `docker compose ps` |
| Registro de la API | `docker compose logs -f backend` |
| Reiniciar la API | `docker compose restart backend` |
| Tareas diarias (registro) | `journalctl -u marjin-docker-tareas -n 30 --no-pager` |
| Ejecutar las tareas ahora | `bash tareas-diarias.sh` |
| Cambiar las horas | `sudo HORA_TAREAS=06:30 HORA_RESPALDO=01:00 bash instalar-tareas-servidor.sh` (`iniciar.sh` vuelve a poner 07:00 y 02:00) |
| Detener la API | `docker compose stop` |
| Espacio usado por Docker | `docker system df` |

## 11. Problemas frecuentes

| Síntoma | Causa y solución |
| --- | --- |
| `permission denied` al usar `docker` | Falta el grupo: `sudo usermod -aG docker $USER` y volver a iniciar sesión. |
| `iniciar.sh` falla al construir | Sin internet en la VM-SERVIDOR (necesita descargar imágenes y paquetes). |
| «`\r`: orden no encontrada» | Finales de línea de Windows: `sed -i 's/\r$//' *.sh`. |
| `backend` reinicia en bucle | `docker compose logs backend`: normalmente un error de migración o de conexión a la base. Para la conexión, revisa `systemctl status postgresql` y la regla de `ufw` del puerto 5432 (sección 4.3). |
| El escritorio no conecta | URL con `localhost`, IP errónea, adaptador NAT o firewall. Prueba `/docs` en el navegador de la VM-CLIENTE. |
| Se pierden documentos al actualizar | Se cambió el nombre del proyecto o se ejecutó `docker compose down -v` (borra los volúmenes). Nunca uses `-v`. |
| Todos deben iniciar sesión otra vez | Cambió `SECRET_KEY`. Es esperado. |
| La hora de respaldos/tareas es incorrecta | Es la hora del servidor: `sudo timedatectl set-timezone America/Guayaquil`. |

## 12. Dónde queda cada cosa

| Elemento | Ubicación |
| --- | --- |
| Configuración y claves | `~/Marjin/docker/.env` (confidencial) |
| Base de datos | PostgreSQL del servidor, base `marjin` |
| Documentos y avatares | Volumen Docker `marjin_backend_uploads` |
| Respaldos | `~/Marjin/docker/respaldos/` |
