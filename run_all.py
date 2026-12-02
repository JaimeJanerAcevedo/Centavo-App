"""Centavo — Lanzador local del monorepo.

Inicia en paralelo los 5 microservicios independientes y el frontend dashboard,
verifica que todos respondan en /health y detiene todos limpiamente con Ctrl+C.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).parent.resolve()

SERVICES = [
    ("auth-service", ROOT / "auth-service" / "app.py", 8001),
    ("transactions-service", ROOT / "transactions-service" / "app.py", 8002),
    ("budgets-service", ROOT / "budgets-service" / "app.py", 8003),
    ("notifications-service", ROOT / "notifications-service" / "app.py", 8004),
    ("reports-service", ROOT / "reports-service" / "app.py", 8005),
    ("frontend", ROOT / "frontend" / "server.py", 8000),
]


def wait_for_health(port: int, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as resp:
                if resp.status == 200:
                    return True
        except OSError:
            time.sleep(0.2)
    return False


def main() -> None:
    procs: list[tuple[str, subprocess.Popen[bytes]]] = []
    env = os.environ.copy()

    print("Iniciando Centavo (5 microservicios + frontend)...\n")
    try:
        for name, script, port in SERVICES:
            proc = subprocess.Popen(
                [sys.executable, str(script)],
                cwd=str(script.parent),
                env=env,
            )
            procs.append((name, proc))

        all_ok = True
        for name, _, port in SERVICES:
            ok = wait_for_health(port)
            status = "LISTO" if ok else "ERROR"
            print(f"  [{status}] {name:<22} -> http://127.0.0.1:{port}")
            if not ok:
                all_ok = False

        if not all_ok:
            print("\nAlgunos servicios no iniciaron correctamente.")
            return

        print("\nCentavo está corriendo! Abre el dashboard en: http://127.0.0.1:8000")
        print("Cuenta demo preconfigurada: demo@centavo.app / demo1234")
        print("Presiona Ctrl+C para detener todos los servicios.\n")

        while True:
            time.sleep(1)
            for name, proc in procs:
                if proc.poll() is not None:
                    print(f"[AVISO] {name} terminó inesperadamente con código {proc.returncode}")
                    return

    except KeyboardInterrupt:
        print("\nDeteniendo todos los servicios de Centavo...")
    finally:
        for name, proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for name, proc in procs:
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
        print("Todos los servicios detenidos.")


if __name__ == "__main__":
    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, signal.default_int_handler)
    main()
