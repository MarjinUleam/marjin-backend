# Actualiza MARJIN en este servidor Windows cuando hay commits nuevos en origin/main.
# Lo ejecuta cada minuto una tarea programada (ver instalar-actualizacion-auto.ps1).
# Manual:  powershell -ExecutionPolicy Bypass -File .\actualizar-auto.ps1
$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
$repo = (Resolve-Path ..).Path
$rama = if ($env:UPDATE_BRANCH) { $env:UPDATE_BRANCH } else { 'main' }
$estado = Join-Path $PSScriptRoot '.estado'
New-Item -ItemType Directory -Force -Path $estado | Out-Null
$registro = Join-Path $estado 'actualizacion.log'
function Log($m) { Add-Content -Path $registro -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $m) }
function G { & git -C $repo @args }

# Una sola ejecución a la vez.
try { $bloqueo = [System.IO.File]::Open((Join-Path $estado 'actualizacion.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
catch { exit 0 }

try {
    # Si Docker aún no arrancó (por ejemplo tras reiniciar), se reintenta en un minuto.
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { exit 0 }

    $env:GIT_TERMINAL_PROMPT = '0'
    G fetch -q origin $rama 2>$null
    if ($LASTEXITCODE -ne 0) { Log 'AVISO: no se pudo consultar GitHub.'; exit 0 }
    $local = (G rev-parse HEAD).Trim()
    $remoto = (G rev-parse "origin/$rama").Trim()
    if ($local -eq $remoto) { exit 0 }
    $fallido = Join-Path $estado 'commit_fallido'
    if ((Test-Path $fallido) -and ((Get-Content $fallido -Raw).Trim() -eq $remoto)) { exit 0 }

    Log "Hay cambios: $($local.Substring(0,7)) -> $($remoto.Substring(0,7))"
    if ((G branch --show-current).Trim() -ne $rama) { Log "ERROR: el checkout no está en la rama $rama"; exit 1 }
    if (G status --porcelain) { Log 'ERROR: hay cambios locales en el checkout; no se sobrescriben'; exit 1 }
    G merge-base --is-ancestor $local $remoto
    if ($LASTEXITCODE -ne 0) { Log 'ERROR: la historia local diverge de GitHub; requiere revisión manual'; exit 1 }

    G diff --quiet $local $remoto -- . ':(exclude)docs' ':(exclude)LICENSE' ':(exclude)README.md'
    if ($LASTEXITCODE -eq 0) {
        G merge -q --ff-only $remoto
        Log 'Solo cambió contenido ajeno al servidor; no se reinicia nada.'
        exit 0
    }

    $corriendo = docker compose ps --status running respaldo
    if ($corriendo -match 'respaldo') {
        Log 'Respaldo previo...'
        docker compose exec -T respaldo bash /respaldar.sh una-vez *> (Join-Path $estado 'respaldo.log')
        if ($LASTEXITCODE -ne 0) { Log "ERROR: el respaldo previo falló; no se actualiza. Ver $estado\respaldo.log"; exit 1 }
    }

    G merge -q --ff-only $remoto
    if ($LASTEXITCODE -ne 0) { Log 'ERROR: merge falló'; exit 1 }

    $puerto = ((Get-Content .env -ErrorAction SilentlyContinue | Where-Object { $_ -match '^BACKEND_PORT=' }) -replace '^BACKEND_PORT=', '').Trim()
    if (-not $puerto) { $puerto = '8000' }
    function EsperarApi {
        for ($i = 0; $i -lt 60; $i++) {
            try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$puerto/" | Out-Null; return $true }
            catch { Start-Sleep -Seconds 3 }
        }
        return $false
    }

    Log 'Reconstruyendo contenedores...'
    docker compose up -d --build *> (Join-Path $estado 'build.log')
    if (($LASTEXITCODE -eq 0) -and (EsperarApi)) {
        Log "Actualizado a $($remoto.Substring(0,7))."
        docker image prune -f *> $null
        exit 0
    }

    Log "ERROR: la API no arrancó con $($remoto.Substring(0,7)). Volviendo a $($local.Substring(0,7)) (ver $estado\build.log)."
    G reset -q --hard $local
    docker compose up -d --build *>> (Join-Path $estado 'build.log')
    if (EsperarApi) { Log "Servicio restaurado en $($local.Substring(0,7))." } else { Log 'ERROR: el servicio sigue sin responder; revisar manualmente.' }
    Log 'AVISO: si el commit nuevo traía migraciones, la base ya pudo cambiar; ver la guía.'
    Set-Content -Path $fallido -Value $remoto
    exit 1
}
finally { $bloqueo.Close() }
