# Plan y decisiones — GuitarScope

Documento de definición cerrada antes de implementar y registro del estado.

## Objetivo

Un visor de guitarra que permita monitorizar la entrada de audio (line-in o interfaz USB) y saber la nota que se está tocando en un momento dado, para usarla como base de un juego. La interfaz debe poder reutilizarse/crearse para cualquier motor, empezando por web + API local, con el núcleo desacoplado de la interfaz.

## Decisiones aceptadas

1. **Monofónico primero**: detección de una nota a la vez (melodía). Los acordes/polifonía son una fase posterior y mucho más difícil.
2. **Uso libre/visualizador**: no se impone una mecánica de juego objetivo en el core. El visor muestra la nota, los céntimos, el nivel y el historial, y expone eventos. Un juego/Cliente consume esos eventos.
3. **Web + API local, con núcleo desacoplado**:
   - `guitar_core`: detección, tracker, motor, fuentes; sin UI ni red.
   - `guitar_server`: HTTP/SSE y TCP; sin lógica musical.
   - `web`: visor de referencia, reemplazable.
   - El mismo core se puede importar desde Python o alimentar con bloques.
4. **Ambos tipos de entrada**: line-in e interfaz USB/instrumento. El algoritmo es el mismo; los perfiles cambian parámetros iniciales (ganancia, filtros, gate, frame, canal). Todo es configurable.
5. **Sin ejemplos específicos de motor por ahora**: se entrega el protocolo documentado, OpenAPI/JSON-like y un cliente TCP genérico; se pueden añadir adaptadores de Godot/Unity/Unreal sin tocar el core.
6. **Plataforma**: primero Linux (entorno de desarrollo), código portable a Windows/macOS con Python + sounddevice/PortAudio; los pasos de instalación se documentan por sistema.
7. **UI en español**, oscura, sin build, como visor de referencia.

## Arquitectura

```text
guitarra → entrada (line-in / USB / WAV / simulador)
    → guitar_core: DSP → detector YIN-like → tracker monofónico → bus de eventos
        → CLI JSONL
        → SSE (navegador)
        → TCP JSON Lines (motores)
        → librería Python (feed de bloques)
guitar_ui (web) ── HTTP config/dispositivos/start/stop ──> guitar_server
```

- `guitar_core`: `config`, `notes`, `dsp`, `pitch`, `tracker`, `engine`, `sources`, `synth`, `simulator`, `live`, `bus`, `cli`.
- `guitar_server`: `server.py` (HTTP/SSE/TCP, clientes, ciclo de vida), `cli.py`.
- `web`: `index.html`, `styles.css`, `app.js`; cliente de referencia.
- Contrato versionado `schema: 1`; eventos `note_on`, `note_off`, `state`, más `warning/error` en el runtime.

## Semántica y parámetros

- Monofónico: una nota activa; `note_on` en ataque estable, `note_off` por gate/hold, cambio de nota, reataque o stop.
- Reataque de la misma nota: `note_off` (`retrigger`) + `note_on` nuevo, para contar ataques.
- `note_id` empareja on/off; `seq` ordena; `mono_t` es el tiempo del motor; `t` es wall clock.
- Parámetros: dispositivo, sample rate, canal/mezcla, ganancia, high-pass, notch, gate/margen, frame/hop, confianza mínima, confirmación, hold, retrigger (gap, ignora, subida), A4, ventana/percentil de ruido.
- Perfiles: `line_in`, `instrument_usb`, `manual`; cambian defaults, no la lógica.
- Latencia objetivo: <100–150 ms; frame 45–50 ms, block 512 @48k; depende del dispositivo.

## Hitos y estado

| Hito | Contenido | Estado |
|---|---|---|
| M0 | Definición y decisiones | Hecho |
| M1 | Núcleo headless: detector, tracker, fuentes, CLI, tests | Hecho (27 tests) |
| M2 | Entrada real (sounddevice), simulador, HTTP/SSE/TCP, calibración | Hecho; probado con dispositivo 1 y simulación |
| M3 | Visor web: monitor, ajustes, simulador, piano, demo | Hecho; probado con navegador headless |
| M3b | Escenario Phaser de prueba: escala → intervalo → acción, plataformas, combo, comandos asignables, movimiento por notas, freno del dash y rebotes | Hecho como PoC; probado headless |
| M4 | Docs, requirements, ejemplo TCP, pruebas del servidor | Hecho |
| M5 | Acordes, replay en UI, más clientes/engines, empaquetado | Opcional |

## Criterios de aceptación

- Con señal sintética y con guitarra real (notas individuales), la nota mostrada coincide con una referencia; los eventos on/off son coherentes; sin eventos en silencio.
- El core funciona sin la UI: un script Python recibe eventos; TCP los recibe; SSE los muestra el visor.
- Line-in y USB son configurables con el mismo detector; los perfiles solo cambian parámetros.
- El visor se arranca con un comando, permite elegir entrada, calibrar y tocar; el simulador funciona sin hardware.
- El núcleo es importable y testeable sin servidor/UI.

## Limitaciones aceptadas

- Sin acordes fiables; con acordes el detector puede seguir una componente y saltar.
- La detección es una implementación DSP tipo YIN, no un modelo aprendido; la distorsión extrema y el ruido pueden requerir ajustes.
- La latencia real depende del hardware/so; el objetivo es guiado, no una garantía criptográfica.
- El simulador no reproduce todos los matices de una guitarra (palmada, vibrato, ruido, teclas).
- La API TCP es de un solo sentido (servidor→cliente); el control es HTTP o la librería Python.

## Siguientes pasos posibles

1. Pruebas de aceptación con la guitarra real y ajuste de presets/gain/gate.
2. Modo acordes (multi-pitch) o al menos advertencia/estadística de polifonía.
3. Replay de WAV en la UI y captura/edición de configuraciones.
4. Adaptadores de motor (Godot/Unity/Unreal) si se necesitan.
5. Empaquetado/installador, posible WebSocket/broker, telemetría de latencia.