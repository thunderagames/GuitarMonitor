# GuitarScope

Visor de guitarra en tiempo real y API local para saber **qué nota se está tocando** y exponer eventos `note_on` / `note_off` a un juego o a cualquier otro cliente.

- Detección **monofónica** (melodía / una nota a la vez), no acordes.
- Entrada por **line-in** o **interfaz USB / entrada instrumento** con perfiles parametrizables.
- Núcleo Python desacoplado de la interfaz: se puede usar como librería, por CLI, por SSE (navegador) o por TCP JSON Lines (Unity, Unreal, Godot, Python, etc.).
- Visor web de referencia en español: nota, céntimos, frecuencia, confianza, nivel, osciloscopio, espectro e historial.
- Simulador de guitarra y piano para probar sin hardware.
- Modo demo automático: `http://127.0.0.1:8765/?demo=1`.

![GuitarScope](docs/ui-demo.png)

## Inicio rápido

Requiere Python 3.10+ y, para la entrada real, `sounddevice`/PortAudio. En este entorno ya existe un entorno virtual:

```bash
cd GuitarMonitor

# Simulación, sin guitarra (útil para probar la UI y la API)
./run.sh --simulate

# O con la entrada real. Primero lista los dispositivos:
./run.sh --list-devices
./run.sh --device 1 --preset line_in
```

Abre <http://127.0.0.1:8765/>. El programa intenta abrir el navegador automáticamente; si no, abre la URL impresa en la consola.

El `run.sh` crea `.venv` e instala `requirements.txt` la primera vez. Alternativa manual:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m guitar_server.cli --simulate
```

Flags útiles:

```text
--device N            índice de entrada (ver --list-devices); omite = predeterminado
--preset line_in|instrument_usb|manual
--samplerate 48000     opcional; por defecto usa la frecuencia del dispositivo
--source audio|simulate
--no-start            arranca el servidor parado
--no-browser
--no-tcp              desactiva la API TCP
--port 8765           HTTP/SSE
--tcp-port 8766       TCP JSON Lines (0 = desactivado)
--host 0.0.0.0        expone en la red local (sin autenticación; úsalo con cautela)
```

`--simulate` inicia el simulador ya en marcha. Con `--no-start` el servidor queda parado y puedes usar el botón **Iniciar** del visor.

## Qué hace el núcleo

```text
entrada (line-in / USB / WAV / simulador)
    → ganancia, high-pass, notch opcional
    → detector de pitch tipo YIN (autocorrelación + CMND, interpolación, corrección de octava)
    → tracker monofónico (confirmación, hold/umbre, retriggers, cambios de nota)
    → bus de eventos
        → CLI JSONL
        → SSE para el navegador
        → TCP JSON Lines para motores
        → librería Python (feed de bloques)
```

El detector es el mismo para line-in y USB. Los perfiles solo cambian **valores iniciales** (ganancia, filtros, gate, frame/hop) para compensar las diferencias de la señal; la lógica no está duplicada. Todo es editable.

La detección es **monofónica**: sigue la componente dominante. Si tocas acordes, el resultado puede saltar o seguir una sola cuerda/nota. Para v1, prueba melodías o notas individuales. El rango práctico es MIDI 40–84 (Mi2 a Mi6, con El2 ≈ 82,4 Hz y El6 ≈ 1319 Hz), configurable con `fmin`/`fmax`.

La afinación La=440 es configurable (`--a4`/UI); el detector y los céntimos usan esa referencia. Los nombres son en español (`La2`, `Do#4`, etc.) y también hay MIDI/frecuencia.

## Visor web

- **Nota grande**: nombre, MIDI, frecuencia, céntimos y confianza. El medidor de céntimos marca la desviación respecto a la nota más cercana.
- **Nivel RMS** con la línea de gate, ruido de fondo y una señal de diagnóstico (SNR pico/ruido) que sugiere subir/bajar ganancia o gate.
- **Osciloscopio** y **espectro** 0–2 kHz con líneas de notas y la frecuencia detectada.
- **Historial** de las últimas notas y **log de eventos** (`note_on`/`note_off`, duración, motivo, confianza).
- **Entrada**: fuente, perfil, dispositivo, sample rate, canal/mezcla, ganancia, high-pass, notch, gate, frame, A4, confianza mínima, hold y confirmación.
- **Calibrar silencio**: recalcula el ruido de fondo; útil después de cambiar de ubicación/dispositivo.
- **Simulador**: piano o teclado (A W S E D F T G Y H U J K para Do4..C5). Si estás en modo audio, el piano cambia a Simulación para funcionar.
- **Demo**: `?demo=1` cambia a simulación, arranca y toca una escala automáticamente.
- El botón **Pausar/Iniciar** controla el motor. El indicador muestra **En vivo**, **Simulación**, **Parado** o **Error**.

