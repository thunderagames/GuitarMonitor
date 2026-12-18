# Sandbox Godot — GuitarScope

Prototipo en **Godot 4.7** que consume el backend Python existente sin duplicar la
detección. El núcleo sigue en `guitar_core` (YIN/CMND + tracker monofónico);
Godot solo recibe `note_on` / `note_off` y ejecuta un jugador 2D para comparar
sentido, control y tiempos.

El sandbox incluye un modo **directo** (inyecta eventos locales, sin backend) y un
modo **backend** que envía notas a `/api/simulate`, recibe los eventos por TCP
JSON Lines y mide la cadena completa. También existe un modo **live** para conectar
un backend en modo audio/guitarra real.

El panel **Guitarra (live)** lista los dispositivos de entrada, permite elegir
preset, sample rate y mezcla de canales, calibrar, iniciar/detener la entrada real
y mostrar el estado por `/api/health` (cada 1.5 s). La detección sigue en Python;
Godot no abre el audio ni duplica el detector, solo consume `note_on`/`note_off`.

Se añadió `--device`, `--preset`, `--samplerate` y `--no-mix` a `--guitar-test` para
probar la entrada real desde la terminal.

## Qué incluye

- Cliente TCP JSON Lines + HTTP (`scripts/backend_client.gd`):
  - TCP: eventos `note_on` / `note_off` y estados.
  - HTTP: `/api/simulate`, `/api/health`, `/api/scales`, `/api/devices`,
    `/api/config`, `/api/start`, `/api/stop` y `/api/calibrate`.
- Panel de guitarra (`_build_guitar_panel` / `_start_guitar_with`): selecciona
  dispositivo, preset (`line_in`, `instrument_usb`, `manual`) y mezcla de canales;
  configura `source=audio`, arranca/detiene el motor y muestra el estado de
  `/api/health` cada 1.5 s. No toca el audio desde Godot.
- Jugador 2D (`scripts/player.gd`):
  - Salto por duración: la altura objetivo crece de `min_height` a `max_height`
    durante `full_hold` y el `note_off` corta el salto.
  - Salto fijo, dash, doble salto y pasos brevees de izquierda/derecha.
  - Tope de apice para que la altura no se dispare.
- Calculadora local de escala/grado en `main.gd`, con la misma regla que el
  backend. Evita una llamada HTTP por nota; el backend sigue siendo la única
  fuente de detección.
- Test headless con matriz de duraciones y repeticiones, salida por consola y CSV.
- Medición de: hold experimentado, apice, latencia evento→acción, latencia de
  entrega del evento y duración total.

## Requisitos

- Godot **4.7** (probado con 4.7.2 stable). El binario no se incluye en el repo.
- Para el modo backend, el servidor Python de GuitarScope en modo simulación.
- El modo directo no necesita backend ni pantalla (headless).

En este entorno se creó un enlace `~/.local/bin/godot` al binario 4.7.2 descargado,
así que `godot` ya está en PATH. Si no lo tienes, crea el enlace:

```bash
ln -sf /tmp/opencode/godot/Godot_v4.7.2-stable_linux.x86_64 ~/.local/bin/godot
```

En otra máquina, instala Godot 4.7 desde godotengine.org y añade su binario a PATH
(o usa la ruta completa en lugar de `godot`).

## Arranque

### Prueba directa (sin backend)

```bash
cd /home/user/GuitarMonitor/sandbox/godot
godot --headless --path . \
  -- --headless-test --count 3 --durations 50,120,350,700 \
  --output /tmp/godot_direct.csv
```

### Prueba con el backend real (cadena completa)

Terminal 1:

```bash
cd /home/user/GuitarMonitor
./run.sh --simulate --no-browser --port 8820 --tcp-port 8821
```

Terminal 2:

```bash
cd /home/user/GuitarMonitor/sandbox/godot
godot --headless --path . \
  -- --headless-test --backend \
  --http-port 8820 --tcp-port 8821 \
  --count 3 --durations 50,120,350,700 \
  --output /tmp/godot_backend.csv
```

Con los puertos por defecto (8765/8766) omite `--http-port` y `--tcp-port`.

### Ventana / juego interactivo

Con el backend en marcha en 8765/8766:

```bash
cd /home/user/GuitarMonitor/sandbox/godot
godot --path . \
  -- --mode simulate
```

### Guitarra real / dispositivo de audio

El botón **Guitarra (live)** de la HUD abre un panel con:

- **Dispositivo de entrada**: lista de `/api/devices`; al cargar selecciona el ME-25
  si existe (índice 0 en este equipo) o el dispositivo por defecto.
