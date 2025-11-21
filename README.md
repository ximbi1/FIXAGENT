# FIXAGENT

FIXAGENT es un agente de línea de comandos que puedes invocar como cualquier otro binario para pedirle ayuda con tareas en tu entorno local. Está inspirado en el flujo de trabajo de Codex CLI: describe la tarea, el agente razona, navega por el sistema de archivos, inspecciona documentos y ejecuta comandos hasta entregarte una respuesta usando un modelo hospedado en tu propia instancia de `llama-server` (llama.cpp).

## Requisitos
1. Compila `llama.cpp` y asegúrate de tener disponible el binario `llama-server`.
2. Descarga un modelo compatible en formato GGUF (por ejemplo `Llama-3.2-1B-Instruct-Q4_K_L.gguf`).
3. Comprueba manualmente que el servidor levanta correctamente:
   ```bash
   /home/ximbi/MODELOSIA/llama.cpp/build/bin/llama-server \
       -m /home/ximbi/MODELOSIA/models/LlamaModel/Llama-3.2-1B-Instruct-Q4_K_L.gguf \
       -t 10 -c 4096 -b 512 -ngl 0 --temp 0.2 --top_k 80 --top_p 0.9 \
       --repeat_penalty 1.05 --mirostat 0 --port 8080 --host 0.0.0.0
   ```

## Instalación
```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Uso básico
Puedes dejar que FIXAGENT arranque `llama-server` en segundo plano pasando la ruta al binario y los argumentos necesarios:
```bash
fixagent \
  --auto-start \
  --llama-binary /home/ximbi/MODELOSIA/llama.cpp/build/bin/llama-server \
  --llama-arg -m \
  --llama-arg /home/ximbi/MODELOSIA/models/LlamaModel/Llama-3.2-1B-Instruct-Q4_K_L.gguf \
  --llama-arg -t --llama-arg 10 \
  --llama-arg -c --llama-arg 4096 \
  --llama-arg -b --llama-arg 512 \
  --llama-arg -ngl --llama-arg 0 \
  --llama-arg --temp --llama-arg 0.2 \
  --llama-arg --top_k --llama-arg 80 \
  --llama-arg --top_p --llama-arg 0.9 \
  --llama-arg --repeat_penalty --llama-arg 1.05 \
  --llama-arg --mirostat --llama-arg 0 \
  --llama-arg --port --llama-arg 8080 \
  --llama-arg --host --llama-arg 0.0.0.0 \
  --model Llama-3.2-1B-Instruct-Q4_K_L \
  "Analiza los logs de ./tmp"
```
Si prefieres mantener el servidor corriendo manualmente, omite `--auto-start` y ajusta `--base-url` si usas otro puerto u host.

### Opciones principales
- `--model`: nombre del modelo que expone `llama-server`.
- `--max-steps`: número máximo de ciclos de reflexión/herramientas.
- `--workdir`: raíz desde la que el agente puede leer/ejecutar comandos.
- `--config`: ruta alternativa al archivo `fixagent.yml`.
- `--auto-start/--no-auto-start`: permite que el agente levante y detenga `llama-server` automáticamente.
- `--llama-binary` y `--llama-arg`: describen cómo lanzar tu servidor local.
- `--base-url`: URL raíz donde escucha `llama-server` (`http://127.0.0.1:8080` por defecto).

## Configuración
Puedes crear un `fixagent.yml` en el directorio actual o en `$XDG_CONFIG_HOME/fixagent/config.yml` para no repetir banderas:
```yaml
model: Llama-3.2-1B-Instruct-Q4_K_L
max_steps: 12
workdir: .
timeout: 90
base_url: http://127.0.0.1:8080
api_timeout: 600
auto_start: true
server_start_timeout: 45
post_start_delay: 10
llama_binary: /home/ximbi/MODELOSIA/llama.cpp/build/bin/llama-server
llama_args:
  - -m
  - /home/ximbi/MODELOSIA/models/LlamaModel/Llama-3.2-1B-Instruct-Q4_K_L.gguf
  - -t
  - "10"
  - -c
  - "4096"
  - -b
  - "512"
  - -ngl
  - "0"
  - --temp
  - "0.2"
  - --top_k
  - "80"
  - --top_p
  - "0.9"
  - --repeat_penalty
  - "1.05"
  - --mirostat
  - "0"
  - --port
  - "8080"
  - --host
  - "0.0.0.0"
  - --jinja
```
Variables de entorno compatibles: `FIXAGENT_MODEL`, `FIXAGENT_MAX_STEPS`, `FIXAGENT_TIMEOUT`, `FIXAGENT_TRUNCATE`, `FIXAGENT_WORKDIR`, `FIXAGENT_BASE_URL`, `FIXAGENT_API_TIMEOUT`, `FIXAGENT_AUTO_START`, `FIXAGENT_SERVER_START_TIMEOUT`, `FIXAGENT_POST_START_DELAY`, `FIXAGENT_LLAMA_BINARY`, `FIXAGENT_LLAMA_ARGS`. Si tu modelo requiere plantillas Jinja (necesario para `tools` en llama-server), recuerda añadir `--jinja` en `llama_args`.

## Herramientas y seguridad
El agente sólo puede operar dentro del directorio indicado en `--workdir` (por defecto, el actual). Dispone de herramientas para listar directorios, leer archivos, ejecutar comandos y buscar texto. Cada comando se ejecuta con un límite de tiempo configurable y la salida se trunca para evitar inundar al modelo.
`run_shell` incorpora una lista negra para prevenir acciones destructivas (`rm -rf`, `mkfs`, `shutdown`, escrituras directas sobre discos, etc.); los comandos bloqueados devuelven un error inmediato.

## Estado
Versión inicial enfocada en inspección y diagnóstico. Puedes extender `fixagent/tools.py` para añadir nuevas acciones o adaptar los argumentos por defecto del servidor local según tus necesidades.
