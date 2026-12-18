extends Node2D

## Sandbox de Godot para GuitarScope.
##
## Modos:
## - simulate: el cliente envía notas a /api/simulate; el backend sintetiza,
##   detecta y devuelve note_on/note_off por TCP. Prueba el extremo real.
## - direct: inyecta eventos localmente, sin backend. Sirve para probar el
##   jugador/mecánicas y para el test headless determinista.
## - live: solo recibe eventos; usa el backend en modo audio/guitarra real.
##
## El escala/intervalo se calcula localmente (misma regla que el backend) para
## evitar una llamada HTTP por nota. Eso es una de las opciones que se comparan.

const ACTIONS := ["jump", "dash", "double", "left", "right"]
const NOTE_STEPS := ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]

const BUILTIN_SCALES := {
    "chromatic": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "pentatonic_major": [0, 2, 4, 7, 9],
    "blues": [0, 3, 5, 6, 7, 10],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
}

var opt := {}
var headless_test := false
var backend_matrix := false
var guitar_test := false
var mode := "simulate"
var duration_ms := 120.0
var player_jump_mode := "duration"
var test_durations := [50.0, 120.0, 350.0, 700.0]
var test_count := 1
var scale_id := "chromatic"
var root_midi := 60
var output_csv := ""
var guitar_panel: PanelContainer
var guitar_button: Button
var device_option: OptionButton
var preset_option: OptionButton
var mix_check: CheckButton
var guitar_status_label: Label
var devices: Array = []
var guitar_busy := false
var guitar_timer := 0.0
var guitar_device := -1
var guitar_preset := "instrument_usb"
var guitar_samplerate := 0
var guitar_mix := true

var next_note_id := 1
var rows: Array = []
var rows_by_id := {}
var pending := {}
var current_requested_duration := 0.0
var current_row := {}
var last_note := {}
var last_log := ""
var log_lines: Array = []
var scales := {}
var backend_connected := false

var player: CharacterBody2D
var hud_box: VBoxContainer
var status_label: Label
var note_label: Label
var jump_label: Label
var timing_label: Label
var log_label: Label
var goal_rect := Rect2(1000, 540, 80, 120)


func _ready() -> void:
    opt = _parse_args(OS.get_cmdline_user_args())
    headless_test = _as_bool(opt.get("headless-test", false))
    backend_matrix = _as_bool(opt.get("backend", false))
    guitar_test = _as_bool(opt.get("guitar-test", false))
    duration_ms = float(opt.get("duration", 120.0))
    test_count = int(opt.get("count", 1))
    scale_id = str(opt.get("scale", "chromatic"))
    root_midi = int(opt.get("root", 60))
    if opt.has("jump-mode"):
        player_jump_mode = str(opt["jump-mode"])
    if opt.has("durations"):
        test_durations = _parse_floats(str(opt["durations"]))
    if opt.has("output"):
        output_csv = str(opt["output"])
    if opt.has("device"):
        guitar_device = int(opt["device"])
    if opt.has("preset"):
        guitar_preset = str(opt["preset"])
    if opt.has("samplerate"):
        guitar_samplerate = int(opt["samplerate"])
    if opt.has("no-mix"):
        guitar_mix = false

    scales = BUILTIN_SCALES.duplicate(true)
    Backend.configure(
        str(opt.get("host", "127.0.0.1")),
        int(opt.get("http-port", 8765)),
        int(opt.get("tcp-port", 8766))
    )

    _build_world()
    _build_hud()

    if guitar_test:
        _run_guitar_test()
        return

    if headless_test and not backend_matrix:
        # Prueba directa: no hace falta ni TCP ni HTTP; el test inyecta eventos.
        _update_hud()
        _run_headless_test()
        return

    Backend.start()
    _log("Backend: TCP %s:%d / HTTP %s:%d" % [
        Backend.host,
        Backend.tcp_port,
        Backend.host,
        Backend.http_port,
    ])
    Backend.connected_changed.connect(_on_connected)
    Backend.error.connect(_on_backend_error)
    Backend.note_on.connect(_on_backend_note_on)
    Backend.note_off.connect(_on_backend_note_off)

    _update_hud()
    if headless_test:
        _run_headless_test()
    else:
        _start_interactive()


func _process(delta: float) -> void:
    if player != null and not player.won and goal_rect.has_point(player.position):
        player.won = true
        _log("Meta alcanzada")
    if not headless_test and not guitar_test and guitar_panel != null and guitar_panel.visible and not guitar_busy:
        guitar_timer += delta
        if guitar_timer >= 1.5:
            guitar_timer = 0.0
            _refresh_guitar_status()
    _update_hud()


func _parse_args(argv: PackedStringArray) -> Dictionary:
    var result := {}
    var i := 0
    while i < argv.size():
        var key := str(argv[i])
        if key.begins_with("--"):
            var name := key.substr(2)
            if i + 1 < argv.size() and not str(argv[i + 1]).begins_with("--"):
                result[name] = argv[i + 1]
                i += 1
            else:
                result[name] = "true"
        i += 1
    return result


