#!/usr/bin/env python3
"""
Run the tests with the four boards on the USB ports of this computer.

Usage:
    python investigacao/rodar_testes.py queda cenario2      # run these stages
    python investigacao/rodar_testes.py instavel            # weak link (sensors far from the routers)
    python investigacao/rodar_testes.py --separar investigacao/csv/tudo.csv

The script writes logs/<board>_<date>.log and logs/eventos_<date>.csv.
'--separar' splits the collector CSV into one file for each stage. The file tudo.csv does not change.
"""

import argparse
import csv
import re
import statistics as st
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports

LOGS = Path(__file__).resolve().parent / "logs"

PLACAS = ("R1", "R2", "S1", "S2")
ESTAVEL_S = 8          # all sensors must deliver for this time before a test
ESPERA_MAX_S = 120     # stop if the network does not recover in this time
FALHA_S = 30           # duration of each forced failure
ROTEADOR_VOLTA_S = 25  # time for a router to start again
NIVEL_INSTAVEL_S = 60  # duration of each level in the unstable link test
BOOT_S = 12


class Placa:
    """A board on a serial port. A thread reads its output and writes the log."""

    def __init__(self, porta):
        self.porta = porta
        # The ESP32-S3 uses its native USB port (no reset circuit on the board).
        self.usb_nativa = any(x.device == porta and x.vid == 0x303A for x in list_ports.comports())
        self.id = None
        self.pai = None
        self.rssi = None
        self.ultimo_ack = 0.0
        self.falhando_desde = time.time()
        self.envios = self.acks = 0
        self._log = None
        self._antes = []
        self._trava = threading.Lock()
        self.ser = serial.Serial()
        self.ser.port, self.ser.baudrate, self.ser.timeout = porta, 115200, 0.2
        self.ser.dtr = self.ser.rts = False
        self.ser.open()
        self._vivo = True
        threading.Thread(target=self._ler, daemon=True).start()

    def _ler(self):
        while self._vivo:
            try:
                bruto = self.ser.readline()
            except (serial.SerialException, TypeError, OSError) as e:
                if self._vivo:
                    print(f"ERRO: perdi a porta {self.porta} ({self.id}): {e}", flush=True)
                return
            if bruto:
                self._linha(bruto.decode("utf-8", errors="replace").rstrip("\r\n"))

    def _linha(self, txt):
        agora = time.time()
        linha = f"[{datetime.fromtimestamp(agora).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}] {txt}\n"
        with self._trava:
            if self._log:
                self._log.write(linha)
                self._log.flush()
            else:
                self._antes.append(linha)
        m = re.search(r"INICIANDO (?:SENSOR|ROTEADOR) ([SR]\d)", txt)
        if m:
            self.id, self.pai = m[1], None
        m = re.search(r"APROVADO! (\S+) fala|ROTA CONFIRMADA ate o Coletor via (\S+)!", txt)
        if m:
            self.pai = m[1] or m[2]
        if "[ENVIO]" in txt:
            self.envios += 1
            m = re.search(r";(-?\d+) ->", txt)
            self.rssi = int(m[1]) if m else self.rssi
        elif "[ACK]" in txt:
            self.acks += 1
            if agora - self.ultimo_ack > 3:
                self.falhando_desde = agora
            self.ultimo_ack = agora

    def abrir_log(self, carimbo):
        LOGS.mkdir(exist_ok=True)
        with self._trava:
            self._log = open(LOGS / f"{self.id}_{carimbo}.log", "w", encoding="utf-8")
            self._log.writelines(self._antes)

    def comando(self, c):
        self.ser.write(c.encode())
        self.ser.flush()

    def desligar(self):
        """Turn the radio off: hold the chip in reset, or in download mode on native USB."""
        if not self.usb_nativa:
            self.ser.rts = True
            return
        self._linhas(True, False)    # select the download mode
        time.sleep(0.1)
        self.ser.rts = True
        self._linhas(False, True)    # reset
        time.sleep(0.1)
        self._linhas(False, False)

    def ligar(self):
        if self.usb_nativa:
            self._linhas(False, True)
            time.sleep(0.2)
            self._linhas(False, False)
        else:
            self.ser.rts = False

    def _linhas(self, dtr, rts):
        """Set DTR and RTS. The Windows driver sends RTS only when DTR is written again."""
        self.ser.dtr = dtr
        self.ser.rts = rts
        self.ser.dtr = dtr

    def estavel(self):
        agora = time.time()
        return agora - self.ultimo_ack < 2.5 and agora - self.falhando_desde >= ESTAVEL_S

    def fechar(self):
        self._vivo = False
        try:
            self.ser.rts = False
            self.ser.close()
        except (serial.SerialException, OSError):
            pass


