# Instala o caçador de ofertas no Agendador de Tarefas do Windows (roda a cada 15 min, sem janela).
# Uso:  powershell -ExecutionPolicy Bypass -File instalar_windows.ps1
param([int]$Minutos = 15, [string]$Nome = "Cacador de Ofertas")

$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

if (-not (Test-Path ".venv\Scripts\pythonw.exe")) {
    python -m venv .venv
}
& ".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
}

$pyw = Join-Path $dir ".venv\Scripts\pythonw.exe"
$args = "`"$(Join-Path $dir 'run.py')`" --once --log-file `"$(Join-Path $dir 'data\agente.log')`""
$action = New-ScheduledTaskAction -Execute $pyw -Argument $args -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes $Minutos) -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $Nome -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Detecta ofertas muito abaixo da mediana e avisa no Telegram" -Force | Out-Null
Write-Host "Tarefa '$Nome' criada: roda a cada $Minutos min enquanto você estiver conectado no Windows."
Write-Host "Log: $(Join-Path $dir 'data\agente.log')"
