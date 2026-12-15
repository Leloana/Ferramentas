# Mostra o consumo estimado na tomada: hoje, ultimos 7 dias, mes e projecao, com custo em R$.
# Uso: .\relatorio.ps1            (mes atual)
#      .\relatorio.ps1 2026-11    (outro mes)
param([string]$Mes = (Get-Date).ToString('yyyy-MM'))

$raiz = $PSScriptRoot
$cfg  = Get-Content (Join-Path $raiz 'config.json') -Raw | ConvertFrom-Json
$tar  = [double]$cfg.tarifa_kwh
$inv  = [Globalization.CultureInfo]::InvariantCulture
$br   = [Globalization.CultureInfo]::GetCultureInfo('pt-BR')

$arqs = Get-ChildItem (Join-Path $raiz 'dados') -Filter '*.csv' -ErrorAction SilentlyContinue
if (-not $arqs) { Write-Host 'Ainda nao ha dados. O registrador grava uma linha por minuto.'; exit }

$linhas = foreach ($a in $arqs) {
    Import-Csv $a.FullName | ForEach-Object {
        [pscustomobject]@{
            T   = [datetime]::ParseExact($_.data_hora, 'yyyy-MM-dd HH:mm:ss', $inv)
            Seg = [double]::Parse($_.segundos, $inv)
            Cpu = [double]::Parse($_.cpu_wh, $inv)
            Gpu = [double]::Parse($_.gpu_wh, $inv)
            Tom = [double]::Parse($_.tomada_wh, $inv)
        }
    }
}

function Resumo($itens) {
    $h   = ($itens | Measure-Object Seg -Sum).Sum / 3600
    $kwh = ($itens | Measure-Object Tom -Sum).Sum / 1000
    [pscustomobject]@{ Horas = $h; KWh = $kwh; Custo = $kwh * $tar; Media = if ($h) { $kwh * 1000 / $h } else { 0 } }
}
function Linha($rotulo, $r) {
    '{0,-18} {1,7:N1} h   {2,7:N2} kWh   R$ {3,7:N2}   media {4,4:N0} W' -f $rotulo, $r.Horas, $r.KWh, $r.Custo, $r.Media
}

$hoje = (Get-Date).Date
$doMes = @($linhas | Where-Object { $_.T.ToString('yyyy-MM') -eq $Mes })
$ini   = [datetime]::ParseExact($Mes + '-01', 'yyyy-MM-dd', $inv)

Write-Host ''
Write-Host ("Consumo do PC na tomada (estimado) - {0}" -f $ini.ToString('MMMM yyyy', $br)) -ForegroundColor Cyan
Write-Host ('Tarifa: R$ {0:N2}/kWh  |  nao inclui o monitor' -f $tar) -ForegroundColor DarkGray
Write-Host ''
Write-Host (Linha 'Hoje'          (Resumo @($linhas | Where-Object { $_.T -ge $hoje })))
Write-Host (Linha 'Ultimos 7 dias' (Resumo @($linhas | Where-Object { $_.T -ge $hoje.AddDays(-6) })))
$rm = Resumo $doMes
Write-Host (Linha 'No mes'        $rm)

if ($Mes -eq (Get-Date).ToString('yyyy-MM') -and $doMes.Count) {
    $primeiro = ($doMes | Measure-Object T -Minimum).Minimum.Date
    $diasCom  = ((Get-Date) - $primeiro).TotalDays
    $diasMes  = [datetime]::DaysInMonth($ini.Year, $ini.Month)
    if ($diasCom -ge 1) {
        $f = $diasMes / $diasCom
        Write-Host ('{0,-18} {1,7:N1} h   {2,7:N2} kWh   R$ {3,7:N2}' -f 'Projecao do mes', ($rm.Horas * $f), ($rm.KWh * $f), ($rm.Custo * $f)) -ForegroundColor Yellow
    }
}

$cpu = ($doMes | Measure-Object Cpu -Sum).Sum
$gpu = ($doMes | Measure-Object Gpu -Sum).Sum
$tom = ($doMes | Measure-Object Tom -Sum).Sum
if ($tom -gt 0) {
    Write-Host ''
    Write-Host ('De onde veio: processador {0:P0} | placa de video {1:P0} | resto do PC e perda da fonte {2:P0}' -f `
        ($cpu / $tom), ($gpu / $tom), (1 - ($cpu + $gpu) / $tom)) -ForegroundColor DarkGray
}

Write-Host ''
Write-Host 'Por dia:' -ForegroundColor Cyan
$doMes | Group-Object { $_.T.ToString('yyyy-MM-dd') } | Sort-Object Name | ForEach-Object {
    $r = Resumo $_.Group
    $barra = '#' * [math]::Min(40, [math]::Round($r.KWh * 10))
    Write-Host ('{0}  {1,5:N1} h  {2,5:N2} kWh  R$ {3,5:N2}  {4}' -f `
        [datetime]::ParseExact($_.Name, 'yyyy-MM-dd', $inv).ToString('dd/MM ddd', $br), $r.Horas, $r.KWh, $r.Custo, $barra)
}
Write-Host ''
