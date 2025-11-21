from __future__ import annotations

from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console

from . import __version__
from .agent import Agent
from .config import load_settings


def _build_settings(
    *,
    model: Optional[str],
    max_steps: Optional[int],
    timeout: Optional[int],
    truncate: Optional[int],
    workdir: Optional[Path],
    config: Optional[Path],
    base_url: Optional[str],
    api_timeout: Optional[int],
    auto_start: Optional[bool],
    server_start_timeout: Optional[int],
    post_start_delay: Optional[int],
    llama_binary: Optional[Path],
    llama_args: Optional[List[str]],
):
    overrides = {
        "model": model,
        "max_steps": max_steps,
        "timeout": timeout,
        "truncate": truncate,
        "workdir": str(workdir) if workdir else None,
        "base_url": base_url,
        "api_timeout": api_timeout,
        "auto_start": auto_start,
        "server_start_timeout": server_start_timeout,
        "post_start_delay": post_start_delay,
        "llama_binary": str(llama_binary) if llama_binary else None,
    }
    if llama_args:
        overrides["llama_args"] = list(llama_args)
    return load_settings(config_path=config, overrides=overrides)


def _execute(
    task: str,
    *,
    model: Optional[str],
    max_steps: Optional[int],
    timeout: Optional[int],
    truncate: Optional[int],
    workdir: Optional[Path],
    config: Optional[Path],
    base_url: Optional[str],
    api_timeout: Optional[int],
    auto_start: Optional[bool],
    server_start_timeout: Optional[int],
    post_start_delay: Optional[int],
    llama_binary: Optional[Path],
    llama_args: Optional[List[str]],
) -> None:
    settings = _build_settings(
        model=model,
        max_steps=max_steps,
        timeout=timeout,
        truncate=truncate,
        workdir=workdir,
        config=config,
        base_url=base_url,
        api_timeout=api_timeout,
        auto_start=auto_start,
        server_start_timeout=server_start_timeout,
        post_start_delay=post_start_delay,
        llama_binary=llama_binary,
        llama_args=llama_args,
    )
    console = Console()
    agent = Agent(settings=settings, console=console)
    agent.run(task)


def _version_callback(value: bool) -> bool:
    if value:
        typer.echo(__version__)
        raise typer.Exit()
    return value


def cli(
    task: Optional[str] = typer.Argument(None, help="Instrucción para el agente"),
    model: Optional[str] = typer.Option(None, "--model", help="Nombre del modelo expuesto por llama-server"),
    max_steps: Optional[int] = typer.Option(None, "--max-steps", help="Número máximo de pasos"),
    timeout: Optional[int] = typer.Option(None, "--timeout", help="Timeout para comandos"),
    truncate: Optional[int] = typer.Option(None, "--truncate", help="Límite de caracteres de salida"),
    workdir: Optional[Path] = typer.Option(None, "--workdir", help="Directorio raíz"),
    config: Optional[Path] = typer.Option(None, "--config", help="Archivo de configuración YAML"),
    base_url: Optional[str] = typer.Option(None, "--base-url", help="URL raíz del llama-server"),
    api_timeout: Optional[int] = typer.Option(None, "--api-timeout", help="Timeout del API en segundos"),
    auto_start: Optional[bool] = typer.Option(
        None,
        "--auto-start/--no-auto-start",
        help="Arranca llama-server automáticamente antes de usar el agente.",
    ),
    server_start_timeout: Optional[int] = typer.Option(
        None,
        "--server-start-timeout",
        help="Segundos para esperar a que llama-server responda",
    ),
    post_start_delay: Optional[int] = typer.Option(
        None,
        "--post-start-delay",
        help="Segundos extra para esperar tras detectar que llama-server responde",
    ),
    llama_binary: Optional[Path] = typer.Option(
        None,
        "--llama-binary",
        help="Ruta al ejecutable llama-server",
    ),
    llama_args: Optional[List[str]] = typer.Option(
        None,
        "--llama-arg",
        help="Argumentos adicionales para llama-server (repetir la bandera)",
    ),
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_flag=True,
        is_eager=True,
        help="Muestra la versión y termina",
    ),
) -> None:
    """Agente CLI para diagnosticar proyectos usando un servidor llama.cpp."""

    if not task:
        typer.echo(typer.style("Debes proporcionar una tarea.", fg=typer.colors.RED))
        raise typer.Exit(code=1)
    _execute(
        task,
        model=model,
        max_steps=max_steps,
        timeout=timeout,
        truncate=truncate,
        workdir=workdir,
        config=config,
        base_url=base_url,
        api_timeout=api_timeout,
        auto_start=auto_start,
        server_start_timeout=server_start_timeout,
        post_start_delay=post_start_delay,
        llama_binary=llama_binary,
        llama_args=llama_args,
    )


def main() -> None:  # pragma: no cover
    typer.run(cli)


if __name__ == "__main__":  # pragma: no cover
    main()
