# Registra as tarefas diarias do Alerta de Email no Agendador do Windows.
# Uso:
#   powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -Times "07:00","16:00"

[CmdletBinding()]
param(
    [string]$ProjectDir = "",
    [string[]]$Times = @("08:00", "15:00")
)

$ErrorActionPreference = "Stop"

if (-not $ProjectDir) {
    $ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}

$runPy = Join-Path $ProjectDir "run.py"
if (-not (Test-Path $runPy)) {
    throw "Nao encontrei run.py em $ProjectDir"
}

$pyw = Get-Command pyw.exe -ErrorAction SilentlyContinue
if ($pyw) {
    $exe = $pyw.Source
} else {
    $exe = (Get-Command py.exe -ErrorAction Stop).Source
}

Write-Host "Executavel: $exe"
Write-Host "Projeto:    $ProjectDir"
Write-Host ""

foreach ($time in $Times) {
    $suffix = $time.Replace(":", "h")
    $taskName = "AlertaEmail-$suffix"

    $action = New-ScheduledTaskAction -Execute $exe -Argument ('"' + $runPy + '"') -WorkingDirectory $ProjectDir
    $trigger = New-ScheduledTaskTrigger -Daily -At $time
    $settings = New-ScheduledTaskSettingsSet `
        -StartWhenAvailable `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 20) `
        -MultipleInstances IgnoreNew

    Register-ScheduledTask `
        -TaskName $taskName `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Description "Le os emails do Gmail e envia os importantes no Telegram." `
        -Force | Out-Null

    Write-Host "Tarefa criada: $taskName ($time)"
}

Write-Host ""
Write-Host "Pronto. Verifique com: Get-ScheduledTask -TaskName 'AlertaEmail-*'"
Write-Host "Teste manual:          Start-ScheduledTask -TaskName 'AlertaEmail-08h00'"
