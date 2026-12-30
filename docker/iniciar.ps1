# Instala o actualiza MARJIN en este servidor Windows. Desde la carpeta docker\:
#   powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
# La API corre en Docker Desktop; PostgreSQL, las tareas diarias y los respaldos, en Windows.
# Es seguro repetirlo: conserva .env, la base de datos y los archivos subidos.
# Cuentas iniciales, solo en la primera instalación (opcional):
#   ... -File .\iniciar.ps1 -CorreoGerente a@b.com -CorreoAdministrador c@d.com -ClaveInicial temporal
param([string]$CorreoGerente, [string]$CorreoAdministrador, [string]$ClaveInicial)
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
. .\comun.ps1

function Falla($m) { Write-Host "ERROR: $m" -ForegroundColor Red; exit 1 }
function ClaveAleatoria($bytes) {
    $b = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    -join ($b | ForEach-Object { $_.ToString('x2') })
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Falla 'Docker no está instalado.' }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Falla 'Docker Desktop no está en marcha. Ábrelo, espera a que diga "Engine running" y repite.' }
if (-not (Test-Path ..\requirements.txt)) { Falla 'No encuentro ..\requirements.txt (docker\ debe estar dentro del repositorio marjin-backend).' }
if (-not (PrepararPostgres)) { Falla 'PostgreSQL no está instalado en este equipo.' }

if (-not (Test-Path .env)) {
    $t = Get-Content .env.ejemplo -Raw -Encoding UTF8
    $t = $t.Replace('__CLAVE_BD__', (ClaveAleatoria 24)).Replace('__CLAVE_SECRETA__', (ClaveAleatoria 32)).Replace("`r`n", "`n")
    [System.IO.File]::WriteAllText((Join-Path $PWD '.env'), $t, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host 'Creado .env con claves aleatorias.'
}
if (-not (LeerEnv 'DB_PASSWORD')) {
    Falla "A .env le falta DB_PASSWORD. Si vienes de la versión con PostgreSQL en Docker, sigue antes la sección 'Pasar la base de Docker al servidor' de la guía."
}
$puerto = LeerEnv 'BACKEND_PORT' '8000'
CargarBd

psql -w -c 'SELECT 1' *> $null
if ($LASTEXITCODE -ne 0) {
    if ($env:PGHOST -ne '127.0.0.1') { Falla "No hay conexión con la base en $($env:PGHOST):$($env:PGPORT). Revisa .env." }
    Write-Host "==> Creando el usuario y la base '$($env:PGDATABASE)' en PostgreSQL"
    Write-Host "    Escribe la contraseña del usuario 'postgres' (la que elegiste al instalar PostgreSQL)."
    $env:MARJIN_DB_USER = $env:PGUSER; $env:MARJIN_DB_PASSWORD = $env:PGPASSWORD; $env:MARJIN_DB_NAME = $env:PGDATABASE
    $env:PGPASSWORD = $null   # para que psql pida la de "postgres"
    psql -X -q -U postgres -d postgres -f crear-base.sql
    $creada = $LASTEXITCODE -eq 0
    $env:MARJIN_DB_PASSWORD = $null
    CargarBd
    if (-not $creada) { Falla 'No se pudo crear la base. Comprueba que el servicio de PostgreSQL esté en marcha y la contraseña de "postgres".' }
    psql -w -c 'SELECT 1' | Out-Null
    if ($LASTEXITCODE -ne 0) { Falla 'No se pudo conectar con la base recién creada.' }
}

# Respaldo previo si es una actualización.
if (docker compose ps -a -q backend) {
    Write-Host '==> Respaldo previo'
    powershell -NoProfile -ExecutionPolicy Bypass -File .\respaldar.ps1
    if ($LASTEXITCODE -ne 0) { Falla 'El respaldo previo falló; no se actualiza.' }
}

Write-Host '==> Construyendo y levantando la API (la primera vez tarda varios minutos)'
docker compose up -d --build --remove-orphans
if ($LASTEXITCODE -ne 0) { Falla 'docker compose falló.' }

Write-Host -NoNewline '==> Esperando a la API'
$lista = $false
for ($i = 0; $i -lt 90; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$puerto/" | Out-Null; $lista = $true; break }
    catch { Write-Host -NoNewline '.'; Start-Sleep -Seconds 2 }
}
Write-Host ''
if (-not $lista) { Falla 'La API no respondió. Revisa: docker compose logs backend' }
Write-Host 'La API responde.'

if ((psql -w -Atc 'SELECT count(*) FROM usuarios') -eq '0') {
    Write-Host '==> Creando usuarios iniciales (se pide cambiar la contraseña al entrar)'
    $cuentas = @()
    if ($CorreoGerente) { $cuentas += '-e', "MARJIN_CORREO_GERENTE=$CorreoGerente" }
    if ($CorreoAdministrador) { $cuentas += '-e', "MARJIN_CORREO_ADMINISTRADOR=$CorreoAdministrador" }
    if ($ClaveInicial) { $cuentas += '-e', "MARJIN_PASSWORD_INICIAL=$ClaveInicial" }
    docker compose exec -T @cuentas backend python seed.py
    if ($LASTEXITCODE -ne 0) { Falla 'No se pudieron crear los usuarios iniciales.' }
}

Write-Host '==> Programando tareas diarias y respaldos en este equipo'
powershell -NoProfile -ExecutionPolicy Bypass -File .\instalar-tareas-servidor.ps1
if ($LASTEXITCODE -ne 0) { Falla 'La API funciona, pero no se pudieron programar las tareas diarias y los respaldos.' }

$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } | Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) { $ip = 'IP-DE-ESTE-EQUIPO' }
Write-Host ''
Write-Host "Dirección para la app de escritorio: http://${ip}:$puerto" -ForegroundColor Green
docker compose ps
