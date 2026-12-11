#!/usr/bin/env python3
"""
Analysis of the measurements: tables (CSV and LaTeX) and charts (PDF and PNG).

Usage:
    python investigacao/analise.py [--csv csv] [--logs logs] [--out resultados]

Input (the script skips a file that is missing):
    csv/instavel.csv   unstable link, no forced failure
    csv/queda.csv      a router is unplugged
    csv/cenario2.csv   the direct path of a router to the collector is cut ('f')
    logs/*.log         output of log_serial.py (gives the level of each sensor)
"""

import argparse
import bisect
import csv
import re
import statistics as st
from collections import defaultdict
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
NIVEIS = {"1": "250 ms", "2": "1 s", "3": "3 s", "4": "6 s", "?": "sem nível"}
DURACAO_MIN_S = 20   # ignore a shorter level segment (typing error)
LACUNA_MIN_S = 2.5   # a longer interval between two arrivals is an outage
ORDEM = "1234?"


# ------------------------------ Input ------------------------------

def ler_csv(caminho):
    """Return {sensor: [row]} in order of arrival. Each row has t, seq, rtt, caminho, rssi, perdas."""
    sensores = defaultdict(list)
    with open(caminho, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            try:
                sensores[r["sensor_origem"]].append({
                    "t": float(r["epoch_s"]),
                    "hora": r["timestamp_chegada"],
                    "seq": int(r["seq"]),
                    "rtt": int(r["rtt_anterior_ms"]),
                    "caminho": r["caminho"],
                    "rssi": [int(x) for x in r["potencias_dbm"].split(",")],
                })
            except (KeyError, TypeError, ValueError):
                print(f"AVISO: linha inválida em {caminho}: {r}")
    for s, linhas in sensores.items():
        sensores[s] = contar_perdas(linhas)
    return dict(sensores)


def contar_perdas(linhas):
    """Remove duplicates and set 'perdas': the sequence gap before each row."""
    saida, maior, vistos = [], None, set()
    for r in linhas:
        seq = r["seq"]
        if maior is None or seq < maior - 30 or (seq <= 3 and seq < maior):
            maior, vistos, r["perdas"] = seq, {seq}, 0   # start, or the sensor rebooted
        elif seq in vistos:
            continue
        elif seq > maior:
            r["perdas"] = seq - maior - 1
            maior = seq
        else:
            r["perdas"] = -1   # late message: it was counted as lost before
        vistos.add(seq)
        saida.append(r)
    return saida


def ler_logs(pasta):
    """Return (sensors, routers): lists of (time, text) for each board."""
    sensores, roteadores = defaultdict(list), defaultdict(list)
    for arq in sorted(Path(pasta).glob("*.log")):
        linhas = []
        for l in arq.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\] (.*)", l)
            if m:
                linhas.append((datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S.%f").timestamp(), m[2]))
        m = re.search(r"\[([SR]\d+)\]|INICIANDO (?:SENSOR|ROTEADOR) ([SR]\d+)",
                      "\n".join(x for _, x in linhas))
        if not m:
            print(f"AVISO: {arq} não identifica a placa. Ignorado.")
            continue
        placa = m[1] or m[2]
        (sensores if placa[0] == "S" else roteadores)[placa] += linhas
    for d in (sensores, roteadores):
        for placa in d:
            d[placa].sort(key=lambda x: x[0])
    return sensores, roteadores


def trechos_do_log(log):
    """Split a sensor log into segments (start, end, level, hysteresis)."""
    trechos, nivel, hist, ini = [], None, False, None
    for t, txt in log:
        m = re.search(r"\[CONFIG\] Nivel (\d)", txt)
        h = re.search(r"\[CONFIG\] Histerese.*: (ATIVADA|DESATIVADA)", txt)
        boot = "INICIANDO SENSOR" in txt
        if not (m or h or boot):
            continue
        if nivel:
            trechos.append((ini, t, nivel, hist))
        if boot:
            nivel, hist = "3", False   # default of the firmware
        elif m:
            nivel = m[1]
        else:
            hist = h[1] == "ATIVADA"
        ini = t
    if nivel:
        trechos.append((ini, log[-1][0], nivel, hist))
    return trechos


def trechos(sensor, linhas, logs, ini, fim):
    """Segments of a sensor inside the interval of the CSV file."""
    if sensor not in logs:
        print(f"AVISO: sem log de {sensor}; o nível dele é desconhecido.")
        return [(ini, fim, "?", False)]
    r = [(max(a, ini), min(b, fim), n, h) for a, b, n, h in trechos_do_log(logs[sensor])]
    return [x for x in r if x[1] - x[0] >= DURACAO_MIN_S]


# ----------------------------- Measures -----------------------------

def rotulo(nivel, hist):
    return NIVEIS[nivel] + (" + hist." if hist else "")


def entrega(linhas):
    """Delivery rate (%) from the sequence gaps."""
    perdas = sum(r["perdas"] for r in linhas)
    enviadas = sum(1 for r in linhas if r["perdas"] >= 0) + sum(max(r["perdas"], 0) for r in linhas)
    if not enviadas:
        return None, 0, 0
    perdidas = max(perdas, 0)
    return 100 * (enviadas - perdidas) / enviadas, enviadas, perdidas


def rtts(linhas):
    return [r["rtt"] for r in linhas if r["rtt"] >= 0]


def rssi_por_salto(linhas):
    """Return {'S1->R1': [dBm]}."""
    d = defaultdict(list)
    for r in linhas:
        nos = r["caminho"].split("->")
        for a, b, p in zip(nos, nos[1:], r["rssi"]):
            d[f"{a}->{b}"].append(p)
    return d


def trocas_de_pai(log, ini, fim):
    """Count (changes of parent, reconnections to the same parent) in a sensor log."""
    pai, trocas, voltas = None, 0, 0
    for t, txt in log:
        m = re.search(r"APROVADO! (\S+) fala", txt)
        if not m:
            continue
        if pai and ini <= t <= fim:
            if m[1] != pai:
                trocas += 1
            else:
                voltas += 1
        pai = m[1]
    return trocas, voltas


def trocas_no_csv(linhas):
    pais = [r["caminho"].split("->")[1] for r in linhas]
    return sum(a != b for a, b in zip(pais, pais[1:]))


def limites(dados):
    ts = [r["t"] for linhas in dados.values() for r in linhas]
    return min(ts), max(ts)


def medidas_gerais(nome, dados):
    for s, linhas in sorted(dados.items()):
        taxa, env, perd = entrega(linhas)
        r = rtts(linhas)
        yield {
            "arquivo": nome, "sensor": s, "enviadas": env, "perdidas": perd,
            "entrega_pct": round(taxa, 1) if taxa is not None else "",
            "rtt_mediano_ms": st.median(r) if r else "", "rtt_maior_ms": max(r) if r else "",
        }


def medidas_rssi(nome, dados):
    for s, linhas in sorted(dados.items()):
        for salto, v in sorted(rssi_por_salto(linhas).items()):
            yield {"arquivo": nome, "sensor": s, "salto": salto, "n": len(v),
                   "rssi_medio_dbm": round(st.mean(v), 1), "min": min(v), "max": max(v)}


def medidas_instavel(dados, logs):
    ini, fim = limites(dados)
    for s, linhas in sorted(dados.items()):
        rep = defaultdict(int)
        for a, b, nivel, hist in trechos(s, linhas, logs, ini, fim):
            rep[nivel, hist] += 1
            sub = [r for r in linhas if a <= r["t"] < b]
            if not sub:
                print(f"AVISO: {s}, nível {rotulo(nivel, hist)}: nenhuma mensagem chegou no trecho.")
            taxa, env, perd = entrega(sub)
            r = rtts(sub)
            tr, vo = trocas_de_pai(logs[s], a, b) if s in logs else (trocas_no_csv(sub), "")
            primeiro = [x["rssi"][0] for x in sub]
            yield {
                "nivel": nivel, "hist": hist, "rotulo": rotulo(nivel, hist), "sensor": s,
                "repeticao": rep[nivel, hist], "duracao_s": round(b - a), "enviadas": env,
                "perdidas": perd, "entrega_pct": round(taxa, 1) if taxa is not None else 0.0,
                "trocas": tr, "trocas_por_hora": round(tr * 3600 / (b - a), 1),
                "reconexoes_mesmo_pai": vo,
                # The sensor left its parent with no failure (it changed, or it came back to the same one).
                "abandonos_por_hora": round((tr + (vo or 0)) * 3600 / (b - a), 1),
                "rtt_mediano_ms": st.median(r) if r else "", "rtt_maior_ms": max(r) if r else "",
                "rssi_pai_dbm": round(st.mean(primeiro), 1) if primeiro else "",
            }


def lacuna(a, b, sensor, nivel, hist):
    return {
        "nivel": nivel, "hist": hist, "rotulo": rotulo(nivel, hist), "sensor": sensor,
        "inicio": a["hora"], "tempo_sem_entrega_s": round(b["t"] - a["t"], 1),
        "perdidas": max(b["perdas"], 0),
        "caminho_antes": a["caminho"], "caminho_depois": b["caminho"],
    }


def ler_quedas(pasta):
    """Times of the router drops that rodar_testes.py made."""
    return [float(r["epoch_s"]) for arq in Path(pasta).glob("eventos_*.csv")
            for r in csv.DictReader(arq.open(encoding="utf-8")) if r["evento"] == "queda"]


def medidas_quedas(dados, logs, quedas=()):
    """One row for each outage. 'trocou' tells if the parent of the sensor changed."""
    ini, fim = limites(dados)
    for s, linhas in sorted(dados.items()):
        segs = trechos(s, linhas, logs, ini, fim)
        for a, b in zip(linhas, linhas[1:]):
            if b["t"] - a["t"] < LACUNA_MIN_S:
                continue
            seg = next((x for x in segs if x[0] <= a["t"] < x[1]), None)
            if not seg:
                continue
            q = lacuna(a, b, s, seg[2], seg[3])
            antes, depois = (c.split("->")[1] for c in (a["caminho"], b["caminho"]))
            q["trocou"] = "sim" if antes != depois else "nao"
            # With the list of real drops, ignore an outage that no drop caused.
            if quedas and not any(a["t"] - 2 <= t <= b["t"] for t in quedas):
                continue
            yield q


def medidas_cenario2(dados, logs, roteadores):
    """One row for each 'f' command and each sensor that used that router."""
    cortes = []
    for rot, log in roteadores.items():
        t0 = None
        for t, txt in log:
            if "Bloqueio do caminho direto" in txt:
                if ": ATIVADO" in txt:
                    t0 = t
                elif t0:
                    cortes.append((rot, t0, t))
                    t0 = None
        if t0:
            cortes.append((rot, t0, float("inf")))
    if not cortes:
        print("AVISO: nenhum 'f' nos logs dos roteadores; usando só as lacunas do CSV.")
        yield from medidas_quedas(dados, logs)
        return
    for rot, t0, t1 in sorted(cortes, key=lambda x: x[1]):
        for s, linhas in sorted(dados.items()):
            k = bisect.bisect([r["t"] for r in linhas], t0)
            if k == 0 or k >= len(linhas) or f"{rot}->C" not in linhas[k - 1]["caminho"]:
                continue
            dentro = [r for r in linhas[k:] if r["t"] <= t1] or [linhas[k]]
            pares = list(zip([linhas[k - 1]] + dentro, dentro))
            a, b = max(pares, key=lambda p: p[1]["t"] - p[0]["t"])
            seg = next((x for x in trechos_do_log(logs[s]) if x[0] <= t0 < x[1]), None) if s in logs else None
            q = lacuna(a, b, s, *(seg[2:] if seg else ("?", False)))
            q["caminho_antes"], q["caminho_depois"] = linhas[k - 1]["caminho"], dentro[-1]["caminho"]
            q["perdidas_no_corte"] = max(sum(r["perdas"] for r in dentro), 0)
            q["roteador"] = rot
            yield q


# ------------------------------ Output ------------------------------

def salvar(saida, nome, linhas, colunas=None):
    """Write a table as CSV and as a LaTeX tabular."""
    if not linhas:
        return
    colunas = colunas or [c for c in linhas[0] if c not in ("nivel", "hist")]
    with open(saida / f"{nome}.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, colunas, extrasaction="ignore")
        w.writeheader()
        w.writerows(linhas)

    def tex(x):
        return str(x).replace("->", r" $\to$ ").replace("_", r"\_").replace("%", r"\%")
    with open(saida / f"{nome}.tex", "w", encoding="utf-8") as f:
        f.write("\\begin{tabular}{%s}\n\\hline\n" % ("l" * len(colunas)))
        f.write(" & ".join(tex(c) for c in colunas) + " \\\\\n\\hline\n")
        for r in linhas:
            f.write(" & ".join(tex(r.get(c, "")) for c in colunas) + " \\\\\n")
        f.write("\\hline\n\\end{tabular}\n")
    print(f"\n== {nome} ==")
    larg = {c: max(len(c), *(len(str(r.get(c, ""))) for r in linhas)) for c in colunas}
    print("  ".join(c.ljust(larg[c]) for c in colunas))
    for r in linhas:
        print("  ".join(str(r.get(c, "")).ljust(larg[c]) for c in colunas))


def agrupar(linhas):
    """Group rows by level, in the order of the levels."""
    d = defaultdict(list)
    for r in sorted(linhas, key=lambda r: (r["hist"], ORDEM.index(r["nivel"]))):
        d[r["rotulo"]].append(r)
    return d


def resumo(linhas, medidas):
    """One row for each level: mean (smallest to largest)."""
    saida = []
    for rot, rs in agrupar(linhas).items():
        linha = {"limite": rot, "n": len(rs)}
        for m in medidas:
            v = [r[m] for r in rs if r[m] != ""]
            linha[m] = f"{st.mean(v):.1f} ({min(v):.1f} a {max(v):.1f})" if v else ""
        saida.append(linha)
    return saida


def grafico(saida, nome, linhas, medida, eixo_y, titulo):
    """One point for each repetition, and a bar for the mean of each level."""
    grupos = {k: [r for r in v if r[medida] != ""] for k, v in agrupar(linhas).items()}
    grupos = {k: v for k, v in grupos.items() if v}
    if not grupos:
        return
    try:
        import matplotlib
    except ImportError:
        print(f"AVISO: matplotlib não instalado; gráfico {nome} não gerado.")
        return
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cores = {"S1": ("#257de0", "o"), "S2": ("#f47230", "s")}
    tinta, fraca = "#191919", "#666666"
    fig, ax = plt.subplots(figsize=(5.2, 3.4))
    for x, rs in enumerate(grupos.values()):
        media = st.mean(r[medida] for r in rs)
        ax.hlines(media, x - 0.3, x + 0.3, color=tinta, linewidth=2)
        ax.annotate(f"{media:.1f}", (x + 0.3, media), xytext=(3, 0), textcoords="offset points",
                    va="center", fontsize=9, color=tinta, zorder=4)
        for dx, s in ((-0.12, "S1"), (0.12, "S2")):
            pts = [r[medida] for r in rs if r["sensor"] == s]
            for i, y in enumerate(pts):
                desvio = (i - (len(pts) - 1) / 2) * 0.07
                ax.plot(x + dx + desvio, y, cores[s][1], color=cores[s][0], markersize=7,
                        markeredgecolor="white", zorder=3)
    usados = sorted({r["sensor"] for rs in grupos.values() for r in rs} & set(cores))
    marcas = [plt.Line2D([], [], marker=cores[s][1], color=cores[s][0], linestyle="", label=s) for s in usados]
    marcas.append(plt.Line2D([], [], color=tinta, linewidth=2, label="média"))
    ax.legend(handles=marcas, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(marcas),
              frameon=False, fontsize=9)
    ax.set_xticks(range(len(grupos)), list(grupos))
    ax.set_xlim(-0.5, len(grupos) - 0.3)
    ax.margins(y=0.15)
    if medida != "entrega_pct":
        ax.set_ylim(bottom=-0.03 * (ax.get_ylim()[1] or 1))   # keep the marks at zero visible
    ax.set_xlabel("Limite para declarar o pai perdido")
    ax.set_ylabel(eixo_y)
    ax.set_title(titulo, fontsize=11, color=tinta, pad=24)
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=fraca)
    for lado in ("top", "right", "left"):
        ax.spines[lado].set_visible(False)
    fig.tight_layout()
    for ext in ("pdf", "png"):
        fig.savefig(saida / f"{nome}.{ext}", dpi=200)
    plt.close(fig)


def main():
    p = argparse.ArgumentParser(description="Tables and charts of the measurements.")
    p.add_argument("--csv", default=PASTA / "csv", help="folder of the collector CSV files")
    p.add_argument("--logs", default=PASTA / "logs", help="folder of the serial logs")
    p.add_argument("--out", default=PASTA / "resultados", help="output folder")
    args = p.parse_args()

    saida = Path(args.out)
    saida.mkdir(parents=True, exist_ok=True)
    logs, roteadores = ler_logs(args.logs)
    dados = {}
    for nome in ("instavel", "queda", "cenario2"):
        arq = Path(args.csv) / f"{nome}.csv"
        lido = ler_csv(arq) if arq.exists() else {}
        if lido:
            dados[nome] = lido
        else:
            print(f"AVISO: {arq} não existe ou está vazio.")

    salvar(saida, "geral", [x for n, d in dados.items() for x in medidas_gerais(n, d)])
    salvar(saida, "potencia", [x for n, d in dados.items() for x in medidas_rssi(n, d)])

    if "instavel" in dados:
        r = list(medidas_instavel(dados["instavel"], logs))
        salvar(saida, "instavel_repeticoes", r)
        salvar(saida, "instavel_resumo",
               resumo(r, ["trocas_por_hora", "abandonos_por_hora", "entrega_pct", "rtt_mediano_ms", "rtt_maior_ms", "rssi_pai_dbm"]))
        grafico(saida, "trocas", r, "trocas_por_hora", "Trocas de pai por hora",
                "Enlace instável: trocas sem falha real")
        grafico(saida, "abandonos", r, "abandonos_por_hora", "Abandonos do pai por hora",
                "Enlace instável: pai abandonado sem falha real")
        grafico(saida, "entrega", r, "entrega_pct", "Taxa de entrega (%)", "Enlace instável: entrega")
        grafico(saida, "rtt", r, "rtt_mediano_ms", "Atraso mediano (ms)",
                "Enlace instável: atraso de ida e volta")

    if "queda" in dados:
        q = list(medidas_quedas(dados["queda"], logs, ler_quedas(args.logs)))
        salvar(saida, "quedas", q)
        validas = [x for x in q if x["trocou"] == "sim"]
        salvar(saida, "quedas_resumo", resumo(validas, ["tempo_sem_entrega_s", "perdidas"]))
        grafico(saida, "tempo_sem_entrega", validas, "tempo_sem_entrega_s", "Tempo sem entrega (s)",
                "Queda de roteador: tempo sem entrega")

    if "cenario2" in dados:
        c = list(medidas_cenario2(dados["cenario2"], logs, roteadores))
        salvar(saida, "cenario2", c)

    print(f"\nResultados em: {saida.resolve()}")


if __name__ == "__main__":
    main()