func _as_bool(value: Variant) -> bool:
    match typeof(value):
        TYPE_BOOL:
            return value
        TYPE_FLOAT:
            return value != 0.0
        TYPE_STRING:
            var text := str(value).to_lower()
            return text == "true" or text == "1" or text == "yes"
        _:
            return false


func _parse_floats(text: String) -> Array:
    var result := []
    for part in text.split(","):
        part = part.strip_edges()
        if part.is_empty():
            continue
        result.append(float(part))
    return result


func _build_world() -> void:
    var bg := Polygon2D.new()
    bg.polygon = PackedVector2Array([
        Vector2(0, 0), Vector2(1100, 0), Vector2(1100, 720), Vector2(0, 720)
    ])
    bg.color = Color("#0b0f14")
    add_child(bg)

    var ground := StaticBody2D.new()
    ground.position = Vector2(0, 700)
    add_child(ground)
    var ground_shape := CollisionShape2D.new()
    var ground_rect := RectangleShape2D.new()
    ground_rect.size = Vector2(1100, 40)
    ground_shape.shape = ground_rect
    ground.add_child(ground_shape)
    var ground_visual := Polygon2D.new()
    ground_visual.polygon = PackedVector2Array([
        Vector2(0, 0), Vector2(1100, 0), Vector2(1100, 40), Vector2(0, 40)
    ])
    ground_visual.color = Color("#263241")
    ground.add_child(ground_visual)

    player = CharacterBody2D.new()
    player.set_script(load("res://scripts/player.gd"))
    player.position = Vector2(120, 600)
    player.jump_mode = player_jump_mode
    add_child(player)

    var goal := Polygon2D.new()
    goal.position = goal_rect.position
    goal.polygon = PackedVector2Array([
        Vector2.ZERO, Vector2(goal_rect.size.x, 0),
        Vector2(goal_rect.size.x, goal_rect.size.y), Vector2(0, goal_rect.size.y)
    ])
    goal.color = Color("#f472b6")
    add_child(goal)


func _build_hud() -> void:
    var canvas := CanvasLayer.new()
    add_child(canvas)
    var root := Control.new()
    root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    root.mouse_filter = Control.MOUSE_FILTER_PASS
    canvas.add_child(root)

    hud_box = VBoxContainer.new()
    hud_box.position = Vector2(16, 16)
    hud_box.custom_minimum_size = Vector2(620, 0)
    hud_box.add_theme_constant_override("separation", 4)
    root.add_child(hud_box)

    status_label = _add_label("GuitarScope Godot · conectando...", 18)
    note_label = _add_label("", 20)
    jump_label = _add_label("", 18)
    timing_label = _add_label("", 18)
    log_label = _add_label("", 16)
    log_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART

    if not headless_test and not guitar_test:
        guitar_button = Button.new()
        guitar_button.text = "Guitarra (live)"
        guitar_button.pressed.connect(_toggle_guitar_panel)
        hud_box.add_child(guitar_button)
        _build_guitar_panel()


func _panel_label(text: String, size: int) -> Label:
    var label := Label.new()
    label.text = text
    label.add_theme_font_size_override("font_size", size)
    return label


func _add_label(text: String, size: int) -> Label:
    var label := Label.new()
    label.text = text
    label.add_theme_font_size_override("font_size", size)
    label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    hud_box.add_child(label)
    return label


func _update_hud() -> void:
    if status_label == null:
        return
    status_label.text = "Modo: %s · Duración: %d ms · TCP: %s · Escala: %s root %d · Salto: %s" % [
        mode,
        int(duration_ms),
        "conectado" if backend_connected else "reconectando",
        scale_id,
        root_midi,
        player_jump_mode,
    ]
    note_label.text = _last_note_text()
    jump_label.text = _last_jump_text()
    timing_label.text = _last_timing_text()
    log_label.text = last_log


func _last_note_text() -> String:
    if last_note.is_empty():
        return "Nota: ninguna"
    return "%s · MIDI %d · grado %s → %s" % [
        str(last_note.get("note", "?")),
        int(last_note.get("midi", 0)),
        str(last_note.get("degree", "?")),
        str(last_note.get("action", "?")),
    ]


func _last_jump_text() -> String:
    var info: Dictionary = player.last_jump_info if player != null else {}
    if info.is_empty() and not current_row.is_empty():
        info = current_row
    if info.is_empty():
        return "Salto: sin datos"
    var apex := float(info.get("height_px", info.get("apex_px", 0.0)))
    return "Salto: %s · apex %.1f px · hold %d ms" % [
        str(info.get("mode", player_jump_mode)),
        apex,
        int(info.get("hold_ms", 0)),
    ]


func _last_timing_text() -> String:
    if current_row.is_empty():
        return "Tiempos: esperando nota..."
    var on_ms := int(current_row.get("note_on_receipt_ms", 0))
    var action_ms := int(current_row.get("action_start_ms", 0))
    var total_ms := int(current_row.get("jump_total_ms", 0))
    return "on→acción: %d ms · total: %d ms · estado: %s" % [
        action_ms - on_ms,
        total_ms,
        str(current_row.get("status", "ok")),
    ]


