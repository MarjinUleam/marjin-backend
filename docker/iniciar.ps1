# Instala o actualiza MARJIN con Docker Desktop en Windows. Desde la carpeta docker\:
#   powershell -ExecutionPolicy Bypass -File .\iniciar.ps1
# Es seguro repetirlo: conserva .env, la base de datos y los archivos subidos.
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot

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

$primera = $false
if (-not (Test-Path .env)) {
    $primera = $true
    $t = Get-Content .env.ejemplo -Raw
    $t = $t.Replace('__CLAVE_BD__', (ClaveAleatoria 24)).Replace('__CLAVE_SECRETA__', (ClaveAleatoria 32))
    [System.IO.File]::WriteAllText((Join-Path $PWD '.env'), $t, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host 'Creado .env con claves aleatorias.'
}
New-Item -ItemType Directory -Force -Path respaldos | Out-Null
$puerto = ((Get-Content .env | Where-Object { $_ -match '^BACKEND_PORT=' }) -replace '^BACKEND_PORT=', '').Trim()
if (-not $puerto) { $puerto = '8000' }

if (-not $primera) {
    $corriendo = docker compose ps --status running respaldo
    if ($corriendo -match 'respaldo') {
        Write-Host '==> Respaldo previo'
        docker compose exec -T respaldo bash /respaldar.sh una-vez
        if ($LASTEXITCODE -ne 0) { Falla 'El respaldo previo falló; no se actualiza.' }
    }
}

Write-Host '==> Construyendo y levantando los contenedores (la primera vez tarda varios minutos)'
docker compose up -d --build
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

if ($primera) {
    Write-Host '==> Creando usuarios iniciales (contraseña de prueba 12345678; se pide cambiarla al entrar)'
    docker compose exec -T backend python seed.py
}

$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } | Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) { $ip = 'IP-DE-ESTE-EQUIPO' }
Write-Host ''
Write-Host "Dirección para la app de escritorio: http://${ip}:$puerto" -ForegroundColor Green
docker compose ps