La UI es un cliente más del núcleo; no contiene la lógica musical. Puedes reemplazarla por cualquier otra interfaz que consuma la API o importe `guitar_core`.

## Escenario Phaser (PoC)

Una arena de plataformas donde cada nota de la escala ejecuta una acción. Sirve para probar el bucle **detector → intervalo → acción** sin montar un juego todavía.

```bash
cd /home/user/GuitarMonitor
./run.sh --simulate
# abre http://127.0.0.1:8765/game
# (o pulsa "Arena Phaser" en el visor)
```

- Elige **escala** (cromática por defecto) y **raíz** (Do4 por defecto).
- El teclado cromático reproduce notas con el sintetizador del mismo servidor; el detector recibe la nota y `/api/game/interval` devuelve el grado/intervalo.
- Grados 0/5/10…: **Saltar**; 1/6/11…: **Dash**; 2/7/12…: **Doble salto** (solo en el aire); 3/8/13…: **Mover izquierda** (~29 px); 4/9/14…: **Mover derecha** (~29 px).
- Las notas de movimiento desplazan ~29 px por nota y luego se detienen. Sin un comando de movimiento o dash, el personaje queda quieto en X; las teclas A/D ya no lo desplazan continuamente.
- Dash es un impulso breve y después se detiene, sin arrastrar la velocidad.
- Puedes asignar una acción a una nota concreta: pulsa la acción en el panel **Comandos** y luego toca una nota de la escala. La nota debe pertenecer a la escala seleccionada; si cambias de escala o raíz, las asignaciones que dejen de ser válidas se eliminan. Una nota asignada tiene prioridad sobre el mapa automático por grado.
- Toca 3 notas ascendentes distintas en menos de 2.5 s para **Impulso** (salto + dash).
- R reinicia. La meta está arriba a la derecha.
- El jugador no puede salir de la sala: rebota en los bordes.
- Con guitarra real: `./run.sh --device N --preset instrument_usb`, abre `/game` y pulsa **Guitarra**; el teclado queda como referencia y tocas el instrumento.

## Sandbox Godot

Hay un sandbox en `sandbox/godot/` que consume el mismo backend por TCP JSON Lines
y HTTP. Permite correr la matriz de duraciones 50/120/350/700 ms en headless, en
modo directo y con el backend real, y medir hold, apice y latencia de la cadena.
Ver `sandbox/godot/README.md`. El detector no se duplica: Godot solo consume
`note_on`/`note_off`.

El sandbox también incluye un panel **Guitarra (live)**: lista dispositivos de
entrada, permite elegir preset, sample rate y mezcla de canales, calibrar, iniciar/
detener la entrada real y ver el estado por `/api/health` cada 1.5 s. La detección
sigue en Python; Godot solo consume los eventos. La ruta audio→detector→TCP→Godot
se validó con una fuente Pulse virtual (tonos 220/261 Hz); el ME-25 aparece y abre
bien, pero su entrada estaba en silencio sin guitarra, así que la toca real queda
pendiente. La prueba headless es `--guitar-test --device 0 --preset instrument_usb --samplerate 44100`
(o `--device`/`--preset`/`--samplerate` del dispositivo que usa).

Endpoint usado por la página:

```http
POST /api/game/interval
{"scale":"major","root":60,"midi":64}
```

Respuesta (resumida):

```json
{"ok":true,"scale":"major","note":"Mi4","degree":2,"semitones":4,"octave_offset":0,"in_scale":true}
```

`GET /api/scales` devuelve las escalas y sus semitonos. El detector sigue siendo monofónico: las combinaciones son secuencias de notas, no acordes.