func _log(message: String) -> void:
    print(message)
    log_lines.append(message)
    if log_lines.size() > 12:
        log_lines.pop_front()
    last_log = "\n".join(log_lines)


func _on_connected(connected: bool) -> void:
    backend_connected = connected
    _log("TCP %s:%d %s" % [
        Backend.host,
        Backend.tcp_port,
        "conectado" if connected else "desconectado",
    ])


func _on_backend_error(message: String) -> void:
    _log("Backend: " + message)


func _on_backend_note_on(event: Dictionary) -> void:
    var receipt := Time.get_ticks_msec()
    var receipt_unix := Time.get_unix_time_from_system() * 1000.0
    var start := _handle_note_on(event, receipt, current_requested_duration, receipt_unix)
    if start.is_empty():
        _log("Acción no disponible para la nota recibida")


func _on_backend_note_off(event: Dictionary) -> void:
    var receipt := Time.get_ticks_msec()
    var receipt_unix := Time.get_unix_time_from_system() * 1000.0
    var row := _handle_note_off(event, receipt, receipt_unix)
    if not row.is_empty():
        rows.append(row)
        rows_by_id[int(row.get("note_id", -1))] = row
        current_row = row


func _handle_note_on(event: Dictionary, receipt_ms: int, requested_duration: float = -1.0, receipt_unix_ms: float = 0.0) -> Dictionary:
    var note_id := int(event.get("note_id", -1))
    var midi := int(event.get("midi", 0))
    var name := str(event.get("name", _note_name(midi)))
    var server_on_t := float(event.get("t", 0.0))
    var interval := _local_interval(midi)
    if not bool(interval.get("in_scale", false)):
        _log("%s fuera de la escala %s" % [name, scale_id])
        return {}
    var degree := int(interval.get("degree", 0))
    var action_id: String = str(ACTIONS[posmod(degree, ACTIONS.size())])
    var start: Dictionary = player.trigger_action(action_id, event, int(receipt_ms))
    if start.is_empty():
        _log("%s → %s no disponible (¿en el suelo?) pos=%s vel=%s floor=%s jump=%s/%s" % [
            name, action_id, str(player.position), str(player.velocity),
            str(player.is_on_floor()), str(player.jump_active), str(player.jump_held)
        ])
        return {}
    pending[note_id] = {
        "note_id": note_id,
        "midi": midi,
        "name": name,
        "degree": degree,
        "action": action_id,
        "note_on_receipt_ms": int(receipt_ms),
        "requested_duration_ms": int(requested_duration),
        "server_on_t": server_on_t,
        "receipt_unix_ms": float(receipt_unix_ms),
    }
    last_note = {"note": name, "midi": midi, "degree": degree, "action": action_id}
    _log("%s · grado %d → %s" % [name, degree, action_id])
    return start


func _handle_note_off(event: Dictionary, receipt_ms: int, receipt_unix_ms: float = 0.0) -> Dictionary:
    var note_id := int(event.get("note_id", -1))
    var info: Dictionary = player.end_jump(note_id, int(receipt_ms))
    if info.is_empty():
        return {}
    var entry: Dictionary = pending.get(note_id, {})
    var server_on_t := float(entry.get("server_on_t", 0.0))
    var note_on_unix_ms := float(entry.get("receipt_unix_ms", 0.0))
    var server_off_t := float(event.get("t", 0.0))
    var event_hold_ms := 0
    if server_on_t > 0.0 and server_off_t > 0.0:
        event_hold_ms = int(round((server_off_t - server_on_t) * 1000.0))
    var delivery_on_ms := 0
    var delivery_off_ms := 0
    if note_on_unix_ms > 0.0 and server_on_t > 0.0:
        delivery_on_ms = int(round(note_on_unix_ms - server_on_t * 1000.0))
    if receipt_unix_ms > 0.0 and server_off_t > 0.0:
        delivery_off_ms = int(round(float(receipt_unix_ms) - server_off_t * 1000.0))
    var row := {
        "note_id": note_id,
        "midi": int(entry.get("midi", event.get("midi", 0))),
        "note": str(entry.get("name", event.get("name", ""))),
        "degree": int(entry.get("degree", 0)),
        "action": str(entry.get("action", "jump")),
        "note_on_receipt_ms": int(entry.get("note_on_receipt_ms", receipt_ms)),
        "action_start_ms": int(info.get("start_ms", receipt_ms)),
        "note_off_receipt_ms": int(receipt_ms),
        "hold_ms": int(info.get("hold_ms", 0)),
        "apex_px": float(info.get("height_px", 0.0)),
        "mode": str(info.get("mode", player_jump_mode)),
        "requested_duration_ms": int(entry.get("requested_duration_ms", 0)),
        "note_off_duration_ms": int(event.get("duration_ms", 0)),
        "event_hold_ms": event_hold_ms,
        "delivery_on_ms": delivery_on_ms,
        "delivery_off_ms": delivery_off_ms,
        "chain_ms": delivery_on_ms + (int(info.get("start_ms", receipt_ms)) - int(entry.get("note_on_receipt_ms", receipt_ms))),
        "status": "ok",
    }
    row["jump_total_ms"] = int(receipt_ms) - int(row["note_on_receipt_ms"])
    pending.erase(note_id)
    return row