- **Preset de entrada**: `line_in`, `instrument_usb` o `manual`.
- **Mezclar canales**: activado por defecto (promedia L/R).
- **Actualizar dispositivos**, **Calibrar**, **Iniciar guitarra**, **Detener**.
- **Estado**: `/api/health` cada 1.5 s con `source`, dispositivo, `samplerate`,
  `running`, `error` y `tcp_error`.

Al pulsar **Iniciar guitarra** el sandbox hace, en orden:

1. `POST /api/stop`.
2. `POST /api/config` con `{"source":"audio","input":{"device":N,"preset":"...","samplerate":44100,"mix_channels":true}}`.
3. `POST /api/start`.
4. Cambia el modo a `live`; desde entonces los eventos TCP alimentan al jugador y
   las teclas A/S/D/F/G no envían notas (se toca el instrumento).

La detección sigue en Python (YIN/CMND + tracker). Godot no abre el dispositivo de
audio ni duplica el detector; solo recibe `note_on`/`note_off` por TCP.

#### Prueba headless del dispositivo

```bash
cd /home/user/GuitarMonitor/sandbox/godot
godot --headless --path . -- --guitar-test \
  --device 0 --preset instrument_usb --samplerate 44100
```

Opciones: `--device N`, `--preset line_in|instrument_usb|manual`, `--samplerate N`
y `--no-mix` (por defecto mezcla). El test lista los dispositivos, arranca el motor,
calibra, muestra `/api/health`, detiene el motor y sale con 0 si todo fue bien. Si
la entrada está en silencio imprime un aviso y un `rms` próximo a 0.

### `godot: command not found` o “Unknown command”

- `godot` debe estar en PATH. En este entorno ya hay un enlace en `~/.local/bin/godot`.
- La forma es: `godot [opciones de Godot] --path <proyecto> -- [argumentos del proyecto]`.
  `--headless` es una opción de Godot (va antes de `--path`); `--headless-test` es un
  argumento del proyecto (va después de `--`). Si lo pones antes de `--`, Godot puede
  responder “Unknown command”.
- Si el error es del sistema (“command not found”), el binario no está en PATH: usa
  la ruta completa o crea el enlace indicado arriba.

### Backend no disponible / “TCP desconectado”

El sandbox puede arrancar antes que el servidor Python; en ese caso no es un error
grave:

- El cliente reintenta TCP cada 0.5 s y carga `/api/scales` unas veces. Si el backend
  aparece después, se conecta solo y los eventos funcionan.
- Si no hay backend, usa las escalas incorporadas (igual que el backend por defecto)
  y avisa con un mensaje claro. Los eventos TCP seguirán funcionando cuando esté.
- Los mensajes ahora incluyen el endpoint (`TCP 127.0.0.1:8766`) y solo se informa de
  conexiones reales; antes aparecía un “conectado/desconectado” cada 0.5 s aunque el
  backend no estuviera levantado.
- Revisa que el servidor esté en modo simulación y en los puertos que uses:
  `./run.sh --simulate --no-browser --port 8765 --tcp-port 8766`. Si cambias puertos,
  pásalos a Godot con `--http-port` y `--tcp-port`.
- El error antiguo de “Parse JSON failed” venía de una respuesta HTTP vacía cuando el
  backend no estaba arriba; ahora se muestra un mensaje limpio y no se intenta parsear
  como JSON.

Controles:

- `1`..`4`: duración de nota 50 / 120 / 350 / 700 ms.
- `A S D F G`: en `simulate`/`direct`, envían las notas 60..64 (grados 0..4) con
  la duración seleccionada; en `live` no envían nada (se toca el instrumento).
- `Space`: en `simulate`/`direct`, envía/injeta la nota 60; en `live`, informa de
  que hay que tocar el instrumento.
- `R`: reinicia. `M`: cambia entre `simulate`, `direct` y `live`.
- `J` / `K`: doble salto / dash manual.

En modo `direct`, las teclas de acción actúan sin backend; en `live`, el backend
debe estar en modo audio y se toca con el instrumento (las teclas no envían notas).

## Resultados obtenidos (headless, 3 repeticiones)

Matriz 50 / 120 / 350 / 700 ms, salto por duración, escala cromática, root 60.

| Duración | Directo: hold | Directo: apice | Backend: hold | Backend: apice | Cadena backend→acción |
|---:|---:|---:|---:|---:|---:|
| 50 ms | 200 ms | 59.9 px | 180 ms | 49.2 px | 4 ms |
| 120 ms | 276 ms | 83.6 px | 262 ms | 79.4 px | 4 ms |
| 350 ms | 504 ms | 153.9 px | 496 ms | 151.3 px | 3 ms |
| 700 ms | 855 ms | 180.1 px | 849 ms | 180.1 px | 6 ms |

Notas:

- El caso **directo** corta el sostén a `duración + 150 ms` a propósito (control
  determinista). El caso **backend** usa el `note_off` real del tracker:
  `duración + ~129 ms` (hold del tracker 120 ms + ~9 ms de envío/procesamiento).
