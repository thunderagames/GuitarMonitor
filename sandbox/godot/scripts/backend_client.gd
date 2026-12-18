extends Node

## Cliente mínimo del backend GuitarScope.
##
## - TCP 8766 (configurable): JSON Lines, servidor -> cliente. Aquí llegan
##   los estados y los eventos note_on/note_off.
## - HTTP 8765 (configurable): /api/simulate para inyectar notas y
##   /api/health, /api/scales, /api/devices, /api/config, /api/start,
##   /api/stop y /api/calibrate para la guitarra real.
##
## El detector sigue en Python. Este cliente no reimplementa YIN/tracker.

signal note_on(event: Dictionary)
signal note_off(event: Dictionary)
signal state_message(message: Dictionary)
signal connected_changed(connected: bool)
signal error(message: String)

const DEFAULT_HOST := "127.0.0.1"
const DEFAULT_HTTP_PORT := 8765
const DEFAULT_TCP_PORT := 8766

var host := DEFAULT_HOST
var http_port := DEFAULT_HTTP_PORT
var tcp_port := DEFAULT_TCP_PORT

var tcp: StreamPeerTCP
var tcp_buffer := ""
var tcp_connected := false
var tcp_attempting := false
var tcp_retry_delay := 0.0
var tcp_error_log_at := 0

var http: HTTPRequest

func _ready() -> void:
	http = HTTPRequest.new()
	add_child(http)

func configure(p_host: String, p_http_port: int, p_tcp_port: int) -> void:
	host = p_host
	http_port = p_http_port
	tcp_port = p_tcp_port

func start() -> void:
	tcp = StreamPeerTCP.new()
	_connect_tcp()

func _process(delta: float) -> void:
	if tcp == null:
		return
	if tcp_connected:
		tcp.poll()
		match tcp.get_status():
			StreamPeerTCP.STATUS_CONNECTED:
				_read_tcp()
			StreamPeerTCP.STATUS_ERROR:
				_set_tcp_false("TCP cerrado o error de conexión")
		return
	if tcp_attempting:
		tcp.poll()
		match tcp.get_status():
			StreamPeerTCP.STATUS_CONNECTED:
				tcp_connected = true
				tcp_attempting = false
				tcp_buffer = ""
				connected_changed.emit(true)
			StreamPeerTCP.STATUS_ERROR:
				tcp_attempting = false
				_note_tcp_unavailable()
		return
	tcp_retry_delay += delta
	if tcp_retry_delay >= 0.5:
		tcp_retry_delay = 0.0
		_connect_tcp()

func _read_tcp() -> void:
	var available := tcp.get_available_bytes()
	if available > 0:
		var read := tcp.get_data(available)
		if read[0] == OK:
			tcp_buffer += read[1].get_string_from_utf8()
			_consume_buffer()

func _connect_tcp() -> void:
	if tcp != null:
		tcp.disconnect_from_host()
	tcp = StreamPeerTCP.new()
	var err := tcp.connect_to_host(host, tcp_port)
	if err == OK:
		tcp_attempting = true
		tcp_connected = false
		tcp_buffer = ""
	else:
		tcp_attempting = false
		_note_tcp_unavailable()

func _note_tcp_unavailable() -> void:
	var now := Time.get_ticks_msec()
	if now - tcp_error_log_at < 5000:
		return
	tcp_error_log_at = now
	error.emit("TCP no disponible en %s:%d; reintentando..." % [host, tcp_port])

func _set_tcp_false(reason: String) -> void:
	if tcp_connected:
		tcp_connected = false
		connected_changed.emit(false)
		error.emit("%s (TCP %s:%d)" % [reason, host, tcp_port])
	tcp_attempting = false
	tcp = StreamPeerTCP.new()
	tcp_retry_delay = 0.0