func _local_interval(midi: int) -> Dictionary:
    var definition: Array = scales.get(scale_id, BUILTIN_SCALES["chromatic"])
    var semis := posmod(int(midi) - root_midi, 12)
    var octave := floori(float(int(midi) - root_midi) / 12.0)
    var index := definition.find(semis)
    if index >= 0:
        return {
            "degree": octave * definition.size() + index,
            "in_scale": true,
            "semitones": semis,
            "octave_offset": octave,
        }
    var best := int(definition[0])
    var best_distance := _cyclic_distance(semis, best)
    for value in definition:
        var candidate := int(value)
        var distance := _cyclic_distance(semis, candidate)
        if distance < best_distance:
            best = candidate
            best_distance = distance
    var nearest_index := definition.find(best)
    return {
        "degree": octave * definition.size() + nearest_index,
        "nearest_degree": octave * definition.size() + nearest_index,
        "in_scale": false,
        "semitones": semis,
        "octave_offset": octave,
    }


func _cyclic_distance(a: int, b: int) -> int:
    return mini(posmod(a - b, 12), posmod(b - a, 12))


func _note_name(midi: int) -> String:
    var pitch_class := ((int(midi) % 12) + 12) % 12
    return "%s%d" % [NOTE_STEPS[pitch_class], int(midi / 12) - 1]


func _load_scales() -> void:
    # El sandbox puede arrancar antes que el backend. Reintentar un poco
    # evita un error raro al inicio; si no hay backend, las escalas
    # incorporadas son suficientes y los eventos TCP seguirán funcionando.
    for attempt in range(3):
        var response = await Backend.scales()
        if bool(response.get("ok", false)):
            for scale in response.get("scales", []):
                var id := str(scale.get("id", ""))
                var semitones: Array = []
                for value in scale.get("semitones", []):
                    semitones.append(int(value))
                if not semitones.is_empty():
                    scales[id] = semitones
            _log("Escalas cargadas: %d" % scales.size())
            return
        if attempt < 2:
            await get_tree().create_timer(0.4).timeout
    _log("Sin /api/scales; usando escalas incorporadas. Los eventos TCP seguirán funcionando cuando el backend esté disponible.")


func _run_headless_test() -> void:
    print("=== GuitarScope Godot sandbox · headless ===")
    print("backend=%s durations=%s count=%d mode=%s jump=%s" % [
        str(backend_matrix),
        _array_to_string(test_durations),
        test_count,
        mode,
        player_jump_mode,
    ])

    if backend_matrix:
        if not await Backend.wait_connected(5.0):
            print("No se pudo conectar al TCP en 5 s.")
            get_tree().quit(2)
            return
        var health = await Backend.health()
        if not bool(health.get("ok", false)):
            print("Health falló: %s" % str(health))
            get_tree().quit(2)
            return
        if str(health.get("source", "")) != "simulate":
            print("Advertencia: el backend no está en modo simulate (%s)." % str(health.get("source", "")))
    if backend_matrix or not (scale_id == "chromatic" and root_midi == 60):
        await _load_scales()

    for duration in test_durations:
        for _index in range(test_count):
            var row := {}
            if backend_matrix:
                row = await _run_backend_case(float(duration))
            else:
                row = await _run_direct_case(float(duration))
            _print_row(float(duration), row)
            if backend_matrix:
                await get_tree().create_timer(0.8).timeout

    _print_summary()
    if output_csv != "":
        _write_csv(output_csv)
    get_tree().quit(0)


func _run_direct_case(duration: float) -> Dictionary:
    await _reset_player()
    var note_id := next_note_id
    next_note_id += 1
    var note_on := {
        "type": "note_on",
        "note_id": note_id,
        "midi": 60,
        "name": _note_name(60),
        "velocity": 0.8,
        "confidence": 0.9,
        "reason": "onset",
    }
    var receipt := Time.get_ticks_msec()
    var start := _handle_note_on(note_on, receipt, duration)
    if start.is_empty():
        return {"status": "no_jump", "duration_ms": int(duration)}

    # Simula el note_off del tracker: fin de la nota + hold (~120 ms).
    await get_tree().create_timer(duration / 1000.0 + 0.15).timeout
    var off_receipt := Time.get_ticks_msec()
    var row := _handle_note_off({
        "type": "note_off",
        "note_id": note_id,
        "midi": 60,
        "name": _note_name(60),
        "duration_ms": int(round(duration + 120.0)),
    }, off_receipt)
    if row.is_empty():
        return {"status": "no_end", "duration_ms": int(duration), "note_on_receipt_ms": receipt}
    rows.append(row)
    rows_by_id[int(row.get("note_id", -1))] = row
    current_row = row
    return row


func _run_backend_case(duration: float) -> Dictionary:
    await _reset_player()
    var before := rows.size()
    current_requested_duration = duration
    var response = await Backend.send_note(60, 0.8, duration / 1000.0)
    if not bool(response.get("ok", false)):
        return {
            "status": "backend_error",
            "duration_ms": int(duration),
            "response": str(response),
        }

    var deadline := Time.get_ticks_msec() + 5000
    while Time.get_ticks_msec() < deadline:
        await get_tree().create_timer(0.02).timeout
        if rows.size() > before:
            var row: Dictionary = rows[before]
            if int(row.get("note_id", -1)) > 0:
                return row
    return {"status": "timeout", "duration_ms": int(duration), "rows_after": rows.size() - before}


