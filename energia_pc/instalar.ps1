# Compila o MedidorEnergia.exe e registra no Agendador de Tarefas: abre escondido ao entrar no Windows.
# Uso: .\instalar.ps1           (compila, instala e ja inicia)
#      .\instalar.ps1 -Remover  (tira do Agendador e para; os dados ficam)
param([switch]$Remover)

$nome = 'Medidor de Energia do PC'
$exe  = Join-Path $PSScriptRoot 'MedidorEnergia.exe'
$fonte = Join-Path $PSScriptRoot 'MedidorEnergia.cs'

function Stop-Medidor {
    foreach ($t in $nome, 'EnergiaPC - Registrador') {   # o segundo e o nome antigo
        Stop-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
    }
    Get-Process MedidorEnergia -ErrorAction SilentlyContinue | Stop-Process -Force
    Get-CimInstance Win32_Process | Where-Object CommandLine -match 'registrar\.ps1' |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}

Stop-Medidor
Unregister-ScheduledTask -TaskName 'EnergiaPC - Registrador' -Confirm:$false -ErrorAction SilentlyContinue

if ($Remover) {
    Unregister-ScheduledTask -TaskName $nome -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host 'Medidor removido da inicializacao (os dados em dados\ foram mantidos).'
    exit
}

$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /optimize+ "/out:$exe" $fonte
if ($LASTEXITCODE -ne 0) { throw 'Falha ao compilar MedidorEnergia.cs' }

$acao    = New-ScheduledTaskAction -Execute $exe -WorkingDirectory $PSScriptRoot
$gatilho = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$opcoes  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $nome -Action $acao -Trigger $gatilho -Settings $opcoes -Principal $principal `
    -Description 'Registra o consumo de energia do PC (energia_pc).' -Force | Out-Null
Start-ScheduledTask -TaskName $nome
Write-Host "Instalado: '$nome' (MedidorEnergia.exe) abre sozinho ao entrar no Windows e ja esta rodando."