- El apice escala con la duración y se corta en el máximo de 180 px. Las diferencias
  de los casos cortos vienen del hold distinto y del rampeo de altura, no de una
  detección errónea.
- La latencia de la cadena backend→acción fue de **1–7 ms** en las corridas; la
  entrega del evento fue de ~1–7 ms. El transporte no es el cuello de botella.
- El caso directo y el backend coinciden en la forma y en el tope; la diferencia de
  los casos cortos es el hold de prueba, no una regresión.

### Validación de guitarra y entrada real

- **ME-25 en este equipo** (`--device 0`, 44100 Hz, `instrument_usb`): `/api/devices`
  lo lista como `ME-25: USB Audio (hw:0,0)`; config/start/calibrate/health/stop
  responden `ok: true`. La calibración sin guitarra dio
  `noise_floor≈9.2e-8`, `gate=0.001`, `rms≈1.0e-7` (silencio digital), así que el
  aviso de entrada en silencio es correcto: **la detección acústica con la guitarra
  real todavía no se ha ejecutado**.
- **Ruta audio virtual (Pulse)**: con un `null sink` + `remap source` y un tono de
  220 Hz, el backend (device 14 de su lista, PipeWire/Pulse) emitió `note_on` La3
  (MIDI 57, 220.97 Hz, confianza 0.481) y `note_off` a los 1126 ms
  (`reason=gate`); el stream TCP tuvo 233 mensajes. Con el sandbox en `--mode live`,
  un tono C4 (261.63 Hz, MIDI 60) mostró `Do4 · grado 0 → jump`; el tono de 220 Hz
  mostró el mapeo `La3 → double` (el doble salto requiere estar en el aire). Esto
  valida audio → detector → TCP → Godot en modo live, sin usar la guitarra física.
- **`--guitar-test --device 14 ...` con tono reproducido**: arranque, calibración,
  health y stop OK; la calibración dio `rms≈0.0525` (no silencio), confirmando que
  el test puede captar audio real a través de la fuente virtual.

Notas:

- El ME-25 es un BOSS ME-25; en este equipo aparece como `hw:0,0` a 44100 Hz. Sin
  guitarra/entrada, su USB capture es silencio. Para validar la guitarra real,
  conecta la guitarra al ME-25, enciende la unidad, verifica que no esté en mute y
  repite `--guitar-test --device 0 ...`.
- Si usas otra entrada, cambia `--device` por el índice de `/api/devices` y el
  `--samplerate` de ese dispositivo. El preset `instrument_usb` asume entrada de
  instrumento; `line_in` para línea y `manual` para ajustes manuales.
- En modo `live`, las teclas A/S/D/F/G no envían notas (el instrumento es la
  entrada); `M` cambia de modo y `Space` informa de que hay que tocar el instrumento.

## Qué se corrigió durante el sandbox

1. **Simulador y pacing**: el bucle de silencio esperaba la cola con
   `get(timeout=0.01)`, lo que añadía hasta 10 ms por bloque y estiraba el hold
   entre notas. Se cambió a `get_nowait()`; el bloque de silencio ya duerme el
   tiempo real. Los 27 tests de Python siguen en verde.
2. **Reset del jugador**: el estado de “en el suelo” puede quedar pegado tras un
   salto; se añadi una pausa de 0.15 s antes de comprobar el suelo para no lanzar
   la siguiente nota con el jugador aún cayendo.
3. **Tope de apice**: la primera versión del salto por duración podía superar el
   `max_height`; se controla la altura objetivo para que el apice quede dentro de
   `min_height`..`max_height`.
4. **Instrumentación**: se separaron `hold` experimentado, duración del evento
   `note_off`, entrega del evento y latencia evento→acción. Así se distingue el
   comportamiento del detector/del backend del transporte y del frame del juego.

## Limitaciones y siguientes pasos

- Es un corte vertical, no una clonación completa de Phaser: no incluye todavía
  asignaciones de comandos, combo completo ni la interfaz visual completa.
- Headless valida lógica y tiempos; para *feel* hay que ejecutarlo en ventana con
  pantalla y probar con guitarra real.
- La validación acústica con guitarra física está pendiente: el ME-25 se abre y se
  configura bien, pero sin entrada su captura es silencio; la ruta audio virtual
  (Pulse) ya validó detector + TCP + Godot live. Ver la sección de validación.
- Próximos naturales: combo/assignments, comparación directa con el PoC Phaser en la
  misma matriz, prueba con instrumento real, y solo entonces evaluar un core C++ o
  GDExtension. El cliente está desacoplado del detector, así que un cambio de lenguaje
  del backend no obliga a reescribir el juego; si se quiere un solo proceso, se puede
  añadir un GDExtension por encima del mismo contrato.