func _print_row(duration: float, row: Dictionary) -> void:
    if row.is_empty():
        print("dur=%4d ms | sin datos" % int(duration))
        return
    var status := str(row.get("status", "ok"))
    if status != "ok":
        print("dur=%4d ms | status=%s %s" % [int(duration), status, str(row.get("response", row.get("rows_after", "")))])
        return
    var on_ms := int(row.get("note_on_receipt_ms", 0))
    var action_ms := int(row.get("action_start_ms", 0))
    var event_hold := int(row.get("event_hold_ms", 0))
    var delivery_on := int(row.get("delivery_on_ms", 0))
    var delivery_off := int(row.get("delivery_off_ms", 0))
    var chain_ms := int(row.get("chain_ms", 0))
    var ev_text := str(event_hold) if event_hold > 0 else "-"
    var del_on_text := str(delivery_on) if delivery_on > 0 else "-"
    var del_off_text := str(delivery_off) if delivery_off > 0 else "-"
    print(
        "dur=%4d ms | %s %s grado=%2d | on→acción %6.1f ms | cadena %4d ms | hold %6.1f ms | apex %6.1f px | total %6.1f ms | note_off_dur %d | ev_hold %s | del_on %s | del_off %s" % [
            int(duration),
            str(row.get("note", "?")),
            str(row.get("action", "?")),
            int(row.get("degree", 0)),
            float(action_ms - on_ms),
            chain_ms,
            float(row.get("hold_ms", 0)),
            float(row.get("apex_px", 0.0)),
            float(row.get("jump_total_ms", 0)),
            int(row.get("note_off_duration_ms", 0)),
            ev_text,
            del_on_text,
            del_off_text,
        ]
    )


func _print_summary() -> void:
    print("\nResumen (mediana de casos ok):")
    print("dur  n |   hold_ms |  apex_px | on→acción | cadena |   total")
    for duration in test_durations:
        var selected := []
        for row in rows:
            if int(row.get("requested_duration_ms", -1)) == int(duration) and str(row.get("status", "")) == "ok":
                selected.append(row)
        if selected.is_empty():
            continue
        var holds := []
        var apexes := []
        var latencies := []
        var chains := []
        var totals := []
        for row in selected:
            holds.append(float(row.get("hold_ms", 0)))
            apexes.append(float(row.get("apex_px", 0.0)))
            latencies.append(float(row.get("action_start_ms", 0)) - float(row.get("note_on_receipt_ms", 0)))
            chains.append(float(row.get("chain_ms", 0)))
            totals.append(float(row.get("jump_total_ms", 0)))
        print("%4d %2d | %8.1f | %9.1f | %10.1f | %6.1f | %7.1f" % [
            int(duration),
            selected.size(),
            _median(holds),
            _median(apexes),
            _median(latencies),
            _median(chains),
            _median(totals),
        ])


func _median(values: Array) -> float:
    if values.is_empty():
        return 0.0
    var copy := values.duplicate()
    copy.sort()
    var middle := int(copy.size() / 2.0)
    if copy.size() % 2 == 1:
        return float(copy[middle])
    return (float(copy[middle - 1]) + float(copy[middle])) / 2.0


func _array_to_string(values: Array) -> String:
    var parts := []
    for value in values:
        parts.append(str(value))
    return ",".join(parts)


func _write_csv(path: String) -> void:
    var file := FileAccess.open(path, FileAccess.WRITE)
    if file == null:
        print("No se pudo escribir CSV: " + path)
        return
    file.store_line("duration_ms,note_id,action,degree,note,on_ms,action_ms,off_ms,hold_ms,apex_px,total_ms,event_hold_ms,delivery_on_ms,delivery_off_ms,chain_ms,note_off_duration_ms,status")
    for row in rows:
        file.store_line(",".join([
            str(int(row.get("requested_duration_ms", 0))),
            str(int(row.get("note_id", 0))),
            str(row.get("action", "")),
            str(int(row.get("degree", 0))),
            str(row.get("note", "")),
            str(int(row.get("note_on_receipt_ms", 0))),
            str(int(row.get("action_start_ms", 0))),
            str(int(row.get("note_off_receipt_ms", 0))),
            str(int(row.get("hold_ms", 0))),
            str(float(row.get("apex_px", 0.0))),
            str(int(row.get("jump_total_ms", 0))),
            str(int(row.get("event_hold_ms", 0))),
            str(int(row.get("delivery_on_ms", 0))),
            str(int(row.get("delivery_off_ms", 0))),
            str(int(row.get("chain_ms", 0))),
            str(int(row.get("note_off_duration_ms", 0))),
            str(row.get("status", "")),
        ]))
    file.close()
    print("CSV escrito: " + path)