class Rede:
    def __init__(self, portas):
        carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.placas = {}
        self._abertas = []
        try:
            for p in portas:
                try:
                    self._abertas.append(Placa(p))
                except serial.SerialException as e:
                    print(f"AVISO: não abri {p}: {e}", flush=True)
            for p in self._abertas:
                p.desligar()
            time.sleep(0.3)
            for p in self._abertas:
                p.ligar()
            fim = time.time() + BOOT_S
            while time.time() < fim and not all(p.id for p in self._abertas):
                time.sleep(0.2)
            for p in self._abertas:
                if p.id in self.placas:
                    raise SystemExit(f"ERRO: {p.porta} e {self.placas[p.id].porta} são {p.id}.")
                if p.id:
                    p.abrir_log(carimbo)
                    self.placas[p.id] = p
                    print(f"{p.id} na porta {p.porta}", flush=True)
                else:
                    print(f"AVISO: {p.porta} não se identificou. Gravou o firmware?", flush=True)
        except BaseException:
            self.fechar()
            raise
        LOGS.mkdir(exist_ok=True)
        self._ev = open(LOGS / f"eventos_{carimbo}.csv", "w", newline="", encoding="utf-8")
        self._w = csv.writer(self._ev)
        self._w.writerow(["epoch_s", "evento", "valor"])

    def fechar(self):
        for p in self._abertas:
            p.fechar()

    @property
    def sensores(self):
        return [self.placas["S1"], self.placas["S2"]]

    def evento(self, nome, valor=""):
        self._w.writerow([f"{time.time():.3f}", nome, valor])
        self._ev.flush()
        print(f"{datetime.now():%H:%M:%S} {nome} {valor} | {self.estado()}", flush=True)

    def estado(self):
        agora = time.time()
        return " | ".join(
            f"{s.id}->{s.pai} {s.rssi} dBm, ACK {s.acks}/{s.envios}, há "
            + (f"{agora - s.ultimo_ack:.0f} s" if s.ultimo_ack else "nunca")
            for s in self.sensores)

    def esperar(self, segundos):
        fim = time.time() + segundos
        while (resta := fim - time.time()) > 0:
            time.sleep(min(10, resta))
            print(f"  {datetime.now():%H:%M:%S} {self.estado()}", flush=True)

    def esperar_estavel(self):
        fim = time.time() + ESPERA_MAX_S
        time.sleep(0.5)
        while not all(s.estavel() for s in self.sensores):
            if time.time() > fim:
                raise SystemExit(f"ERRO: a rede não ficou estável em {ESPERA_MAX_S} s. {self.estado()}")
            time.sleep(0.5)

    def nivel(self, n):
        for s in self.sensores:
            s.comando(str(n))
        self.evento("nivel", n)
        time.sleep(3)   # some deliveries before the next failure

    def roteador_em_uso(self):
        pai = Counter(s.pai for s in self.sensores).most_common(1)[0][0] or ""
        return self.placas[pai.replace("GRUPO_", "")]

    # ------------------------------ Stages ------------------------------

    def queda(self):
        for n in (1, 2, 3, 4):
            self.esperar_estavel()
            self.nivel(n)
            for _ in range(5 if n == 3 else 3):
                self.esperar_estavel()
                r = self.roteador_em_uso()
                r.desligar()
                self.evento("queda", r.id)
                try:
                    self.esperar(FALHA_S)
                finally:
                    r.ligar()
                self.evento("volta", r.id)
                self.esperar(ROTEADOR_VOLTA_S)

    def cenario2(self):
        self.esperar_estavel()
        self.nivel(4)
        for _ in range(5):
            self.esperar_estavel()
            r = self.roteador_em_uso()
            if r.pai != "GRUPO_COLETOR":
                print(f"AVISO: {r.id} não está direto no coletor (pai {r.pai}).", flush=True)
            r.comando("f")
            self.evento("corte", r.id)
            try:
                self.esperar(FALHA_S)
            finally:
                r.comando("f")
            self.evento("restaura", r.id)
            self.esperar(ROTEADOR_VOLTA_S)

    def instavel(self):
        """Only the sensors must be on this computer. The routers and the collector are far."""
        for _ in range(3):
            if "R1" in self.placas:
                self.placas["R1"].comando("s")
                self.esperar(10)
            for n in (1, 2, 3, 4):
                self.nivel(n)
                self.esperar(NIVEL_INSTAVEL_S)


