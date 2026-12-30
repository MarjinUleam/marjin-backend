# Respaldo de MARJIN: base de datos + archivos subidos. Deja las copias en .\respaldos.
# Lo lanza el servidor a las 02:00 (tarea "MARJIN respaldo"; ver instalar-tareas-servidor.ps1).
# Manual:  powershell -ExecutionPolicy Bypass -File .\respaldar.ps1
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
. .\comun.ps1
New-Item -ItemType Directory -Force -Path .estado, respaldos | Out-Null
function Log($m) {
    $linea = '{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m
    Write-Host $linea
    Add-Content -Path .estado\respaldo.log -Value $linea -Encoding UTF8
}

if (-not (Test-Path .env)) { Log 'ERROR: falta .env; ejecuta antes iniciar.ps1.'; exit 1 }
if (-not (PrepararPostgres)) { Log 'ERROR: no encuentro pg_dump; instala PostgreSQL en este equipo.'; exit 1 }
if (-not (EsperarDocker 10)) { Log 'ERROR: Docker no está en marcha.'; exit 1 }
CargarBd

$marca = Get-Date -Format 'yyyy-MM-dd_HHmmss'
$dir = Join-Path $PSScriptRoot 'respaldos'
$tmp = Join-Path $dir ".tmp_$marca`_$PID"
$tar = Join-Path $env:SystemRoot 'System32\tar.exe'
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    pg_dump -w -Fc -f "$tmp\bd"
    if ($LASTEXITCODE -ne 0) { Log 'ERROR: pg_dump falló.'; exit 1 }
    pg_restore -l "$tmp\bd" | Out-Null
    if (($LASTEXITCODE -ne 0) -or ((Get-Item "$tmp\bd").Length -le 1024)) { Log 'ERROR: la copia de la base quedó incompleta.'; exit 1 }

    # "compose cp" funciona aunque la API esté detenida.
    docker compose cp backend:/app/uploads "$tmp" *> $null
    if (($LASTEXITCODE -ne 0) -or -not (Test-Path "$tmp\uploads")) { Log 'ERROR: no se pudieron copiar los archivos subidos.'; exit 1 }
    & $tar -czf "$tmp\archivos" -C "$tmp" uploads
    if ($LASTEXITCODE -ne 0) { Log 'ERROR: falló el empaquetado de archivos.'; exit 1 }
    & $tar -tzf "$tmp\archivos" | Out-Null
    if ($LASTEXITCODE -ne 0) { Log 'ERROR: el paquete de archivos no se puede leer.'; exit 1 }

    try {
        Move-Item "$tmp\bd" "$dir\marjin_${marca}_bd.dump" -ErrorAction Stop
        Move-Item "$tmp\archivos" "$dir\marjin_${marca}_archivos.tar.gz" -ErrorAction Stop
    }
    catch { Log "ERROR: no se pudieron guardar las copias: $_"; exit 1 }

    $limite = (Get-Date).AddDays(-[int](LeerEnv 'BACKUP_RETENTION_DAYS' '14'))
    Get-ChildItem $dir -File -Filter 'marjin_*' | Where-Object { $_.LastWriteTime -lt $limite } | Remove-Item -Force
    Log "Respaldo terminado: marjin_${marca}_bd.dump y marjin_${marca}_archivos.tar.gz"
    exit 0
}
finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