func _reset_player() -> void:
    player.reset()
    player.jump_mode = player_jump_mode
    # Dar un frame para que el estado de "en el suelo" no quede pegado del
    # reset; si no, se podría lanzar una nota antes de que el jugador caiga.
    await get_tree().create_timer(0.15).timeout
    var elapsed := 0.0
    while not player.is_on_floor() and elapsed < 2.0:
        await get_tree().process_frame
        elapsed += get_process_delta_time()
    await get_tree().create_timer(0.05).timeout


func _start_interactive() -> void:
    await _load_scales()
    await _refresh_devices(3)


func _toggle_guitar_panel() -> void:
    if guitar_panel == null:
        return
    guitar_panel.visible = not guitar_panel.visible
    guitar_button.text = "Cerrar guitarra" if guitar_panel.visible else "Guitarra (live)"
    if guitar_panel.visible:
        _refresh_devices(3)
        _refresh_guitar_status()


func _build_guitar_panel() -> void:
    var canvas := CanvasLayer.new()
    add_child(canvas)
    var root := Control.new()
    root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
    root.mouse_filter = Control.MOUSE_FILTER_PASS
    canvas.add_child(root)

    guitar_panel = PanelContainer.new()
    guitar_panel.position = Vector2(680, 220)
    guitar_panel.custom_minimum_size = Vector2(430, 0)
    guitar_panel.visible = false
    root.add_child(guitar_panel)

    var box := VBoxContainer.new()
    box.add_theme_constant_override("separation", 6)
    guitar_panel.add_child(box)

    var title := Label.new()
    title.text = "Guitarra / entrada real"
    title.add_theme_font_size_override("font_size", 20)
    box.add_child(title)

    box.add_child(_panel_label("Dispositivo de entrada", 16))
    device_option = OptionButton.new()
    device_option.custom_minimum_size = Vector2(0, 32)
    box.add_child(device_option)

    box.add_child(_panel_label("Preset de entrada", 16))
    preset_option = OptionButton.new()
    preset_option.add_item("Line-in", 0)
    preset_option.add_item("Instrumento USB", 1)
    preset_option.add_item("Manual", 2)
    preset_option.select(1)
    box.add_child(preset_option)

    mix_check = CheckButton.new()
    mix_check.text = "Mezclar canales"
    mix_check.button_pressed = true
    box.add_child(mix_check)

    var refresh_btn := Button.new()
    refresh_btn.text = "Actualizar dispositivos"
    refresh_btn.pressed.connect(_refresh_devices_pressed)
    box.add_child(refresh_btn)

    var calib_btn := Button.new()
    calib_btn.text = "Calibrar"
    calib_btn.pressed.connect(_calibrate)
    box.add_child(calib_btn)

    var start_btn := Button.new()
    start_btn.text = "Iniciar guitarra"
    start_btn.pressed.connect(_start_guitar)
    box.add_child(start_btn)

    var stop_btn := Button.new()
    stop_btn.text = "Detener"
    stop_btn.pressed.connect(_stop_guitar)
    box.add_child(stop_btn)

    guitar_status_label = Label.new()
    guitar_status_label.text = "Sin configurar."
    guitar_status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    box.add_child(guitar_status_label)

    var hint := Label.new()
    hint.text = "El detector sigue en Python. Requiere el backend en ejecución y el dispositivo de audio."
    hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
    box.add_child(hint)


func _refresh_devices_pressed() -> void:
    _refresh_devices(1)


func _refresh_devices(attempts: int = 1) -> void:
    if guitar_busy:
        return
    guitar_busy = true
    var response = await Backend.devices()
    guitar_busy = false
    if not bool(response.get("ok", false)):
        if attempts > 1:
            await get_tree().create_timer(0.4).timeout
            _refresh_devices(attempts - 1)
            return
        _set_guitar_status("No se pudieron listar dispositivos: " + _error_text(response))
        return
    devices = response.get("devices", [])
    if device_option != null:
        device_option.clear()
        for device in devices:
            var index := int(device.get("index", -1))
            device_option.add_item("%d · %s" % [index, str(device.get("name", "?"))], index)
        var preferred := int(response.get("default_input", -1))
        for device in devices:
            var name := str(device.get("name", "")).to_upper()
            if "ME-25" in name or "ME25" in name:
                preferred = int(device.get("index", -1))
                break
        var selected := 0
        for i in device_option.item_count:
            if int(device_option.get_item_id(i)) == preferred:
                selected = i
                break
        if device_option.item_count > 0:
            device_option.select(selected)
    _set_guitar_status("%d dispositivos de entrada. Selecciona el ME-25 (0) y pulsa Iniciar guitarra." % devices.size())
    if device_option != null and device_option.item_count > 0:
        _log("Dispositivo seleccionado: %s" % device_option.get_item_text(device_option.get_selected_id()))
    _log("Dispositivos de entrada: %d" % devices.size())


func _selected_device() -> int:
    if device_option == null or device_option.item_count == 0:
        return -1
    return int(device_option.get_selected_id())


func _selected_preset() -> String:
    if preset_option == null or preset_option.item_count == 0:
        return "instrument_usb"
    match int(preset_option.get_selected_id()):
        0:
            return "line_in"
        1:
            return "instrument_usb"
        _:
            return "manual"


