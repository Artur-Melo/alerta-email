# Remove as tarefas do Alerta de Email do Agendador do Windows.

[CmdletBinding()]
param(
    [string]$Pattern = "AlertaEmail-*"
)

$ErrorActionPreference = "Stop"

$tasks = Get-ScheduledTask -TaskName $Pattern -ErrorAction SilentlyContinue
if (-not $tasks) {
    Write-Host "Nenhuma tarefa encontrada com o padrao $Pattern."
    exit 0
}

foreach ($task in $tasks) {
    Unregister-ScheduledTask -TaskName $task.TaskName -Confirm:$false
    Write-Host "Removida: $($task.TaskName)"
}

Write-Host "Concluido."
