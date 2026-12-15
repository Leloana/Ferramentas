# ⚡ Energia do PC

Registra quanto o PC gasta de energia e quanto isso custa na conta de luz, sem tomada medidora.

## Como mede

A cada minuto (só com o PC acordado; suspenso ou desligado não conta):

| Parte | Fonte | Precisão |
|---|---|---|
| Processador | Medidor de energia RAPL do próprio Windows (contador "Medidor de Energia", cumulativo em pWh) | Medido |
| Placa de vídeo | `nvidia-smi` (potência da placa inteira) | Medido |
| Resto do PC (placa-mãe, RAM, SSD, ventoinhas) | Valor fixo `resto_do_pc_watts` | Estimado |
| Perda da fonte | Divide tudo por `eficiencia_fonte` | Estimado |

Resultado: estimativa na tomada com erro esperado de ~10%. **Não inclui o monitor.**

## Onde ele aparece

- Programa: `MedidorEnergia.exe` (compilado de `MedidorEnergia.cs` pelo `instalar.ps1`, com o `csc` que já vem no Windows).
- Gerenciador de Tarefas → Processos em segundo plano: **Medidor de Energia do PC** (~35 MB, CPU ~0%).
- Agendador de Tarefas: tarefa **Medidor de Energia do PC**, ao entrar no Windows (não aparece na aba "Aplicativos de inicialização", que só lista atalhos e Registro).

## Uso

```powershell
cd energia_pc
.\instalar.ps1            # compila, põe na inicialização do Windows e já começa a gravar
.\relatorio.ps1           # hoje, últimos 7 dias, mês, projeção e gráfico por dia
.\relatorio.ps1 2026-11   # outro mês
.\instalar.ps1 -Remover   # tira da inicialização (mantém os dados)
```

Os dados ficam em `dados\AAAA-MM.csv` (fora do git).

## PC do corredor (Linux, ligado 24/7)

`corredor/` tem a versão Linux: `medidor_energia.py` (stdlib) lê o RAPL do processador em
`/sys/class/powercap/intel-rapl:0` e grava no mesmo formato em `/var/lib/medidor-energia/`, como
serviço systemd `medidor-energia` (root, porque `energy_uj` só o root lê). Instalar ou atualizar:

```powershell
scp corredor/* leloana@192.168.15.200:medidor-energia/
ssh -t leloana@192.168.15.200 "sudo sh ~/medidor-energia/instalar.sh"
```

O Xeon E5-2630 v4 só expõe o pacote (sem domínio de memória), então placa-mãe X99, memória,
SSDs, rede e ventoinhas entram como `resto_do_pc_watts` (20 W) e a fonte genérica como 80% de
eficiência (`corredor/config.json`).

O `relatorio.ps1` copia esses dados por SSH (`maquinas_remotas` no `config.json`) para
`dados_PC_do_corredor\` e mostra cada PC e o total. Sem conexão, usa a última cópia.

## Configuração (`config.json`)

- `tarifa_kwh`: R$ por kWh com impostos. Padrão 1,02 (Copel residencial B1, dez/2026, ICMS 19% + PIS/Cofins, bandeira verde). Para o valor exato, divida o total da conta pelos kWh dela.
- `resto_do_pc_watts`: consumo do restante do PC (padrão 35 W).
- `eficiencia_fonte`: eficiência da fonte (padrão 0,88).
- `cpu_watts_sem_sensor`: usado só se o contador RAPL sumir.
