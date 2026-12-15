// Medidor de Energia do PC: roda escondido e a cada minuto grava em dados\AAAA-MM.csv
// a energia do processador (medidor RAPL do Windows), da placa de video (nvidia-smi)
// e a estimativa na tomada. Compilado por instalar.ps1 com o csc do .NET Framework (C# 5).
using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Threading;

[assembly: AssemblyTitle("Medidor de Energia do PC")]
[assembly: AssemblyProduct("Medidor de Energia do PC")]
[assembly: AssemblyDescription("Registra o consumo de energia do PC")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class MedidorEnergia
{
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    static string pasta;
    static PerformanceCounter rapl;

    static double Cfg(string json, string chave, double padrao)
    {
        Match m = Regex.Match(json, "\"" + chave + "\"\\s*:\\s*([0-9.]+)");
        return m.Success ? double.Parse(m.Groups[1].Value, Inv) : padrao;
    }

    static void AbrirRapl()
    {
        foreach (string cat in new[] { "Medidor de Energia", "Energy Meter" })
        {
            try
            {
                if (!PerformanceCounterCategory.Exists(cat)) continue;
                var c = new PerformanceCounterCategory(cat);
                foreach (string inst in c.GetInstanceNames())
                {
                    if (inst.ToLowerInvariant() != "rapl_package0_pkg") continue;
                    foreach (string nome in new[] { "Energia", "Energy" })
                        if (c.CounterExists(nome)) { rapl = new PerformanceCounter(cat, nome, inst, true); return; }
                }
            }
            catch { }
        }
    }

    // Contador cumulativo em picowatt-hora; devolve Wh, ou NaN sem sensor
    static double EnergiaCpuWh()
    {
        if (rapl == null) return double.NaN;
        try { return rapl.RawValue / 1e12; } catch { return double.NaN; }
    }

    static double[] PotenciaGpu()
    {
        double tot = 0, uso = 0;
        try
        {
            var psi = new ProcessStartInfo("nvidia-smi",
                "--query-gpu=power.draw,utilization.gpu --format=csv,noheader,nounits");
            psi.UseShellExecute = false; psi.RedirectStandardOutput = true; psi.CreateNoWindow = true;
            using (Process p = Process.Start(psi))
            {
                string saida = p.StandardOutput.ReadToEnd();
                p.WaitForExit(10000);
                foreach (string l in saida.Split(new[] { '\n' }, StringSplitOptions.RemoveEmptyEntries))
                {
                    string[] c = l.Split(',');
                    if (c.Length < 2) continue;
                    double w;
                    if (double.TryParse(c[0].Trim(), NumberStyles.Float, Inv, out w)) tot += w;
                    double u;
                    if (double.TryParse(c[1].Trim(), NumberStyles.Float, Inv, out u)) uso = Math.Max(uso, u);
                }
            }
        }
        catch { }
        return new[] { tot, uso };
    }

    static void Main()
    {
        bool novo;
        using (var mutex = new Mutex(true, "Global\\EnergiaPC_Registrador", out novo))
        {
            if (!novo) return;
            pasta = AppDomain.CurrentDomain.BaseDirectory;
            string json = File.ReadAllText(Path.Combine(pasta, "config.json"));
            int intervalo = (int)Cfg(json, "intervalo_segundos", 60);
            double resto = Cfg(json, "resto_do_pc_watts", 35);
            double efic = Cfg(json, "eficiencia_fonte", 0.88);
            double cpuSem = Cfg(json, "cpu_watts_sem_sensor", 30);
            string dados = Path.Combine(pasta, "dados");
            Directory.CreateDirectory(dados);
            AbrirRapl();

            double cpuAnt = EnergiaCpuWh();
            double gpuAnt = PotenciaGpu()[0];
            DateTime tAnt = DateTime.Now;
            double maxDt = intervalo * 2.5; // acima disso houve suspensao: nao conta o buraco

            while (true)
            {
                Thread.Sleep(intervalo * 1000);
                try
                {
                    DateTime t = DateTime.Now;
                    double dt = (t - tAnt).TotalSeconds;
                    double cpu = EnergiaCpuWh();
                    double[] g = PotenciaGpu();
                    if (dt > 0 && dt <= maxDt)
                    {
                        double h = dt / 3600;
                        double cpuWh = (!double.IsNaN(cpu) && !double.IsNaN(cpuAnt) && cpu >= cpuAnt)
                            ? cpu - cpuAnt : cpuSem * h;
                        double gpuWh = (g[0] + gpuAnt) / 2 * h;
                        double tomWh = (cpuWh + gpuWh + resto * h) / efic;
                        string arq = Path.Combine(dados, t.ToString("yyyy-MM", Inv) + ".csv");
                        if (!File.Exists(arq))
                            File.AppendAllText(arq, "data_hora,segundos,cpu_w,gpu_w,gpu_uso,cpu_wh,gpu_wh,tomada_wh\n");
                        File.AppendAllText(arq, string.Format(Inv,
                            "{0},{1:F0},{2:F1},{3:F1},{4:F0},{5:F4},{6:F4},{7:F4}\n",
                            t.ToString("yyyy-MM-dd HH:mm:ss", Inv), dt, cpuWh / h, g[0], g[1], cpuWh, gpuWh, tomWh));
                    }
                    cpuAnt = cpu; gpuAnt = g[0]; tAnt = t;
                }
                catch { }
            }
        }
    }
}
