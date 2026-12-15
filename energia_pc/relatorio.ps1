# Mostra o consumo estimado na tomada de cada PC: hoje, ultimos 7 dias, mes e projecao, com custo em R$.
# Os dados das maquinas remotas (config.json -> maquinas_remotas) sao copiados por SSH a cada execucao.
# Uso: .\relatorio.ps1            (mes atual)
#      .\relatorio.ps1 2026-11    (outro mes)
param([string]$Mes = (Get-Date).ToString('yyyy-MM'))

$raiz = $PSScriptRoot
$cfg  = Get-Content (Join-Path $raiz 'config.json') -Raw | ConvertFrom-Json
$tar  = [double]$cfg.tarifa_kwh
$inv  = [Globalization.CultureInfo]::InvariantCulture
$br   = [Globalization.CultureInfo]::GetCultureInfo('pt-BR')
$hoje = (Get-Date).Date
$ini  = [datetime]::ParseExact($Mes + '-01', 'yyyy-MM-dd', $inv)
$ehMesAtual = $Mes -eq (Get-Date).ToString('yyyy-MM')

function Read-Dados($pasta, [switch]$Utc) {
    foreach ($a in Get-ChildItem $pasta -Filter '*.csv' -ErrorAction SilentlyContinue) {
        Import-Csv $a.FullName | ForEach-Object {
            [pscustomobject]@{
                T   = $(if ($Utc) {
                        [datetime]::SpecifyKind([datetime]::ParseExact($_.data_hora, 'yyyy-MM-dd HH:mm:ss', $inv), 'Utc').ToLocalTime()
                      } else { [datetime]::ParseExact($_.data_hora, 'yyyy-MM-dd HH:mm:ss', $inv) })
                Seg = [double]::Parse($_.segundos, $inv)
                Cpu = [double]::Parse($_.cpu_wh, $inv)
                Gpu = [double]::Parse($_.gpu_wh, $inv)
                Tom = [double]::Parse($_.tomada_wh, $inv)
            }
        }
    }
}

function Get-Resumo($itens) {
    $h   = ($itens | Measure-Object Seg -Sum).Sum / 3600
    $kwh = ($itens | Measure-Object Tom -Sum).Sum / 1000
    [pscustomobject]@{ Horas = $h; KWh = $kwh; Custo = $kwh * $tar; Media = if ($h) { $kwh * 1000 / $h } else { 0 } }
}
function Format-Linha($rotulo, $r) {
    '  {0,-16} {1,7:N1} h   {2,7:N2} kWh   R$ {3,7:N2}   media {4,4:N0} W' -f $rotulo, $r.Horas, $r.KWh, $r.Custo, $r.Media
}

# Projecao: media diaria desde a primeira leitura x dias do mes (supoe o mesmo padrao de uso)
function Get-Projecao($doMes) {
    if (-not $ehMesAtual -or -not $doMes.Count) { return $null }
    $primeiro = ($doMes | Measure-Object T -Minimum).Minimum
    $dias = ((Get-Date) - $primeiro).TotalDays
    if ($dias -lt 1) { return $null }
    $f = [datetime]::DaysInMonth($ini.Year, $ini.Month) / $dias
    $r = Get-Resumo $doMes
    [pscustomobject]@{ KWh = $r.KWh * $f; Custo = $r.Custo * $f }
}

function Show-Maquina($nome, $linhas) {
    $doMes = @($linhas | Where-Object { $_.T.ToString('yyyy-MM') -eq $Mes })
    Write-Host $nome -ForegroundColor Cyan
    if (-not $doMes.Count) { Write-Host '  sem dados neste mes'; Write-Host ''; return $null }
    Write-Host (Format-Linha 'Hoje'           (Get-Resumo @($linhas | Where-Object { $_.T -ge $hoje })))
    Write-Host (Format-Linha 'Ultimos 7 dias' (Get-Resumo @($linhas | Where-Object { $_.T -ge $hoje.AddDays(-6) })))
    $rm = Get-Resumo $doMes
    Write-Host (Format-Linha 'No mes' $rm)
    $p = Get-Projecao $doMes
    if ($p) { Write-Host ('  {0,-16} {1,7}     {2,7:N2} kWh   R$ {3,7:N2}' -f 'Projecao do mes', '', $p.KWh, $p.Custo) -ForegroundColor Yellow }

    $cpu = ($doMes | Measure-Object Cpu -Sum).Sum; $gpu = ($doMes | Measure-Object Gpu -Sum).Sum
    $tom = ($doMes | Measure-Object Tom -Sum).Sum
    if ($tom -gt 0) {
        $partes = @('processador {0:P0}' -f ($cpu / $tom))
        if ($gpu -gt 0) { $partes += 'placa de video {0:P0}' -f ($gpu / $tom) }
        $partes += 'resto do PC e perda da fonte {0:P0}' -f (1 - ($cpu + $gpu) / $tom)
        Write-Host ('  De onde veio: ' + ($partes -join ' | ')) -ForegroundColor DarkGray
    }
    Write-Host '  Por dia:' -ForegroundColor DarkCyan
    $doMes | Group-Object { $_.T.ToString('yyyy-MM-dd') } | Sort-Object Name | ForEach-Object {
        $r = Get-Resumo $_.Group
        $barra = '#' * [math]::Min(40, [math]::Round($r.KWh * 10))
        Write-Host ('  {0}  {1,5:N1} h  {2,5:N2} kWh  R$ {3,5:N2}  {4}' -f `
            [datetime]::ParseExact($_.Name, 'yyyy-MM-dd', $inv).ToString('dd/MM ddd', $br), $r.Horas, $r.KWh, $r.Custo, $barra)
    }
    Write-Host ''
    [pscustomobject]@{ Mes = $rm; Proj = $p }
}

Write-Host ''
Write-Host ('Consumo na tomada (estimado) - {0}   |   tarifa R$ {1:N2}/kWh, sem monitores' -f $ini.ToString('MMMM yyyy', $br), $tar) -ForegroundColor White
Write-Host ''

$totais = @()
$totais += Show-Maquina 'Este PC' @(Read-Dados (Join-Path $raiz 'dados'))

foreach ($m in @($cfg.maquinas_remotas)) {
    if (-not $m) { continue }
    $local = Join-Path $raiz ('dados_' + ($m.nome -replace '[^\w]+', '_'))
    New-Item -ItemType Directory -Force $local | Out-Null
    & scp -q -o BatchMode=yes -o ConnectTimeout=5 "$($m.ssh):$($m.pasta)/*.csv" $local 2>$null
    if ($LASTEXITCODE -ne 0) { Write-Host "($($m.nome): sem conexao, usando a ultima copia)" -ForegroundColor DarkGray }
    $totais += Show-Maquina $m.nome @(Read-Dados $local -Utc:([bool]$m.relogio_utc))
}

$validos = @($totais | Where-Object { $_ })
if ($validos.Count -gt 1) {
    $kwh = ($validos | ForEach-Object { $_.Mes.KWh } | Measure-Object -Sum).Sum
    Write-Host ('TOTAL no mes      {0,7:N2} kWh   R$ {1,7:N2}' -f $kwh, ($kwh * $tar)) -ForegroundColor Green
    $proj = @($validos | Where-Object { $_.Proj })
    if ($proj.Count -eq $validos.Count) {
        $pk = ($proj | ForEach-Object { $_.Proj.KWh } | Measure-Object -Sum).Sum
        Write-Host ('TOTAL projetado   {0,7:N2} kWh   R$ {1,7:N2}' -f $pk, ($pk * $tar)) -ForegroundColor Green
    }
    Write-Host ''
}