func _device_samplerate(device_index: int) -> int:
    for device in devices:
        if int(device.get("index", -1)) == device_index:
            return int(device.get("default_samplerate", 48000))
    return 48000


func _start_guitar() -> void:
    if guitar_busy:
        return
    var device := _selected_device()
    if device < 0:
        _set_guitar_status("Selecciona un dispositivo de entrada.")
        return
    var preset := _selected_preset()
    var samplerate := _device_samplerate(device)
    var mix := mix_check != null and mix_check.button_pressed
    var result = await _start_guitar_with(device, preset, samplerate, mix)
    if bool(result.get("ok", false)):
        _refresh_guitar_status()
    else:
        _set_guitar_status("No se pudo iniciar: " + _error_text(result))


func _start_guitar_with(device: int, preset: String, samplerate: int, mix_channels: bool) -> Dictionary:
    if device < 0:
        return {"ok": false, "error": "dispositivo inválido"}
    guitar_busy = true
    await Backend.stop_engine()
    var config := {
        "source": "audio",
        "input": {
            "device": device,
            "preset": preset,
            "samplerate": samplerate,
            "mix_channels": mix_channels,
        },
    }
    var configured = await Backend.apply_config(config)
    if not bool(configured.get("ok", false)):
        guitar_busy = false
        return configured
    var started = await Backend.start_engine()
    guitar_busy = false
    if not bool(started.get("ok", false)):
        return started
    mode = "live"
    _log("Guitarra activa: device=%d preset=%s sr=%d mix=%s" % [
        device, preset, samplerate, str(mix_channels)
    ])
    return {
        "ok": true,
        "device": device,
        "preset": preset,
        "samplerate": samplerate,
        "mix_channels": mix_channels,
    }


func _stop_guitar() -> void:
    if guitar_busy:
        return
    guitar_busy = true
    var result = await Backend.stop_engine()
    guitar_busy = false
    if bool(result.get("ok", false)):
        _log("Guitarra detenida.")
        _refresh_guitar_status()
    else:
        _set_guitar_status("No se pudo detener: " + _error_text(result))


func _calibrate() -> void:
    if guitar_busy:
        return
    guitar_busy = true
    var result = await Backend.calibrate()
    guitar_busy = false
    if bool(result.get("ok", false)):
        var noise = result.get("noise_floor", "?")
        var gate = result.get("gate", "?")
        var rms = result.get("rms", "?")
        _set_guitar_status("Calibrado: noise_floor=%s · gate=%s · rms=%s." % [noise, gate, rms])
        _log("Calibración: noise_floor=%s gate=%s rms=%s" % [noise, gate, rms])
    else:
        _set_guitar_status("No se pudo calibrar: " + _error_text(result))


func _refresh_guitar_status() -> void:
    if guitar_status_label == null:
        return
    var response = await Backend.health()
    if not bool(response.get("ok", false)):
        _set_guitar_status("Backend no disponible: " + _error_text(response))
        return
    var source := str(response.get("source", "?"))
    var running := str(response.get("running", false))
    var device_index := int(response.get("device_index", -1))
    var device_name := str(response.get("device", ""))
    if device_name == "" and device_index >= 0:
        for device in devices:
            if int(device.get("index", -1)) == device_index:
                device_name = str(device.get("name", ""))
                break
    var device_label := "%d · %s" % [device_index, device_name] if device_index >= 0 else device_name
    var samplerate := int(response.get("samplerate", 0))
    var error := str(response.get("error", ""))
    var tcp_error := str(response.get("tcp_error", ""))
    var text := "source=%s · device=%s · sr=%d · running=%s" % [
        source, device_label, samplerate, running
    ]
    if error != "":
        text += " · error=" + error
    if tcp_error != "":
        text += " · tcp_error=" + tcp_error
    _set_guitar_status(text)


func _set_guitar_status(text: String) -> void:
    if guitar_status_label != null:
        guitar_status_label.text = text


func _error_text(response: Dictionary) -> String:
    var text := str(response.get("error", "respuesta no válida"))
    var code := int(response.get("http_code", 0))
    if code > 0:
        text += " (HTTP %d)" % code
    return text


