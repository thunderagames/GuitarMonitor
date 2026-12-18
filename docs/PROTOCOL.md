# Protocolo de eventos y API local

Versión de esquema: **1**. Todos los mensajes son JSON UTF-8. El servidor local escucha por defecto en `127.0.0.1` (solo loopback). La API está pensada para que un juego o cualquier cliente consuma los eventos sin depender del visor web.

## Transporte

### SSE (navegador)

`GET http://127.0.0.1:8765/api/stream`

- `Content-Type: text/event-stream`, codificado en chunked.
- Cada evento es una línea `data: {json}\n\n`.
- El primer mensaje es un estado inicial; después el servidor publica un estado cada ~30 ms (según `publish_hz`) y añade un array `events` con los eventos de nota pendientes.
- Comentarios `: ping` mantienen la conexión; el cliente los ignora.
- `EventSource` reconecta solo si el servidor se reinicia; el visor web lo usa directamente.

```js
const es = new EventSource("/api/stream");
es.onmessage = (ev) => {
  const msg = JSON.parse(ev.data);
  for (const e of msg.events || []) {
    if (e.type === "note_on") console.log("ON", e.name, e.midi, e.cents, e.confidence);
    if (e.type === "note_off") console.log("OFF", e.name, e.duration_ms, e.reason);
  }
  // msg.note, msg.candidate, msg.rms_db, msg.gate_db, msg.config, ...
};
```

La cola del cliente está pensada para **no perder eventos**: si llega demasiado rápido un estado, se descarta un estado viejo, pero no un mensaje con `events`. Si el consumidor se atrasa mucho, el estado más antiguo se reemplaza; los eventos se conservan mientras quepan en la cola (128 mensajes). Para un juego, esto evita perder un `note_on` por un estado periódico.

### TCP JSON Lines (motores)

`127.0.0.1:8766` (configurable con `--tcp-port`; `0` lo desactiva).

- Una línea JSON por mensaje, terminada en `\n`, sin nul bytes ni encoding especial.
- Flujo **servidor → cliente**. No hay comando en el mismo flujo para cambiar la config; eso se hace por HTTP o con la librería Python.
- Cada línea es un objeto de estado (`type:"state"`) con su array `events`.
- El cliente debe leer líneas y descartar estados sin eventos si solo le interesan las notas, o procesar ambos.

Ejemplo mínimo:

```python
import json, socket

with socket.create_connection(("127.0.0.1", 8766)) as sock:
    stream = sock.makefile("rb")
    for line in stream:
        msg = json.loads(line)
        for ev in msg.get("events", []):
            if ev["type"] == "note_on":
                print("ON", ev["name"], ev["midi"], round(ev["cents"], 1))
            elif ev["type"] == "note_off":
                print("OFF", ev["name"], ev["duration_ms"], ev.get("reason"))
```

Hay `examples/tcp_client.py` con opciones `--host/--port` y salida más legible.

### HTTP de control

| Método | Ruta | Cuerpo / respuesta |
|---|---|---|
| GET | `/api/health` | `{ok, version, source, running, error, tcp_error, samplerate, device, device_index}` |
| GET | `/api/config` | `{ok, config, runtime}` |
| POST | `/api/config` | Cuerpo parcial; responde la config completa, el runtime y un estado. Errores `400 {ok:false,error}` |
| GET | `/api/state` | Snapshot actual (sin `events`) |
| GET | `/api/devices` | `{ok, default_input, devices:[{index,name,hostapi,max_input_channels,default_samplerate,...}]}` |
| GET | `/api/scales` | `{ok, scales:[{id,name,semitones:[...]}]}` |
| POST | `/api/start` | Inicia el motor (audio o simulador) |
| POST | `/api/stop` | Detiene el motor y emite `note_off` de la nota activa |
| POST | `/api/calibrate` | Recalcula ruido/gate; responde `noise_floor`, `gate`, `rms` y `state` |
| POST | `/api/simulate` | `{midi, velocity, duration}`; solo en modo simulación |
| POST | `/api/game/interval` | `{scale, root, midi}`; devuelve grado, semitonos y si la nota está en la escala |

El POST de config es parcial y se fusiona con la actual. Acepta:

- `source`: `"audio"` o `"simulate"` (runtime, no forma parte de `AppConfig`).
- `input`: `preset`, `device`, `samplerate`, `channel`, `mix_channels`, `gain_db`, `highpass_hz`, `notch_hz`, `blocksize`, `frame_ms`, `gate_margin_db`, `min_gate_db`, y los campos de ruido/ventana.
- `detector`: `fmin`, `fmax`, `yin_threshold`, `min_confidence`, `octave_correction`.
- `tracker`: `confirm_frames`, `hold_ms`, `retrigger_min_gap_ms`, `retrigger_ignore_ms`, `retrigger_rise`, `retrigger_min_increase`, `velocity_ceiling`.
- Top-level: `a4`, `publish_hz`.

Si cambias `source`, `device`, `samplerate` o `blocksize`, el servidor reinicia la fuente (puede haber un microcalentamiento breve). Si el motor estaba parado, solo actualiza la config y no arranca.

### Escala y arena Phaser

`GET /api/scales` lista las escalas (`chromatic`, `major`, `minor`, `pentatonic_major`, `blues`, `mixolydian`). `POST /api/game/interval` recibe la escala, la raíz MIDI y la nota detectada:

```json
{"scale":"major","root":60,"midi":64}
```

Respuesta:

```json
{
  "ok": true,
  "scale": "major",
  "scale_name": "Mayor",
  "root": 60,
  "midi": 64,
  "note": "Mi4",
  "pitch_class": 4,
  "semitones": 4,
  "octave_offset": 0,
  "degree": 2,
  "in_scale": true,
  "nearest_degree": 2,
  "nearest_note": "Mi4"
}
```

- `degree` es el grado continuo dentro de la escala (cuenta octavas). Para una escala de 7 notas, Do5 sobre Do4 es el grado 7; en cromática, el 12.
- `semitones` es la distancia 0–11 desde la raíz.
- Si la nota no pertenece a la escala, `degree` es `null`, `in_scale` es `false` y se devuelve el grado/nota más cercanos.
- La arena Phaser usa este endpoint en cada `note_on` y mapea `degree % 3` a salto/dash/doble salto; las secuencias ascendentes de 3 notas disparan “Impulso”.

El escenario está en `web/game.html` y se abre en `/game`. Reutiliza el mismo SSE y el mismo motor; no duplica la detección.

## Formatos de evento

Cada mensaje `state` tiene:

```json
{
  "type": "state",
  "schema": 1,
  "seq": 42,
  "t": 1760000000.123,
  "mono_t": 12.345,
  "running": true,
  "source": "audio",
  "device": "HDA Intel PCH...",
  "device_index": 1,
  "samplerate": 48000,
  "blocksize": 512,
  "frame_size": 2400,
  "rms": 0.02,
  "rms_db": -34.0,
  "peak": 0.12,
  "peak_db": -18.4,
  "noise_floor": 0.001,
  "noise_db": -60.0,
  "gate": 0.004,
  "gate_db": -48.0,
  "is_active": true,
  "note": { "...": "nota activa o null" },
  "candidate": { "...": "última estimación o null" },
  "midi": 45,
  "name": "La2",
  "freq": 110.0,
  "cents": 3.2,
  "velocity": 0.7,
  "confidence": 0.93,
  "calibrated": true,
  "proc_ms": 1.8,
  "dropped": 0,
  "wave": [0.0, 0.1, "..."],
  "spectrum": [0.0, 0.4, "..."],
  "spectrum_hz": 2000.0,
  "config": { "...": "configuración completa" },
  "events": [
    { "type": "note_on", "schema": 1, "seq": 41, "t": 1760000000.100, "mono_t": 12.300, "source": "audio", "...": "..." }
  ]
}
```

- `t` es wall clock (`time.time()`), `mono_t` es el tiempo del motor en segundos desde el inicio de la ejecución (avanza con las muestras, no con el tiempo de procesamiento). Para sincronizar un juego, usa `mono_t` como reloj lógico y `t` para referencia de pared.
- `seq` es monótono por mensaje; los eventos también llevan su `seq`.
- `wave` son las últimas ~43 ms de audio (256 puntos) y `spectrum` 128 puntos de 0–2000 Hz normalizados a 0–1; son para visualización, no para la decisión de nota.
- `note` es la nota confirmada y activa (o `null`); `candidate` es la última estimación, incluso si no está confirmada. El visor muestra la candidata con un estilo “detectando”.
- `confidence` del estado es la de la nota activa o de la candidata.
- `config` incluye la configuración completa del motor (input/detector/tracker/a4/publish_hz).

### note_on

