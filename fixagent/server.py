from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Optional, Tuple

import httpx
from rich.console import Console

from .config import AgentSettings


class LlamaServerManager:
    """Gestiona el ciclo de vida del proceso llama-server."""

    def __init__(self, settings: AgentSettings, console: Optional[Console] = None) -> None:
        self.settings = settings
        self.console = console or Console()
        self.process: Optional[subprocess.Popen[str]] = None
        self.base_url = settings.base_url.rstrip("/")

    def __enter__(self) -> "LlamaServerManager":
        if self.settings.auto_start:
            self._start_process()
        self._wait_until_ready()
        if self.settings.post_start_delay > 0:
            time.sleep(self.settings.post_start_delay)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:  # pragma: no cover - solo en runtime
        if self.process and self.process.poll() is None:
            self.console.print("[dim]Deteniendo llama-server...[/dim]")
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()

    # ------------------------------------------------------------------
    def _start_process(self) -> None:
        binary = self.settings.llama_binary
        if not binary:
            raise RuntimeError(
                "auto_start está habilitado pero no se configuró la ruta a llama-server"
            )
        binary_path = Path(binary)
        if not binary_path.exists():
            raise RuntimeError(f"No se encontró llama-server en {binary_path}")
        command = [str(binary_path), *self.settings.llama_args]
        workdir = binary_path.parent
        if workdir.name == "bin" and workdir.parent.exists():
            workdir = workdir.parent
        self.console.print(
            f"[dim]Iniciando llama-server: {' '.join(command)}[/dim]",
            highlight=False,
        )
        env = os.environ.copy()
        mkl_path = "/opt/intel/oneapi/mkl/2025.3/lib/intel64"
        current_ld = env.get("LD_LIBRARY_PATH")
        env["LD_LIBRARY_PATH"] = f"{mkl_path}:{current_ld}" if current_ld else mkl_path
        import tempfile

        log_dir = Path(tempfile.gettempdir()) / "fixagent"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "llama_server.log"
        self.process = subprocess.Popen(
            command,
            cwd=str(workdir),
            stdout=log_path.open("w", encoding="utf-8", buffering=1),
            stderr=subprocess.STDOUT,
            env=env,
        )

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + self.settings.server_start_timeout
        last_error: Optional[str] = None
        while time.monotonic() < deadline:
            if self.process and self.process.poll() is not None:
                raise RuntimeError(
                    "llama-server terminó inesperadamente durante el arranque. Revisa fixagent_llama.log"
                )
            ready, last_error = self._probe()
            if ready:
                return
            time.sleep(0.5)
        raise RuntimeError(
            "No fue posible contactar llama-server en "
            f"{self.base_url} tras {self.settings.server_start_timeout}s ({last_error})."
        )

    def _probe(self) -> Tuple[bool, Optional[str]]:
        last_error: Optional[str] = None
        for suffix in ("/health", "/v1/models", "/"):
            url = f"{self.base_url}{suffix}"
            try:
                response = httpx.get(url, timeout=2.0)
                if response.status_code < 500:
                    return True, None
                last_error = f"HTTP {response.status_code}"
            except httpx.HTTPError as exc:
                last_error = str(exc)
        return False, last_error
