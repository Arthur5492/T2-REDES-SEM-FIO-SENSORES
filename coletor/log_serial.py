#!/usr/bin/env python3
"""
Serial logger with millisecond timestamps for sensors and routers.

Usage:
    python coletor/log_serial.py <PORT> [LOG_FILE] [--baud 115200]
    python coletor/log_serial.py --list
"""

import argparse
from datetime import datetime
import os
import sys
import threading

import serial
from serial.tools import list_ports


def list_serial_ports() -> None:
    """Print available serial ports."""
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
        return
    for p in ports:
        print(f"{p.device} - {p.description}")


def default_log_path(port: str) -> str:
    """Build a default log file path from the port name and current time."""
    port_name = os.path.basename(port).replace(":", "")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join("logs", f"{port_name}_{stamp}.log")


def stdin_writer(ser: serial.Serial, stop_event: threading.Event) -> None:
    """Read lines from standard input and send them to the serial port."""
    while not stop_event.is_set():
        line = sys.stdin.readline()
        if not line:
            break
        text = line.strip()
        if text:
            ser.write(text.encode("utf-8"))
            ser.flush()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Log serial output with timestamps and send serial commands."
    )
    parser.add_argument("port", nargs="?", help="Serial port (e.g. COM3 or /dev/ttyUSB0)")
    parser.add_argument("logfile", nargs="?", help="Output log file path")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default: 115200)")
    parser.add_argument("--list", action="store_true", help="List available serial ports")
    args = parser.parse_args()

    if args.list or not args.port:
        list_serial_ports()
        if not args.port and not args.list:
            print("\nUsage: python coletor/log_serial.py <PORT> [LOG_FILE]")
        return

    logfile = args.logfile or default_log_path(args.port)
    log_dir = os.path.dirname(logfile)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)

    ser = serial.Serial(args.port, args.baud, timeout=0.2)
    stop_event = threading.Event()
    writer_thread = threading.Thread(
        target=stdin_writer, args=(ser, stop_event), daemon=True
    )
    writer_thread.start()

    print(f"=== LOG SERIAL: {args.port} @ {args.baud} baud ===")
    print(f"Gravando em: {logfile}")
    print("Digite comandos (ex.: 1..4, h, f, i, s) + Enter. Ctrl+C para sair.\n")

    with open(logfile, mode="a", encoding="utf-8") as f_log:
        try:
            while True:
                raw = ser.readline()
                if not raw:
                    continue
                msg = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                line = f"[{ts}] {msg}"
                print(line, flush=True)
                f_log.write(line + "\n")
                f_log.flush()
        except KeyboardInterrupt:
            print("\nEncerrando log serial...")
        finally:
            stop_event.set()
            ser.close()


if __name__ == "__main__":
    main()