func _run_guitar_test() -> void:
    print("=== Guitar test: dispositivo de audio ===")
    Backend.start()
    if not await Backend.wait_connected(5.0):
        print("No se pudo conectar por TCP; ¿el backend está en ejecución?")
        get_tree().quit(2)
        return
    var devices_response = await Backend.devices()
    if not bool(devices_response.get("ok", false)):
        print("No se pudieron listar dispositivos: %s" % _error_text(devices_response))
        get_tree().quit(2)
        return
    var device_list = devices_response.get("devices", [])
    print("Dispositivos de entrada: %d" % device_list.size())
    for device in device_list:
        print("  %s" % str(device))

    var device := guitar_device
    var preset := guitar_preset if guitar_preset in ["line_in", "instrument_usb", "manual"] else "instrument_usb"
    var samplerate := guitar_samplerate
    if device < 0:
        for item in device_list:
            var name := str(item.get("name", "")).to_upper()
            if "ME-25" in name or "ME25" in name:
                device = int(item.get("index", -1))
                samplerate = int(item.get("default_samplerate", 44100))
                break
    if device < 0:
        device = int(devices_response.get("default_input", -1))
    if device >= 0 and samplerate <= 0:
        for item in device_list:
            if int(item.get("index", -1)) == device:
                samplerate = int(item.get("default_samplerate", 44100))
                break
    if device < 0:
        print("No hay dispositivos de entrada disponibles.")
        get_tree().quit(2)
        return
    if samplerate <= 0:
        samplerate = 44100
    print("Usando device=%d preset=%s samplerate=%d mix=%s" % [device, preset, samplerate, str(guitar_mix)])

    var ok := false
    var result = await _start_guitar_with(device, preset, samplerate, guitar_mix)
    print("Start result: %s" % str(result))
    if bool(result.get("ok", false)):
        await get_tree().create_timer(2.0).timeout
        var calibration = await Backend.calibrate()
        print("Calibrate: ok=%s noise_floor=%s gate=%s rms=%s calibrated=%s" % [
            bool(calibration.get("ok", false)),
            calibration.get("noise_floor", "?"),
            calibration.get("gate", "?"),
            calibration.get("rms", "?"),
            bool(calibration.get("state", {}).get("calibrated", false)),
        ])
        if not bool(calibration.get("ok", false)):
            print("Calibrate error: %s" % _error_text(calibration))
        var rms = float(calibration.get("rms", 0.0))
        if rms < 1e-5:
            print("AVISO: la entrada está en silencio (rms=%s). Revisa que el ME-25 esté encendido, con el instrumento conectado y sin mute." % str(rms))
        var health = await Backend.health()
        print("Health: ok=%s source=%s running=%s device_index=%s samplerate=%s error=%s tcp_error=%s" % [
            bool(health.get("ok", false)),
            health.get("source", "?"),
            health.get("running", false),
            health.get("device_index", "?"),
            health.get("samplerate", "?"),
            health.get("error", ""),
            health.get("tcp_error", ""),
        ])
        var stopped = await Backend.stop_engine()
        print("Stop: ok=%s" % bool(stopped.get("ok", false)))
        ok = bool(result.get("ok", false)) and bool(calibration.get("ok", false)) and bool(health.get("ok", false)) and bool(stopped.get("ok", false))
    get_tree().quit(0 if ok else 1)


func _unhandled_input(event: InputEvent) -> void:
    if not (event is InputEventKey) or not event.pressed or event.echo:
        return
    match event.keycode:
        KEY_1:
            duration_ms = 50.0
        KEY_2:
            duration_ms = 120.0
        KEY_3:
            duration_ms = 350.0
        KEY_4:
            duration_ms = 700.0
        KEY_R:
            _reset_player()
        KEY_M:
            mode = _next_mode(mode)
            _log("Modo: " + mode)
        KEY_SPACE:
            if mode == "live":
                _log("Modo live: toca el instrumento.")
            elif mode == "direct":
                _inject_direct_note(60)
            else:
                _send_test_note(60)
        KEY_A:
            if mode == "direct":
                player.move_left()
            elif mode != "live":
                _send_test_note(60)
        KEY_S:
            if mode == "direct":
                player.move_right()
            elif mode != "live":
                _send_test_note(61)
        KEY_D:
            if mode == "direct":
                player.dash()
            elif mode != "live":
                _send_test_note(62)
        KEY_F:
            if mode == "direct":
                player.double_jump()
            elif mode != "live":
                _send_test_note(63)
        KEY_G:
            if mode == "direct":
                player.move_right()
            elif mode != "live":
                _send_test_note(64)
        KEY_J:
            player.double_jump()
        KEY_K:
            player.dash()
        _:
            return
    get_viewport().set_input_as_handled()


func _next_mode(current: String) -> String:
    match current:
        "simulate":
            return "direct"
        "direct":
            return "live"
        _:
            return "simulate"


func _send_test_note(midi: int) -> void:
    if mode == "live":
        return
    current_requested_duration = duration_ms
    _send_note_async(midi)


func _send_note_async(midi: int) -> void:
    var response = await Backend.send_note(midi, 0.8, duration_ms / 1000.0)
    if not bool(response.get("ok", false)):
        _log("Error /api/simulate: " + str(response.get("error", response)))


func _inject_direct_note(midi: int) -> void:
    _reset_player()
    var note_id := next_note_id
    next_note_id += 1
    var receipt := Time.get_ticks_msec()
    var start := _handle_note_on({
        "type": "note_on",
        "note_id": note_id,
        "midi": midi,
        "name": _note_name(midi),
        "velocity": 0.8,
        "confidence": 0.9,
    }, receipt, duration_ms)
    if start.is_empty():
        return
    await get_tree().create_timer(duration_ms / 1000.0 + 0.15).timeout
    var row := _handle_note_off({
        "type": "note_off",
        "note_id": note_id,
        "midi": midi,
        "name": _note_name(midi),
        "duration_ms": int(round(duration_ms + 120.0)),
    }, Time.get_ticks_msec())
    if not row.is_empty():
        rows.append(row)
        current_row = row