func _consume_buffer() -> void:
	while true:
		var idx := tcp_buffer.find("\n")
		if idx == -1:
			break
		var line := tcp_buffer.substr(0, idx)
		tcp_buffer = tcp_buffer.substr(idx + 1)
		line = line.strip_edges()
		if line.is_empty():
			continue
		var json := JSON.new()
		if json.parse(line) != OK or typeof(json.data) != TYPE_DICTIONARY:
			# Una línea incompleta o inválida no debe tirar el cliente.
			continue
		_handle_message(json.data)

func _handle_message(message: Dictionary) -> void:
	state_message.emit(message)
	for raw_event in message.get("events", []):
		if typeof(raw_event) != TYPE_DICTIONARY:
			continue
		match str(raw_event.get("type", "")):
			"note_on":
				note_on.emit(raw_event)
			"note_off":
				note_off.emit(raw_event)

## Hace una petición HTTP JSON y espera su respuesta. Es una coroutine.
func api_json(method: int, path: String, body: Dictionary = {}) -> Dictionary:
	var url := "http://%s:%d%s" % [host, http_port, path]
	var holder := {"done": false, "data": {"ok": false, "error": "timeout"}}

	var payload := ""
	if method != HTTPClient.METHOD_GET and not body.is_empty():
		payload = JSON.stringify(body)

	# Conexión one-shot con su propio holder.
	var callback := func(_result: int, response_code: int, _headers: PackedStringArray, response_body: PackedByteArray) -> void:
		# Si el backend no está disponible, el cuerpo puede estar vacío y
		# JSON.parse_string() imprimiría un error de sintaxis engañoso.
		if _result != OK or response_code == 0 or response_body.size() == 0:
			holder["data"] = {
				"ok": false,
				"error": "sin respuesta del backend",
				"http_code": response_code,
				"http_result": _result,
				"path": path,
			}
			holder["done"] = true
			return
		var json := JSON.new()
		var parsed_err := json.parse(response_body.get_string_from_utf8())
		if parsed_err != OK or typeof(json.data) != TYPE_DICTIONARY:
			holder["data"] = {
				"ok": false,
				"error": "respuesta no JSON",
				"http_code": response_code,
				"path": path,
				"raw": response_body.get_string_from_utf8().substr(0, 200),
			}
			holder["done"] = true
			return
		var parsed: Dictionary = json.data
		parsed["http_code"] = response_code
		parsed["http_result"] = _result
		holder["data"] = parsed
		holder["done"] = true
	http.request_completed.connect(callback, CONNECT_ONE_SHOT)

	var err := http.request(
		url,
		["Content-Type: application/json", "Accept: application/json"],
		method,
		payload
	)
	if err != OK:
		return {"ok": false, "error": error_string(err)}

	var elapsed := 0.0
	while not holder["done"] and elapsed < 2.0:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	if not holder["done"]:
		return {"ok": false, "error": "timeout HTTP"}
	return holder["data"]

func send_note(midi: int, velocity: float, duration: float) -> Dictionary:
	return await api_json(
		HTTPClient.METHOD_POST,
		"/api/simulate",
		{"midi": midi, "velocity": velocity, "duration": duration}
	)

func apply_config(updates: Dictionary) -> Dictionary:
	return await api_json(HTTPClient.METHOD_POST, "/api/config", updates)

func start_engine() -> Dictionary:
	return await api_json(HTTPClient.METHOD_POST, "/api/start")

func stop_engine() -> Dictionary:
	return await api_json(HTTPClient.METHOD_POST, "/api/stop")

func calibrate() -> Dictionary:
	return await api_json(HTTPClient.METHOD_POST, "/api/calibrate")

func devices() -> Dictionary:
	return await api_json(HTTPClient.METHOD_GET, "/api/devices")

func health() -> Dictionary:
	return await api_json(HTTPClient.METHOD_GET, "/api/health")

func scales() -> Dictionary:
	return await api_json(HTTPClient.METHOD_GET, "/api/scales")

func wait_connected(timeout_sec: float) -> bool:
	var elapsed := 0.0
	while not tcp_connected and elapsed < timeout_sec:
		await get_tree().process_frame
		elapsed += get_process_delta_time()
	return tcp_connected