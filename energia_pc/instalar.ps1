# Registra o registrador no Agendador de Tarefas: abre escondido ao entrar no Windows.
# Uso: .\instalar.ps1           (instala e ja inicia)
#      .\instalar.ps1 -Remover  (tira do Agendador e para)
param([switch]$Remover)

$nome = 'EnergiaPC - Registrador'
$script = Join-Path $PSScriptRoot 'registrar.ps1'

if ($Remover) {
    Stop-ScheduledTask -TaskName $nome -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $nome -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host 'Registrador removido da inicializacao (os dados em dados\ foram mantidos).'
    exit
}

$ps = (Get-Command pwsh -ErrorAction SilentlyContinue).Source
if (-not $ps) { $ps = (Get-Command powershell).Source }

# conhost --headless: roda sem nenhuma janela piscando
$acao = New-ScheduledTaskAction -Execute 'conhost.exe' `
    -Argument "--headless `"$ps`" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`"" `
    -WorkingDirectory $PSScriptRoot
$gatilho = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$opcoes  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $nome -Action $acao -Trigger $gatilho -Settings $opcoes -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $nome
Write-Host "Instalado: '$nome' abre sozinho ao entrar no Windows e ja esta rodando."
