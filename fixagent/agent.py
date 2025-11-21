from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional

import httpx

from rich.console import Console
from rich.panel import Panel

from .config import AgentSettings
from .server import LlamaServerManager
from .tools import ToolError, ToolRegistry


class Agent:
    """Orquesta la conversación entre el usuario, el modelo y las herramientas locales."""

    def __init__(self, *, settings: AgentSettings, console: Optional[Console] = None) -> None:
        self.console = console or Console()
        self.settings = settings
        self.tools = ToolRegistry(settings.workdir, settings.timeout, settings.truncate)
        self.server_manager = LlamaServerManager(settings, self.console)
        self.messages: List[Dict[str, Any]] = [
            {
                "role": "system",
                "content": self._build_system_prompt(settings.workdir),
            }
        ]
        self._http_client: Optional[httpx.Client] = None

    def _build_system_prompt(self, workdir) -> str:
        return (
            "Eres FIXAGENT, un asistente CLI. Trabajas en un bucle de reflexión: analiza la tarea, "
            "describe brevemente tu plan, utiliza herramientas cuando sea necesario y solo entonces ofrece "
            "una respuesta final. Solo puedes operar dentro de la ruta"
            f" {workdir}. Antes de responder, indica qué comandos vas a ejecutar y por qué, respeta "
            "los resultados reales (no inventes) y si no puedes cumplir algo explícalo."
        )

    def run(self, task: str) -> str:
        self.console.rule("FIXAGENT")
        self.console.print(Panel(f"Tarea: [bold]{task}[/bold]", title="Entrada"))
        self.messages.append({"role": "user", "content": task})
        final_answer = ""
        base_url = self.settings.base_url.rstrip("/")
        with self.server_manager:
            with httpx.Client(base_url=base_url, timeout=self.settings.api_timeout) as client:
                self._http_client = client
                for step in range(1, self.settings.max_steps + 1):
                    self.console.print(f"[cyan]Paso {step}/{self.settings.max_steps}[/cyan]")
                    response = self._call_model(step)
                    choices = response.get("choices") or []
                    if not choices:
                        self.console.print("[red]El servidor no devolvió elecciones.[/red]")
                        break
                    choice = choices[0].get("message", {})
                    tool_calls = choice.get("tool_calls")
                    if not tool_calls and (legacy := self._maybe_parse_legacy_tool_call(choice.get("content"))):
                        tool_calls = [legacy]
                        choice["content"] = ""
                    if tool_calls:
                        if choice.get("content") is None:
                            choice["content"] = ""
                        self._handle_tool_calls(choice, tool_calls)
                        continue

                    if content := choice.get("content"):
                        final_answer = content
                        self.console.print(
                            Panel(content.strip(), title="Respuesta del agente", expand=False)
                        )
                        break

                    self.console.print("[yellow]El modelo no devolvió contenido. Abortando.[/yellow]")
                    break
        self._http_client = None

        if not final_answer:
            final_answer = "No se alcanzó una respuesta final dentro del número de pasos permitido."
            self.console.print(f"[red]{final_answer}[/red]")

        return final_answer

    # ------------------------------------------------------------------
    def _handle_tool_calls(self, message: Dict[str, Any], tool_calls: List[Dict[str, Any]]) -> None:
        self.messages.append(message)
        for call in tool_calls:
            name = call["function"]["name"]
            raw_args = call["function"].get("arguments") or "{}"
            try:
                arguments = json.loads(raw_args)
            except json.JSONDecodeError:
                arguments = {}
            try:
                result = self.tools.call(name, arguments)
            except ToolError as exc:
                result = f"Error: {exc}"
            self.console.print(Panel(result[: self.settings.truncate], title=f"Tool: {name}"))
            self.messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id"),
                    "name": name,
                    "content": result,
                }
            )

    def _maybe_parse_legacy_tool_call(self, content: Optional[str]) -> Optional[Dict[str, Any]]:
        if not content:
            return None
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "function":
                    return self._format_legacy_call(part)
            text = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    text.append(str(part.get("text", "")))
            content = "".join(text)
        if isinstance(content, str):
            content = content.strip()
        if isinstance(content, dict):
            return self._format_legacy_call(content)
        else:
            candidate = self._extract_json_candidate(content)
            if candidate is None:
                return None
            try:
                data = json.loads(candidate)
            except (json.JSONDecodeError, TypeError):
                try:
                    import ast

                    data = ast.literal_eval(candidate)
                except Exception:
                    return None
        if isinstance(data, dict):
            return self._format_legacy_call(data)
        return None

    def _format_legacy_call(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if data.get("type") != "function":
            return None
        function = data.get("function") or data
        name = function.get("name") or data.get("name")
        if not name:
            return None
        arguments = function.get("arguments") or data.get("parameters") or {}
        if not isinstance(arguments, str):
            arguments = json.dumps(arguments)
        return {
            "type": "function",
            "function": {
                "name": name,
                "arguments": arguments,
            },
            "id": data.get("id"),
        }

    def _extract_json_candidate(self, text: str) -> Optional[str]:
        if not text:
            return None
        start = text.find("{")
        while start != -1:
            depth = 0
            in_string = False
            escape = False
            for idx in range(start, len(text)):
                ch = text[idx]
                if in_string:
                    if escape:
                        escape = False
                    elif ch == "\\":
                        escape = True
                    elif ch == '"':
                        in_string = False
                    continue
                if ch == '"':
                    in_string = True
                    continue
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        return text[start : idx + 1]
            start = text.find("{", start + 1)
        return None


    def _call_model(self, step: int) -> Dict[str, Any]:
        if not self._http_client:
            raise RuntimeError("El cliente HTTP no está inicializado")
        payload = {
            "model": self.settings.model,
            "temperature": 0.2,
            "messages": self.messages,
            "tool_choice": "auto",
            "tools": self.tools.as_openai_tools(),
        }
        retries = 3
        delay = 2
        for attempt in range(1, retries + 1):
            try:
                response = self._http_client.post("/v1/chat/completions", json=payload)
                if response.status_code in (500, 503):
                    if attempt == retries:
                        response.raise_for_status()
                    self.console.print(
                        f"[yellow]llama-server aún responde {response.status_code}. Esperando...[/yellow]"
                    )
                    time.sleep(delay)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError as exc:  # pragma: no cover - depende del servidor local
                if attempt == retries:
                    raise RuntimeError(f"Error llamando al modelo local: {exc}") from exc
                time.sleep(delay)
        raise RuntimeError("No se pudo obtener respuesta del modelo local tras varios intentos")

        if step == 1:
            payload.setdefault("messages", self.messages)
