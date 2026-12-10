# Запуск репетитора без Docker на Windows (PowerShell 5.1 и 7):
#   llama-server с моделью + сервис на http://localhost:8000. Ctrl+C гасит оба процесса.
#
#   powershell -ExecutionPolicy Bypass -File scripts\run_native.ps1
#
# Нужно: llama-server.exe (в PATH или путь в $env:LLAMA_SERVER), Python с
# `pip install -r requirements.txt`, модель в models\model.gguf (или путь в $env:MODEL_PATH).
# Флаги llama-server те же, что в образе: если есть bash (Git Bash), они берутся из
# scripts/llama_server_args.sh; иначе собираются здесь по тем же правилам.
$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Stop-WithError([string]$Message) {
    [Console]::Error.WriteLine("ОШИБКА запуска: $Message")
    exit 1
}

function Get-EnvOr([string]$Name, [string]$Default) {
    $v = [Environment]::GetEnvironmentVariable($Name)
    if ([string]::IsNullOrEmpty($v)) { return $Default }
    return $v
}

$ModelPath = Get-EnvOr 'MODEL_PATH' (Join-Path $Root 'models\model.gguf')
if (-not (Test-Path -LiteralPath $ModelPath -PathType Leaf)) {
    Stop-WithError "нет модели ${ModelPath}: положите GGUF-файл в models\model.gguf (см. README)"
}

$LlamaBin = Get-EnvOr 'LLAMA_SERVER' ''
if (-not $LlamaBin) {
    $cmd = Get-Command 'llama-server' -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { $LlamaBin = $cmd.Source }
}
if (-not $LlamaBin -or -not (Test-Path -LiteralPath $LlamaBin -PathType Leaf)) {
    Stop-WithError 'не найден llama-server: добавьте его в PATH или укажите $env:LLAMA_SERVER = "C:\путь\llama-server.exe"'
}

$Py = Get-EnvOr 'PY' ''
if (-not $Py) {
    foreach ($name in 'python', 'python3', 'py') {
        $c = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { $Py = $c.Source; break }
    }
}
if (-not $Py) { Stop-WithError 'не найден Python 3' }

$Port = Get-EnvOr 'PORT' '8000'
$ApiHost = Get-EnvOr 'HOST' '127.0.0.1'
$Wait = [int](Get-EnvOr 'LLAMA_WAIT' '60')
$LlamaHost = Get-EnvOr 'LLAMA_SERVER_HOST' '127.0.0.1'
$LlamaPort = Get-EnvOr 'LLAMA_SERVER_PORT' '8081'
# потоки: 4, но не больше ядер машины
$Threads = Get-EnvOr 'LLAMA_THREADS' ([string][Math]::Min(4, [Environment]::ProcessorCount))

# флаги: из общего scripts/llama_server_args.sh, если есть bash; иначе те же правила здесь
$ArgLine = $null
$bash = Get-Command 'bash' -CommandType Application -ErrorAction SilentlyContinue |
    Where-Object { $_.Source -notmatch '\\Windows\\System32\\' } | Select-Object -First 1
if ($bash) {
    $env:LLAMA_THREADS = $Threads
    $env:LLAMA_SERVER_HOST = $LlamaHost
    $env:LLAMA_SERVER_PORT = $LlamaPort
    try { $ArgLine = (& $bash.Source 'scripts/llama_server_args.sh' 2>$null | Out-String).Trim() } catch { $ArgLine = $null }
}
if (-not $ArgLine) {
    $ArgLine = "--host $LlamaHost --port $LlamaPort -t $Threads -c $(Get-EnvOr 'LLAMA_CTX' '2048') " +
               "-np $(Get-EnvOr 'LLAMA_PARALLEL' '1') --log-disable $(Get-EnvOr 'LLAMA_EXTRA' '')"
    $ArgLine = $ArgLine.Trim()
}

$env:TUTOR_BACKEND = Get-EnvOr 'TUTOR_BACKEND' 'llamacpp'
$env:LLAMA_URL = Get-EnvOr 'LLAMA_URL' "http://${LlamaHost}:${LlamaPort}"
$env:FEWSHOT_K = Get-EnvOr 'FEWSHOT_K' '1'   # как в образе (Dockerfile)
$env:FEWSHOT_MODE = Get-EnvOr 'FEWSHOT_MODE' 'lookup'
$env:TUTOR_REF_LOOKUP = Get-EnvOr 'TUTOR_REF_LOOKUP' '1'
$env:TUTOR_REF_FIELDS = Get-EnvOr 'TUTOR_REF_FIELDS' 'check'

$llama = $null
$api = $null
try {
    $llamaArgs = "-m `"$ModelPath`" $ArgLine"
    $llama = Start-Process -FilePath $LlamaBin -ArgumentList $llamaArgs -NoNewWindow -PassThru
    $health = "http://${LlamaHost}:${LlamaPort}/health"

    $ready = $false
    for ($i = 0; $i -lt $Wait; $i++) {
        if ($llama.HasExited) { Stop-WithError "llama-server завершился с кодом $($llama.ExitCode) при загрузке $ModelPath" }
        try {
            $r = Invoke-WebRequest -Uri $health -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { Stop-WithError "llama-server не ответил на $health за $Wait с" }
    [Console]::Error.WriteLine("llama-server готов: $ModelPath, флаги: $ArgLine")

    $api = Start-Process -FilePath $Py -ArgumentList "-m uvicorn app.server:app --host $ApiHost --port $Port" `
        -NoNewWindow -PassThru -WorkingDirectory $Root
    [Console]::Error.WriteLine("Репетитор: http://localhost:$Port  (Ctrl+C — остановить)")

    # выходим, как только завершится любой из двух процессов; finally гасит второй
    while (-not $llama.HasExited -and -not $api.HasExited) { Start-Sleep -Milliseconds 500 }
    Stop-WithError 'один из процессов завершился (llama-server или сервис), останавливаю оба'
}
finally {
    # срабатывает и по Ctrl+C: гасим оба процесса вместе с дочерними
    foreach ($p in @($api, $llama)) {
        if ($p -and -not $p.HasExited) {
            & taskkill.exe /PID $p.Id /T /F 2>$null | Out-Null
        }
    }
}
