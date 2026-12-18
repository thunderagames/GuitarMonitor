# Entradas: line-in e interfaz USB

GuitarScope usa el mismo detector para cualquier entrada de audio. Los perfiles solo ajustan parámetros iniciales; la lógica de detección no cambia. La meta es que puedas pasar de un adaptador de line-in a una interfaz USB sin cambiar de código, solo de dispositivo y perfil (y de los parámetros que la señal requiera).

## Dos caminos recomendados

### 1. Interfaz USB con entrada instrumento/Hi-Z (recomendado)

- Cable guitarra → entrada **instrumento** (Hi-Z) de la interfaz. Si la interfaz tiene además una entrada línea, usa la instrumento para la guitarra.
- Interfaz → PC (USB). El driver/OS expone un dispositivo de entrada.
- En GuitarScope: `--list-devices`, elige el dispositivo, perfil `instrument_usb`, sample rate 48 kHz si el dispositivo lo admite (o el que muestre como por defecto), canal 0/mono según el caso.
- Ventajas: nivel adecuado para guitarra, menos ruido, mejor compatibilidad con la impedancia, menor risk de que el line-in del PC se sature o quede sin nivel.
- Si la interfaz tiene un knob de gain, empieza bajo y sube hasta que el visor vea un nivel cómodo sin clipping; luego **Calibrar silencio**.

### 2. Line-in del PC (posible, más delicado)

- Una guitarra eléctrica pasiva es de alta impedancia y muy baja energía. Un adaptador 1/4"→1/8" directo al line-in a veces funciona, pero puede ser muy silencioso, perder bajo o introducir ruido. Para mejor resultado usa un **preamp/DI** o una entrada de instrumento.
- Conecta la guitarra al line-in (no al micrófono si hay que elegir), selecciona ese dispositivo y el perfil `line_in`.
- El perfil `line_in` arranca con más ganancia, high-pass ~65 Hz y gate ~10 dB. Ajusta la ganancia según el nivel; la señal `SNR pico/ruido` del visor es tu aliada.
- Si el line-in es estéreo, usa el canal 0 (donde está la guitarra) y evita “Mezclar” si una cara es silencio o tiene ruido/fase opuesta; mezclar puede cancelar la señal.
- Desactiva en el sistema: “microphone boost/AGC”, “noise suppression”, “echo cancellation” y cualquier procesamiento automático de la entrada. Si el line-in comparte chassis con el micrófono, asegúrate de haber elegido la entrada correcta.

## Niveles y ganancia

- La guitarra eléctrica sin preamp es muy silenciosa para un line-in; la ganancia del perfil es solo un punto de partida. En el visor, el medidor RMS y la línea de gate muestran el nivel.
- Si el nivel es muy bajo: sube la ganancia (hasta ±48 dB en la UI) y revisa el SNR. Si sube la ganancia y el ruido sube más que la señal, necesitas un preamp/DI o una entrada mejor, no solo más ganancia.
- Si el nivel es alto/clipping: baja la ganancia. El visor muestra peak; un peak cerca de 0 dBFS con distorsión indica exceso.
- El `gate` es un margen sobre el ruido de fondo (por defecto ~10 dB en los perfiles). Si hay falsos positivos en silencio, sube el margen o calibra; si no detects notas razonablemente fuertes, baja el margen (sin pasar por debajo de lo que te dé ruido).
- **Calibrar silencio**: con la guitarra en reposo (y el ruido de la sala representativo), pulsa **Calibrar silencio**. El servidor calcula un percentil bajo del RMS en la ventana de ruido (10 s por defecto, percentil 10) y ajusta el floor/gate. Repite después de cambiar de sitio/dispositivo o de ganancia.
- La señal `SNR pico/ruido ≈ ... dB` en el visor es una señal diagnóstica: por debajo de ~10 dB, probablemente necesites más ganancia/entrada mejor o menos ruido; por encima, la señal debería detectarse bien si el gate está bien puesto. La simularción no tiene SNR real (usa el generador).

## Filtros y parámetros

| Parámetro | Para qué sirve | Valores típicos |
|---|---|---|
| `highpass_hz` | Quita DC, rumbos y ruido subsónico. No debe eliminar el grave de guitarra (El2 ≈ 82 Hz) | 40–70 Hz |
| `notch_hz` | Atima un hum de 50/60 Hz | 0 (off), 50, 60 |
| `gain_db` | Ganancia digital de la entrada | −24…+48 dB (el perfil lo inicializa) |
| `gate_margin_db` | Margen del gate sobre el ruido de fondo | 0–40 dB (perfiles ~10) |
| `frame_ms` | Ventana de detección. Debe contener varios ciclos de El2; 40 ms es ~3,3 ciclos | 40–60 ms (baja latencia vs estabilidad) |
| `blocksize` | Tamaño de bloque de la fuente; afecta latencia/throughput | 256–1024 (512 típico) |
| `samplerate` | Frecuencia de muestreo | 48 kHz recomendado; 44.1 kHz si el dispositivo solo lo admite |
| `channel` / `mix_channels` | Elegir canal o mezclar | Canal 0 normal; mezclar solo si ambas caras son útiles |
| `min_confidence` | Confianza mínima para considerar “sonando” | 0.3–0.6 |
| `hold_ms` | Tiempo que la nota sigue activa después de bajar del gate | 80–200 ms |
| `confirm_frames` | Frames de confirmación para un note_on | 1–3 (2 típico) |
| `retrigger_*` | Reataque: gap, ventana de ignorancia, subida y aumento mínimos | Ajustar según la respuesta |
| `a4` | Referencia de afinación | 440 (o la de tu referencia) |