![Arena Phaser](docs/game-demo.png)

## API local

Puerto HTTP/SSE por defecto: `127.0.0.1:8765`. TCP JSON Lines: `127.0.0.1:8766`.

### Endpoints HTTP

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/health` | Estado del servidor, origen, running, error, sample rate |
| GET | `/api/config` | Configuración completa + runtime |
| POST | `/api/config` | Actualiza config (parcial). Acepta `source`, `input`, `detector`, `tracker`, `a4`, `publish_hz` |
| GET | `/api/state` | Snapshot actual del motor |
| GET | `/api/devices` | Entradas de audio disponibles |
| GET | `/api/stream` | SSE: estado a ~30 Hz con eventos |
| POST | `/api/start` | Inicia el motor (audio o simulador) |
| POST | `/api/stop` | Detiene el motor y emite `note_off` de la nota activa |
| POST | `/api/calibrate` | Recalcula ruido/gate |
| POST | `/api/simulate` | `{midi, velocity, duration}` en modo simulación |

El POST de config es parcial: el servidor fusiona con la configuración actual. Si cambias `source`, dispositivo, sample rate o blocksize, se reinicia la fuente; el resto se aplica al motor. Un error devuelve `{"ok": false, "error": "..."}` y el estado anterior no se rompe.

### SSE

```js
const es = new EventSource("/api/stream");
es.onmessage = (ev) => {
  const msg = JSON.parse(ev.data); // type:"state", config, wave, spectrum, events:[...]
  for (const event of msg.events || []) {
    if (event.type === "note_on") console.log("encendo", event.name, event.midi, event.cents);
    if (event.type === "note_off") console.log("apago", event.name, event.duration_ms, event.reason);
  }
  // msg.note / msg.candidate / msg.rms_db / msg.gate_db / msg.config ...
};
```

Cada mensaje SSE es un `state` con una lista `events`. El estado va a ~30 Hz; los eventos de nota se publican en cuanto ocurren y la cola del cliente no descarta mensajes con eventos. El stream es chunked y se reconecta solo si el servidor se reinicia (EventSource lo hace).

### TCP JSON Lines

`127.0.0.1:8766`: una línea JSON por mensaje, con el mismo formato (`type:"state"` + `events`). Es un flujo **servidor → cliente**; el control (config/start/stop/simulate) se hace por HTTP o con la librería Python. Ejemplo mínimo:

```python
import json, socket

with socket.create_connection(("127.0.0.1", 8766)) as sock:
    stream = sock.makefile("rb")
    for line in stream:
        msg = json.loads(line)
        for ev in msg.get("events", []):
            if ev["type"] == "note_on":
                print("ON ", ev["name"], ev["midi"], round(ev["cents"], 1))
            elif ev["type"] == "note_off":
                print("OFF", ev["name"], ev["duration_ms"], ev.get("reason"))
```

Hay un ejemplo más completo en `examples/tcp_client.py`.

### Eventos

Campos principales (versión de esquema `1`):

- `note_on`: `note_id`, `midi`, `name`, `freq`, `cents`, `velocity`, `confidence`, `reason` (`onset`/`change`/`retrigger`).
- `note_off`: `note_id`, `midi`, `name`, `freq`, `cents`, `duration_ms`, `reason` (`gate`/`change`/`retrigger`/`stop`).
- Comunes: `schema`, `seq`, `t` (wall clock), `mono_t` (tiempo del motor, desde el inicio), `source`.
- `state`: `running`, `source`, `device`, `samplerate`, `blocksize`, `frame_size`, `rms`/`rms_db`, `peak`/`peak_db`, `noise_floor`/`noise_db`, `gate`/`gate_db`, `is_active`, `note` (activa o `null`), `candidate`, `midi`/`name`/`freq`/`cents`/`velocity`/`confidence`, `calibrated`, `proc_ms`, `dropped`, `wave`, `spectrum`, `spectrum_hz`, `config`.

Semántica:

- Monofónico: como máximo una nota activa.
- `note_on` cuando el pitch es estable y se detecta el ataque (o después de un `note_off`).
- `note_off` cuando baja del gate durante el `hold`, al cambiar de nota, al reatarquer o al detener.
- Si tocas otra nota, se cierra la anterior y se abre la nueva (`reason="change"`).
- Si retocas la misma nota, se emite `note_off` con `reason="retrigger"` y un `note_on` nuevo, para que el juego cuente cada ataque. Hay una ventana de ignorancia tras el ataque para no confundir el transitorio con un reataque.
- `note_id` permite emparejar on/off. `seq` mantiene el orden.
- El motor no filtra por confianza en la emisión; el campo `confidence` lo hace disponible para que el juego decida. Puedes subir `min_confidence` en la config si quieres descartar detecciones dudosas en el tracker.

Ver `docs/PROTOCOL.md` para el detalle y los ejemplos.

## Usar el núcleo como librería

```python
from guitar_core.config import default_config
from guitar_core.engine import GuitarEngine
from guitar_core.sources import WavSource