```json
{
  "type": "note_on",
  "schema": 1,
  "seq": 41,
  "t": 1760000000.100,
  "mono_t": 12.300,
  "source": "audio",
  "note_id": 7,
  "midi": 45,
  "name": "La2",
  "freq": 110.0,
  "cents": 3.2,
  "velocity": 0.72,
  "confidence": 0.93,
  "reason": "onset"
}
```

- `note_id` único por cada nota encendida (incluye retriggers).
- `reason`: `onset` (ataque/nueva nota), `change` (cambio desde otra nota), `retrigger` (reataque de la misma nota).
- `velocity` es 0–1 calculado a partir del RMS y el gate; no es un velocity de MIDI.
- `cents` es la desviación respecto a la nota más cercana con la referencia `a4` configurada.

### note_off

```json
{
  "type": "note_off",
  "schema": 1,
  "seq": 43,
  "t": 1760000000.900,
  "mono_t": 13.100,
  "source": "audio",
  "note_id": 7,
  "midi": 45,
  "name": "La2",
  "freq": 110.0,
  "cents": 2.8,
  "duration_ms": 800,
  "reason": "gate"
}
```

- `reason`: `gate` (bajó del umbral y expiró el hold), `change` (cambió a otra nota), `retrigger` (se reatarqueó la misma nota), `stop` (el motor se detuvo).
- `freq`/`cents` son los últimos valores estimados de la nota; `duration_ms` es desde el `note_on` hasta el `note_off`.

### Semántica y latencia

- Monofónico: como máximo una nota activa. Si tocas otra, se cierra la anterior y se abre la nueva.
- `note_on` se emite cuando el pitch es estable y se detecta el ataque (o después de un `note_off`). El retardo incluye el frame, la confirmación y el tiempo de publicación; es del orden de milisegundos decenas, no del frame completo, pero depende de la configuración y del dispositivo.
- `note_off` espera el `hold` (120 ms por defecto) después de que la señal baje del gate. Esto evita apagados por caídas momentáneas de la señal; para un juego puedes ajustarlo.
- Reataque: si se ataca la misma nota, se emite `note_off` (`retrigger`) y un `note_on` nuevo. Hay una ventana de ignorancia tras el ataque (`retrigger_ignore_ms`, 120 ms) y se exige que el pitch se mantenga estable un par de frames para no confundir un ataque de otra nota con un reataque.
- Los eventos se publican en cuanto ocurren; el estado va a ~30 Hz. La cola del cliente prioriza los mensajes con eventos.
- El motor no descarta eventos por confianza: la confianza viaja en el evento. Puedes subir `min_confidence` en el tracker para no considerar “sonando” una detección dudosa, pero los eventos ya emitidos no se revierten.
- La afinación `a4` cambia la referencia de MIDI/céntimos; los nombres de nota siguen siendo los mismos semitonos. El detector y el tracker usan el mismo `a4`.

## Errores y salud

- `/api/health` devuelve `running`, `source`, `error` y `tcp_error`. Si el dispositivo de audio falla, el servidor sigue atendiendo (para poder usar el simulador o corregir la config) y el error queda visible.
- Las llamadas de control devuelven `{"ok": false, "error": "..."}` con el código HTTP correspondiente.
- Al iniciar el servidor con una entrada inválida, el proceso no muere: el visor muestra el error y permite cambiar de dispositivo/o modo simulación.

## Ejemplo de secuencia

```text
note_on  La2 (45)  110.0 Hz  +3.2 ct  conf 0.93
note_off La2 (45)  800 ms  gate
note_on  Re3 (50)  146.8 Hz -1.1 ct  conf 0.95
note_off Re3 (50)  620 ms  change
note_on  Re3 (50)  146.9 Hz +0.4 ct  conf 0.96
note_off Re3 (50)  300 ms  retrigger
note_on  Re3 (50)  146.9 Hz +0.4 ct  conf 0.96
```

El juego puede ignorar los `note_off` intermedios si solo le interesan los ataques, o usarlos para duración/legato. Para un juego rítmico, los `note_on` son los eventos a puntuar; para un instrumento/scratch, los `note_off` y `duration_ms` importan.

## Librería Python

El mismo contrato está disponible en proceso:

```python
from guitar_core.config import default_config
from guitar_core.engine import GuitarEngine

engine = GuitarEngine(default_config("manual"))
# alimenta engine.feed(block) desde tu hilo/fuente
for event in engine.feed(block):
    print(event)
```

El `GuitarEngine` no abre puertos ni depende de la UI; `guitar_server` solo distribuye sus eventos por SSE/TCP y expone la config. Esto es lo que permite reutilizar el núcleo en otro motor o proceso.