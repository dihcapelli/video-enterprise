# Gera a versao portatil do Studio 16-bit para Windows x64.
# Baixa o "Windows embeddable package" oficial do Python, habilita o pip
# e instala as dependencias dentro de runtime\python. Depois disso a pasta
# inteira roda em qualquer Windows 10/11 64-bit sem instalar nada.
#
# Uso:  powershell -ExecutionPolicy Bypass -File tools\build_portable.ps1 [-NoZip] [-PythonVersion 3.12.10]
param(
    [string]$PythonVersion = "3.12.10",
    [switch]$NoZip
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root = Split-Path -Parent $PSScriptRoot
$Runtime = Join-Path $Root "runtime\python"
$Tmp = Join-Path $env:TEMP "studio16-build"
New-Item -ItemType Directory -Force -Path $Tmp | Out-Null

function Step($msg) { Write-Host ""; Write-Host ">> $msg" -ForegroundColor Yellow }

# 1. Python embeddable
if (-not (Test-Path (Join-Path $Runtime "python.exe"))) {
    Step "Baixando Python $PythonVersion portatil..."
    $zip = Join-Path $Tmp "python-embed.zip"
    $url = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
    Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
    Expand-Archive -Path $zip -DestinationPath $Runtime -Force
} else {
    Step "Python portatil ja existe em runtime\python (reaproveitando)."
}
$Py = Join-Path $Runtime "python.exe"

# 2. Habilita site-packages (por padrao o embeddable ignora 'import site')
$pth = Get-ChildItem -Path $Runtime -Filter "python*._pth" | Select-Object -First 1
if (-not $pth) { throw "Arquivo ._pth nao encontrado em $Runtime" }
$lines = Get-Content $pth.FullName
$lines = $lines | ForEach-Object { if ($_ -match '^\s*#\s*import site') { 'import site' } else { $_ } }
if (-not ($lines -contains 'Lib\site-packages')) { $lines = @($lines) + 'Lib\site-packages' }
Set-Content -Path $pth.FullName -Value $lines -Encoding ASCII

# 3. pip
$ErrorActionPreference = "Continue"
& $Py -m pip --version *> $null
$hasPip = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = "Stop"
if (-not $hasPip) {
    Step "Instalando pip..."
    $getpip = Join-Path $Tmp "get-pip.py"
    Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $getpip -UseBasicParsing
    & $Py $getpip --no-warn-script-location -q
    if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar o pip" }
}

# 4. Dependencias
Step "Instalando dependencias..."
& $Py -m pip install --disable-pip-version-check --no-warn-script-location -q -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Falha ao instalar dependencias" }

# 5. Teste rapido
Step "Verificando..."
& $Py -c "import sys; sys.path.insert(0, r'$Root\backend'); import app.main; print('OK - Studio pronto')"
if ($LASTEXITCODE -ne 0) { throw "Verificacao falhou" }

# 6. Zip para distribuir (sem dados, sem .git)
if (-not $NoZip) {
    Step "Gerando dist\Studio16-Portable-win64.zip ..."
    $Stage = Join-Path $Tmp "Studio16"
    if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
    New-Item -ItemType Directory -Force -Path $Stage | Out-Null
    $exclude = @(".git", ".venv", "dist", "data", ".pytest_cache", ".ruff_cache")
    Get-ChildItem -Path $Root -Force | Where-Object { $exclude -notcontains $_.Name } | ForEach-Object {
        Copy-Item -Path $_.FullName -Destination $Stage -Recurse -Force
    }
    Get-ChildItem -Path $Stage -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
    $Dist = Join-Path $Root "dist"
    New-Item -ItemType Directory -Force -Path $Dist | Out-Null
    $Out = Join-Path $Dist "Studio16-Portable-win64.zip"
    if (Test-Path $Out) { Remove-Item -Force $Out }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($Stage, $Out, [IO.Compression.CompressionLevel]::Optimal, $true)
    Remove-Item -Recurse -Force $Stage
    Write-Host "Zip criado: $Out" -ForegroundColor Green
}

Write-Host ""
Write-Host "Pronto! Esta pasta agora e portatil." -ForegroundColor Green
Write-Host "Para usar: clique duas vezes em 'Iniciar Studio.bat'."
Write-Host "Seus dados ficam em data\studio.db (copie a pasta inteira para levar junto)."