config = default_config("manual")  # sin ganancia de entrada; el WAV ya tiene nivel
engine = GuitarEngine(config)
engine.start(source_name="wav")

source = WavSource("guitar.wav", target_samplerate=config.input.samplerate)
while (block := source.read(config.input.blocksize)) is not None:
    for event in engine.feed(block):
        print(event)
```

También puedes alimentar bloques desde tu propio hilo de audio: `engine.feed(block)` y leer la lista de eventos. El motor es monofónico y no depende de la UI ni del servidor.

CLI:

```bash
# Secuencia sintética (sin archivos)
python -m guitar_core.cli synth --notes 40,45,50,55,59,64

# Replay de un WAV (con remuestreo si hace falta)
python -m guitar_core.cli replay guitar.wav --preset manual

# Dispositivos
python -m guitar_server.cli --list-devices
```

El `replay` emite eventos JSONL por stdout y un resumen por stderr. Es útil para validar con grabaciones y para tests.

## Entradas: line-in vs interfaz USB

El mismo algoritmo sirve para ambos; la diferencia es el nivel, el ruido y la carga de la entrada. Una guitarra eléctrica pasiva es de alta impedancia y muy silenciosa: un adaptador 1/4"→1/8" directo al line-in puede funcionar, pero a menudo es muy bajo o ruidoso. Lo recomendable es una **interfaz USB con entrada instrumento/Hi-Z** o un **preamp/DI** antes del line-in.

Ver `docs/INPUTS.md` para la guía completa. Resumen:

- **Line-in**: perfil `line_in` (más ganancia inicial, high-pass ~65 Hz, gate ~10 dB, frame 50 ms). Canal 0 por defecto; evita mezclar canales para no cancelar fases. Desactiva mic boost, AGC y noise suppression en el sistema. Usa auriculares si vas a monitorear (la app no hace monitorización).
- **Interfaz USB / instrumento**: perfil `instrument_usb` (ganancia baja, high-pass ~45 Hz, frame 45 ms). Usa la entrada instrumento/Hi-Z si la interfaz tiene ambas.
- En ambos casos: elige el dispositivo correcto, la frecuencia que admita (48 kHz es un buen valor; 44.1 kHz si es el único), el canal si es estéreo, y pulsa **Calibrar silencio** con la guitarra sonando poco o nada. La señal `SNR pico/ruido` y el gate te dicen si sube/bajas ganancia o gate.
- Latencia: el frame de 45–50 ms es el compromiso entre estabilidad (necesita varios ciclos de El2) y respuesta. La latencia real incluye el buffer del dispositivo y la confirmación; el objetivo es <100–150 ms. El `proc_ms` del visor es solo el procesamiento del detector, no la latencia de extremo a extremo.
- Si hay mucho 50/60 Hz, prueba el notch 50/60 Hz; no afecta a los graves de guitarra (El2 ≈ 82 Hz) en la práctica, pero puedes desactivarlo si notas pérdida de bajo.

## Pruebas

```bash
.venv/bin/python -m unittest discover -s tests -v
```

27 pruebas cubren: conversiones de notas, escalas y grados, pitch con senos y la gama de guitarra (MIDI 40–84), A4 personalizado, silencio, secuencias, retriggers, cambios de nota sin falso retrigger, hold, stop, replay/resampling, resolución de sample rate (incluido el caso de un dispositivo solo 44.1 kHz), CLI y servidor (API, estáticos, config, TCP + simulación). Las pruebas no requieren guitarra ni hardware; el servidor de pruebas usa el simulador. Se hizo además una prueba manual con la entrada analógica del equipo (dispositivo 1) y con el ME-25 USB (dispositivo 0 a 44.1 kHz), una prueba de la UI con un navegador headless (sin errores de consola, piano, slider de ganancia, iniciar/pausar y selección de dispositivo) y una prueba del escenario Phaser (salto, doble salto, dash, combo, meta y reinicio). No se añadió una batería específica del juego: es un PoC y se validó con esa prueba manual.

## Estructura

```text
guitar_core/       núcleo reutilizable: config, notas, escalas, DSP, pitch, tracker, motor, fuentes, simulador, CLI
guitar_server/     servidor local: HTTP/SSE, TCP, arranque y CLI
web/               visor de referencia y arena Phaser (HTML/CSS/JS, sin build)
web/vendor/        Phaser 3.80.1 local para la arena
tests/             pruebas del núcleo, CLI y servidor
examples/          cliente TCP genérico
docs/              protocolo, entradas, capturas de la UI y del juego
run.sh, requirements.txt
```

- `guitar_core` no depende de la UI ni de la red. Es la parte reutilizable.
- `guitar_server` solo adapta transporte y config.
- `web` es un cliente de referencia; puedes sustituirlo.

## Limitaciones e ideas para después

- Monofónico: acordes/polifonía no están soportados de forma fiable en v1.
- La detección es una implementación propia tipo YIN, no un modelo de deep learning; es rápida y suficiente para notas individuales, pero un audio muy distorsionado o con muchos armónicos puede necesitar ajustes de frame/gate/confianza.
- No hay monitorización en tiempo real del audio (feedback/eco); usa auriculares si lo necesitas.
- El simulador es una guitarra sintética aproximada, no sustituye el comportamiento de una guitarra real.
- Mejoras naturales: acordes, perfiles de guitarra/afinación estándar con sugerencia de cejilla/cuerda, replay de WAV en la UI, WebSocket/broker, autoservicio de clientes, más ejemplos de motores.

## Solución de problemas

- **No aparece el dispositivo / error al iniciar**: `./run.sh --list-devices`; elige el índice con `--device`. El dispositivo por defecto puede ser un monitor o una entrada equivocada.
- **Error de sample rate / el dispositivo solo da 44.1 kHz**: al no indicar `--samplerate` la app ya usa la frecuencia por defecto del dispositivo (p. ej. 44.1 kHz en el ME-25 USB). Si la lanzaste con 48 kHz explícitamente, el error indica la frecuencia por defecto que conviene probar; o usa `--samplerate 44100`. La UI también ajusta el sample rate al elegir un dispositivo.
- **Señal muy baja**: sube la ganancia (hasta ±48 dB), comprueba el cable/preamp, usa la entrada instrumento si existe y mira la señal `SNR`. El line-in con guitarra pasiva a veces necesita un preamp/DI.
- **Muchos falsos eventos en silencio**: baja el margen de gate, calibra en silencio, cambia de dispositivo/entrada y desactiva filtros/AGC del sistema. El notch puede ayudar con el hum.
- **La nota salta una octava**: ajusta frame/gate/confianza, desactiva la corrección de octava solo si tu instrumento la necesita, y prueba con notas individuales. El detector está pensado para guitarra limpia y bien audible; la distorsión extrema es difícil.
- **Latencia**: usa el frame más bajo que sea estable (45–50 ms), evita buffers grandes del sistema y no aumentes el bloque sin necesidad. La latencia de extremo a extremo depende del dispositivo y del sistema operativo.
- **El visor no carga**: comprueba que el proceso está corriendo y que el puerto está libre (`--port`); el mensaje de error en la consola lo indica. Si usas `--host 0.0.0.0`, recuerda que la API no tiene autenticación.
- **TCP en uso**: `--tcp-port 0` lo desactiva o elige otro puerto.

## Licencia / uso

Uso libre para proyectos personales y comerciales según la licencia que elijas para este proyecto. El código incluido es una base, no un sustituto de un interfaz dedicado de instrumentos.