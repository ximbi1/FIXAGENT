from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List


class ToolError(RuntimeError):
    """Errores lanzados por las herramientas."""


@dataclass(slots=True)
class Tool:
    name: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Dict[str, Any]], str]


class ToolRegistry:
    """Mantiene las herramientas disponibles para el modelo."""

    def __init__(self, base_path: Path, timeout: int, truncate: int = 6000) -> None:
        self.base_path = base_path.resolve()
        self._base_path_str = str(self.base_path)
        self.timeout = timeout
        self.truncate = truncate
        self._blocked_patterns = [
            re.compile(r"\brm\s+(-rf|-fr|--no-preserve-root)"),
            re.compile(r"\b(shutdown|reboot|halt)\b"),
            re.compile(r"\bmkfs\b"),
            re.compile(r":\(\)\s*{"),
            re.compile(r"\bdd\s+if=.*of=/dev/(sd|nvme|mmcblk)"),
        ]
        self._tools = {
            "list_directory": Tool(
                name="list_directory",
                description="Lista el contenido de un directorio relativo al directorio de trabajo del agente.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Ruta a listar. Por defecto '.'",
                        }
                    },
                },
                handler=self._list_directory,
            ),
            "read_file": Tool(
                name="read_file",
                description="Lee un fragmento de un archivo y devuelve el contenido acotado.",
                parameters={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Archivo a leer"},
                        "offset": {"type": "integer", "description": "Desplazamiento inicial en bytes"},
                        "length": {"type": "integer", "description": "Número máximo de bytes"},
                    },
                    "required": ["path"],
                },
                handler=self._read_file,
            ),
            "run_shell": Tool(
                name="run_shell",
                description="Ejecuta un comando dentro del directorio permitido y devuelve stdout/stderr truncado.",
                parameters={
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "Comando a ejecutar"},
                        "cwd": {"type": "string", "description": "Ruta relativa donde ejecutar"},
                        "timeout": {"type": "integer", "description": "Timeout opcional en segundos"},
                    },
                    "required": ["command"],
                },
                handler=self._run_shell,
            ),
            "search_text": Tool(
                name="search_text",
                description="Busca un patrón regex en archivos dentro del directorio base.",
                parameters={
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string", "description": "Expresión regular"},
                        "path": {"type": "string", "description": "Directorio relativo"},
                        "max_matches": {"type": "integer", "description": "Número máximo de coincidencias"},
                    },
                    "required": ["pattern"],
                },
                handler=self._search_text,
            ),
        }

    def _payloads(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            }
            for tool in self._tools.values()
        ]

    def as_openai_tools(self) -> List[Dict[str, Any]]:
        return [{"type": "function", "function": payload} for payload in self._payloads()]

    def as_legacy_functions(self) -> List[Dict[str, Any]]:
        return self._payloads()

    def call(self, name: str, arguments: Dict[str, Any] | None = None) -> str:
        if name not in self._tools:
            raise ToolError(f"Herramienta desconocida: {name}")
        arguments = arguments or {}
        return self._tools[name].handler(arguments)

    # Herramientas -----------------------------------------------------
    def _resolve(self, path: str | None) -> Path:
        path = path or "."
        raw = Path(path)
        if raw.is_absolute():
            candidate = raw.resolve()
            if str(candidate).startswith(str(self.base_path)):
                return candidate
            alt = self.base_path / raw.name
            if alt.exists():
                return alt.resolve()
            raise ToolError("Ruta fuera del directorio permitido")
        candidate = (self.base_path / raw).resolve()
        if not str(candidate).startswith(self._base_path_str):
            raise ToolError("Ruta fuera del directorio permitido")
        return candidate

    def _list_directory(self, arguments: Dict[str, Any]) -> str:
        target = self._resolve(arguments.get("path"))
        if not target.exists():
            raise ToolError(f"Ruta inexistente: {target}")
        if not target.is_dir():
            raise ToolError(f"{target} no es un directorio")
        entries = []
        for item in sorted(target.iterdir()):
            entries.append(
                {
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size,
                }
            )
        return json.dumps(entries, ensure_ascii=False)

    def _read_file(self, arguments: Dict[str, Any]) -> str:
        target = self._resolve(arguments.get("path"))
        if not target.exists() or not target.is_file():
            raise ToolError(f"Archivo no válido: {target}")
        offset = max(0, int(arguments.get("offset", 0)))
        length = max(1, int(arguments.get("length", self.truncate)))
        with target.open("r", encoding="utf-8", errors="ignore") as handle:
            handle.seek(offset)
            data = handle.read(length)
        return data

    def _run_shell(self, arguments: Dict[str, Any]) -> str:
        command = arguments.get("command")
        if not command:
            raise ToolError("Debes proporcionar un comando")
        if self._is_blocked(command):
            raise ToolError("Comando bloqueado por razones de seguridad")
        cwd = self._resolve(arguments.get("cwd"))
        timeout = int(arguments.get("timeout", self.timeout))
        completed = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        stdout = completed.stdout[-self.truncate :]
        stderr = completed.stderr[-self.truncate :]
        payload = {
            "returncode": completed.returncode,
            "stdout": stdout,
            "stderr": stderr,
        }
        return json.dumps(payload, ensure_ascii=False)

    def _search_text(self, arguments: Dict[str, Any]) -> str:
        pattern = arguments.get("pattern")
        if not pattern:
            raise ToolError("Debes proporcionar un patrón")
        directory = self._resolve(arguments.get("path"))
        max_matches = max(1, int(arguments.get("max_matches", 50)))
        regex = re.compile(pattern)
        matches: List[str] = []
        for file in directory.rglob("*"):
            if file.is_dir() or file.is_symlink():
                continue
            try:
                with file.open("r", encoding="utf-8", errors="ignore") as handle:
                    for idx, line in enumerate(handle, start=1):
                        if regex.search(line):
                            rel = file.relative_to(self.base_path)
                            matches.append(f"{rel}:{idx}:{line.strip()}\n")
                            if len(matches) >= max_matches:
                                break
            except OSError as exc:  # pragma: no cover - errores de permisos
                matches.append(f"Error leyendo {file}: {exc}")
            if len(matches) >= max_matches:
                break
        if not matches:
            return "Sin coincidencias"
        return "".join(matches)[: self.truncate]

    def _is_blocked(self, command: str) -> bool:
        text = command.strip().lower()
        for pattern in self._blocked_patterns:
            if pattern.search(text):
                return True
        return False