def separar(arquivo):
    """Split the collector CSV by stage. Correct the clock with the ACK times of the sensor logs."""
    with open(arquivo, encoding="utf-8", newline="") as f:
        leitor = csv.DictReader(f)
        colunas, linhas = leitor.fieldnames, list(leitor)

    acks = defaultdict(list)
    for arq in LOGS.glob("S*.log"):
        for l in arq.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\[(.{23})\] .*\[ACK\].*ACK;(S\d);(\d+)", l)
            if m:
                acks[m[2], m[3]].append(datetime.strptime(m[1], "%Y-%m-%d %H:%M:%S.%f").timestamp())
    difs = [float(r["epoch_s"]) - t for r in linhas for t in acks.get((r["sensor_origem"], r["seq"]), [])]
    if not difs:
        raise SystemExit("ERRO: nenhum ACK dos logs corresponde ao CSV.")
    grupo = Counter(round(d) for d in difs).most_common(1)[0][0]
    ajuste = st.median(d for d in difs if abs(d - grupo) <= 1)
    print(f"Diferença entre os relógios: {ajuste:.3f} s")

    etapas = {}
    for arq in sorted(LOGS.glob("eventos_*.csv")):
        inicio = {}
        with open(arq, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r["evento"] == "inicio":
                    inicio[r["valor"]] = float(r["epoch_s"])
                elif r["evento"] == "fim":
                    etapas[r["valor"]] = (inicio[r["valor"]], float(r["epoch_s"]))   # the last run wins
    for etapa, (a, b) in etapas.items():
        destino = Path(arquivo).parent / f"{etapa}.csv"
        if destino.resolve() == Path(arquivo).resolve():
            raise SystemExit(f"ERRO: {destino} é o arquivo de entrada.")
        n = 0
        with open(destino, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, colunas)
            w.writeheader()
            for r in linhas:
                t = float(r["epoch_s"]) - ajuste
                if a <= t <= b:
                    w.writerow({**r, "epoch_s": f"{t:.3f}"})
                    n += 1
        print(f"{destino}: {n} mensagens")


def main():
    p = argparse.ArgumentParser(description="Run the tests with the four boards.")
    p.add_argument("etapas", nargs="*", help="queda, cenario2, instavel")
    p.add_argument("--portas", nargs="+", help="serial ports (default: all USB ports)")
    p.add_argument("--separar", metavar="CSV", help="split the collector CSV and stop")
    args = p.parse_args()

    if args.separar:
        separar(args.separar)
        return
    if not args.etapas or set(args.etapas) - {"queda", "cenario2", "instavel"}:
        p.error("informe as etapas: queda, cenario2, instavel")

    portas = args.portas or [x.device for x in list_ports.comports() if x.vid]
    rede = Rede(portas)
    try:
        precisa = ("S1", "S2") if args.etapas == ["instavel"] else PLACAS
        faltam = [x for x in precisa if x not in rede.placas]
        if faltam:
            raise SystemExit(f"ERRO: faltam as placas {', '.join(faltam)}.")
        print("Esperando a rede ficar estável...", flush=True)
        if args.etapas != ["instavel"]:
            rede.esperar_estavel()
        for etapa in args.etapas:
            rede.evento("inicio", etapa)
            getattr(rede, etapa)()
            rede.evento("fim", etapa)
        print("TESTES CONCLUÍDOS", flush=True)
    except KeyboardInterrupt:
        sys.exit("Interrompido.")
    finally:
        rede.fechar()


if __name__ == "__main__":
    main()