El `frame_ms` es el compromiso principal: más frame = más estable para notas graves, más latencia. El `blocksize` no cambia la ventana de detección (el motor usa los últimos `frame_size` muestras), pero afecta al granularity de los eventos y al buffer de la fuente.

## Sample rates y canales

- La frecuencia por defecto del dispositivo es el punto de partida; 48 kHz es preferible cuando está disponible. Si el dispositivo solo da 44.1 kHz, el receptor funciona y el motor adapta el frame a esa frecuencia. Evitar cambios de sample rate en caliente si se puede elegir uno solo.
- El motor no re-muestrea la fuente en vivo; el `SoundDeviceSource` pide la frecuencia configurada. Si no la admite, el arranque falla con un error claro; elige una frecuencia soportada (la lista muestra la frecuencia por defecto, pero la apertura real es la validación final).
- Estéreo: la guitarra normalmente va a un canal. Si el dispositivo es estéreo y solo una cara tiene la guitarra, usa ese canal. “Mezclar” es útil si la señal está repartida, pero puede cancelar por fase; compruébalo con la guitarra y con el silencio.
- Si el dispositivo tiene varias entradas (mic/line-in/loopback), verifica cuál es cuál con `--list-devices` y probando un tono/una nota. El nombre no siempre es inequívoco.

## Latencia

La cadena incluye: buffer del dispositivo, bloque leído, frame de detección, confirmación del tracker y publicación del evento. El frame de 45–50 ms y el bloque de 512 @48k (10,7 ms) son un buen punto de partida; la latencia real depende del driver/so y del buffer de la interfaz.

- Para menos latencia: frame 45 ms, bloque 256–512, sin procesos en medio, driver nativo/PipeWire/ALSA bien configurado.
- Para más estabilidad: frame 60 ms, confianza mínima algo más alta, confirmación 2–3 frames.
- El visor muestra `proc_ms` (tiempo del detector en ese frame) y el frame/tamaño; no mide la latencia de extremo a extremo. Si necesitas medirla, usa un golpe/click y compara el tiempo de entrada/salida con un oscilloscopio o una referencia; o mide en tu juego la diferencia entre el evento y la respuesta del actuator.
- El objetivo del proyecto es <100–150 ms de punta a punta; no es una garantía para todo hardware.

## Ruido, hum y picking

- **Hum 50/60 Hz**: prueba el notch 50/60 Hz. El El2 (82 Hz) no está en el antílogo; si notas pérdida de grave, desactívalo o baja el rango del notch.
- **Ruido de silla/ambiental**: el gate y el ruido de fondo lo manejan; acerca la guitarra/usa un preamp limpio, apaga fuentes y calibra.
- **Distorsión/pick**: la distorsión añade armónicos; el detector sigue la fundamental si es lo bastante fuerte, pero el ruido y los armónicos pueden confundir. Prueba con el poco pick/distorsión posible y ajusta frame/confianza.
- **Cambios de tacto**: el retrigger y el hold están pensados para notas individuales; con acordes o polífonia el detector monofónico puede saltar. Para acordes, necesitarías una extensión multi-pitch (fase posterior).
- **Sustracciones/errores de detección**: prueba la nota con un afinador de referencia, revisa el SNR, el gate y el frame; la UI muestra la candidata y la confianza para distinguir “sin señal” de “detectando pero dudoso”.

## Configuración por sistema (notas)

- **Linux (este entorno)**: el app usa `sounddevice`/PortAudio sobre PulseAudio/PipeWire/ALSA. Asegura estar en el grupo `audio`, que el servidor de audio esté corriendo y que el dispositivo no esté monopolizado. `--list-devices` muestra los índices. El dispositivo por defecto puede ser un monitor; elige explícitamente la entrada.
- **Windows**: Python + `sounddevice` (PortAudio); en el panel de sonido elige la entrada correcta y desactiva procesos automáticos. El mismo comando `python -m guitar_server.cli --device N` (el índice puede diferir; usa `--list-devices`).
- **macOS**: concede permiso de micrófono/entrada a la terminal/app según el sistema; el dispositivo y el canal pueden diferir. El visor web y la API son los mismos.
- En cualquier sistema: si el dispositivo por defecto es un monitor/loopback, elige la entrada física; si usas un virtual cable/loopback, asegura que la guitarra se esté enviando ahí y no solo saliendo por los altavoces.

## Prueba rápida

1. `./run.sh --list-devices` y anota el índice de la entrada.
2. `./run.sh --device N --preset instrument_usb` (o `line_in`) y abre el visor.

Si el dispositivo solo admite 44.1 kHz (p. ej. el ME-25 USB, device 0), no hace falta pasar `--samplerate`: al no indicarlo la app usa la frecuencia por defecto del dispositivo. Si la lanzas con 48 kHz explícitamente, el error indica la frecuencia por defecto que conviene probar. La UI también cambia el sample rate al elegir un dispositivo, usando su valor por defecto.
3. Con la guitarra en silencio, **Calibrar silencio**.
4. Toca una nota fuerte y sostenida (por ejemplo Mi2 o La3). Comprueba que la nota, la frecuencia y los céntimos son coherentes con un afinador; que la confianza es alta; que el RMS está por encima del gate; y que no hay eventos espurios en el silencio.
5. Si falta señal, sube la ganancia/baja el gate; si hay ruido/falsos eventos, baja la ganancia/sube el gate, calibra y revisa el notch/el canal.
6. Prueba un escala rápida y un reataque de la misma nota; el log debe mostrar los `note_on`/`note_off` esperados (incluido `retrigger` si retocas).
7. Si usas el simulador, elige **Simulación** y toca el piano/teclado; no usa el hardware y sirve para validar la UI/API antes de montar la guitarra.