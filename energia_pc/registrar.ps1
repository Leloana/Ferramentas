# Registrador de consumo de energia do PC (roda escondido, iniciado pelo Agendador de Tarefas).
# A cada minuto grava em dados\AAAA-MM.csv: energia do processador (medidor RAPL do Windows),
# da placa de video (nvidia-smi) e a estimativa na tomada.
$ErrorActionPreference = 'SilentlyContinue'
$raiz  = $PSScriptRoot
$cfg   = Get-Content (Join-Path $raiz 'config.json') -Raw | ConvertFrom-Json
$dados = Join-Path $raiz 'dados'
New-Item -ItemType Directory -Force $dados | Out-Null

# Evita duas copias rodando ao mesmo tempo
$mutex = New-Object System.Threading.Mutex($false, 'Global\EnergiaPC_Registrador')
if (-not $mutex.WaitOne(0)) { exit }

# Nome do contador depende do idioma do Windows: acha pelo indice
function Get-CaminhoRapl {
    foreach ($nome in 'Medidor de Energia', 'Energy Meter') {
        $s = Get-Counter -ListSet $nome -ErrorAction SilentlyContinue
        if ($s) {
            $p = $s.PathsWithInstances | Where-Object { $_ -match 'rapl_package0_pkg\)\\(Energia|Energy)$' } | Select-Object -First 1
            if ($p) { return $p }
        }
    }
    return $null
}
$caminho = Get-CaminhoRapl

function Get-EnergiaCpuWh {
    # Contador cumulativo em picowatt-hora
    if (-not $caminho) { return $null }
    $v = (Get-Counter $caminho -ErrorAction SilentlyContinue).CounterSamples[0].RawValue
    if ($null -eq $v) { return $null }
    return [double]$v / 1e12
}

function Get-PotenciaGpu {
    $o = & nvidia-smi --query-gpu=power.draw,utilization.gpu --format=csv,noheader,nounits 2>$null
    if (-not $o) { return @(0.0, 0.0) }
    $tot = 0.0; $uso = 0.0
    foreach ($l in @($o)) {
        $p = $l -split ','
        $tot += [double]::Parse($p[0].Trim(), [Globalization.CultureInfo]::InvariantCulture)
        $uso  = [math]::Max($uso, [double]$p[1].Trim())
    }
    return @($tot, $uso)
}

$intervalo = [int]$cfg.intervalo_segundos
$maxDt     = $intervalo * 2.5   # acima disso houve suspensao: nao conta o buraco
$inv       = [Globalization.CultureInfo]::InvariantCulture

$cpuAnt = Get-EnergiaCpuWh
$gpuAnt = (Get-PotenciaGpu)[0]
$tAnt   = Get-Date

while ($true) {
    Start-Sleep -Seconds $intervalo
    $t   = Get-Date
    $dt  = ($t - $tAnt).TotalSeconds
    $cpu = Get-EnergiaCpuWh
    $g   = Get-PotenciaGpu
    $gpuW = $g[0]

    if ($dt -gt 0 -and $dt -le $maxDt) {
        $h = $dt / 3600
        if ($null -ne $cpu -and $null -ne $cpuAnt -and $cpu -ge $cpuAnt) {
            $cpuWh = $cpu - $cpuAnt
        } else {
            $cpuWh = [double]$cfg.cpu_watts_sem_sensor * $h
        }
        $gpuWh   = (($gpuW + $gpuAnt) / 2) * $h
        $restoWh = [double]$cfg.resto_do_pc_watts * $h
        $tomWh   = ($cpuWh + $gpuWh + $restoWh) / [double]$cfg.eficiencia_fonte

        $arq = Join-Path $dados ($t.ToString('yyyy-MM') + '.csv')
        if (-not (Test-Path $arq)) {
            [IO.File]::AppendAllText($arq, "data_hora,segundos,cpu_w,gpu_w,gpu_uso,cpu_wh,gpu_wh,tomada_wh`n")
        }
        $linha = [string]::Format($inv, '{0},{1:F0},{2:F1},{3:F1},{4:F0},{5:F4},{6:F4},{7:F4}',
            $t.ToString('yyyy-MM-dd HH:mm:ss'), $dt, ($cpuWh / $h), $gpuW, $g[1], $cpuWh, $gpuWh, $tomWh)
        [IO.File]::AppendAllText($arq, $linha + "`n")
    }
    $cpuAnt = $cpu; $gpuAnt = $gpuW; $tAnt = $t
}
