extends CharacterBody2D

## Jugador mínimo del sandbox. Implementa el salto por duración (target height
## crece de min a max mientras se sostiene la nota) y los comandos del PoC:
## dash, doble salto e izquierda/derecha con paso breve.

signal jump_started(info: Dictionary)
signal jump_ended(info: Dictionary)
signal dashed(info: Dictionary)
signal moved(direction: String, distance: float)

@export var gravity: float = 1200.0
@export var fixed_height: float = 152.0
@export var min_height: float = 40.0
@export var max_height: float = 180.0
@export var full_hold: float = 0.45
@export var step_time: float = 0.09
@export var step_speed: float = 300.0
@export var dash_time: float = 0.18
@export var dash_speed: float = 760.0
@export var dash_cooldown: float = 0.65
@export var double_jump_height: float = 120.0

var jump_mode := "duration"
var jump_active := false
var jump_held := false
var jump_start_y := 0.0
var jump_apex_y := 0.0
var jump_started_at_ms := 0
var jump_note_id := 0
var step_timer := 0.0
var step_direction := 0
var dash_timer := 0.0
var dash_cooldown_timer := 0.0
var dash_direction := 1
var can_double_jump := true
var last_direction := 1
var won := false
var last_jump_info := {}
var last_action := ""

func _ready() -> void:
	motion_mode = CharacterBody2D.MOTION_MODE_GROUNDED
	up_direction = Vector2.UP
	floor_snap_length = 8.0
	collision_layer = 2
	collision_mask = 1

	var shape := get_node_or_null("CollisionShape2D") as CollisionShape2D
	if shape == null:
		shape = CollisionShape2D.new()
		shape.name = "CollisionShape2D"
		var rect := RectangleShape2D.new()
		rect.size = Vector2(30, 40)
		shape.shape = rect
		add_child(shape)

	var visual := get_node_or_null("Visual") as Polygon2D
	if visual == null:
		visual = Polygon2D.new()
		visual.name = "Visual"
		visual.polygon = PackedVector2Array([
			Vector2(-15, -20), Vector2(15, -20), Vector2(15, 20), Vector2(-15, 20)
		])
		visual.color = Color("#6ee7b7")
		add_child(visual)

func _physics_process(delta: float) -> void:
	if won:
		velocity.x = move_toward(velocity.x, 0.0, 900.0 * delta)
		velocity.y += gravity * delta
		move_and_slide()
		return

	if jump_active and jump_held:
		_update_jump()
	else:
		velocity.y += gravity * delta

	if step_timer > 0.0:
		step_timer -= delta
		velocity.x = float(step_direction) * step_speed
		if step_timer <= 0.0:
			step_timer = 0.0
			velocity.x = 0.0
	elif dash_timer > 0.0:
		dash_timer -= delta
		velocity.x = float(dash_direction) * dash_speed
		if dash_timer <= 0.0:
			dash_timer = 0.0
			velocity.x = 0.0
	else:
		velocity.x = move_toward(velocity.x, 0.0, 900.0 * delta)

	if dash_cooldown_timer > 0.0:
		dash_cooldown_timer = maxf(0.0, dash_cooldown_timer - delta)

	move_and_slide()

func _update_jump() -> void:
	var elapsed_ms := float(Time.get_ticks_msec() - jump_started_at_ms)
	var progress := clampf(elapsed_ms / maxf(1.0, full_hold * 1000.0), 0.0, 1.0)
	var target_height := lerpf(min_height, max_height, progress)
	var current_height := maxf(0.0, jump_start_y - position.y)
	if current_height < target_height:
		var remaining := target_height - current_height
		velocity.y = -sqrt(2.0 * gravity * maxf(0.0, remaining))
	elif velocity.y < 0.0:
		velocity.y = 0.0
	jump_apex_y = minf(jump_apex_y, position.y)

func start_jump(note_id_value: int, now_ms: int) -> Dictionary:
	if not is_on_floor():
		return {}
	if jump_mode == "fixed":
		velocity.y = -sqrt(2.0 * gravity * maxf(0.0, fixed_height))
		jump_active = false
		jump_held = false
		jump_note_id = 0
		jump_start_y = position.y
		jump_apex_y = position.y
		can_double_jump = true
	else:
		velocity.y = -sqrt(2.0 * gravity * maxf(0.0, min_height))
		jump_active = true
		jump_held = true
		jump_note_id = note_id_value
		jump_started_at_ms = now_ms
		jump_start_y = position.y
		jump_apex_y = position.y
		can_double_jump = true
	last_action = "jump"
	var info := {
		"action": "jump",
		"note_id": note_id_value,
		"start_ms": now_ms,
		"mode": jump_mode,
		"start_y": position.y,
	}
	jump_started.emit(info)
	return info

func end_jump(note_id_value: int, now_ms: int) -> Dictionary:
	if not jump_active or jump_note_id != note_id_value:
		return {}
	var hold_ms := now_ms - jump_started_at_ms
	var height_px := maxf(0.0, jump_start_y - jump_apex_y)
	var info := {
		"action": "jump",
		"note_id": note_id_value,
		"start_ms": jump_started_at_ms,
		"end_ms": now_ms,
		"hold_ms": hold_ms,
		"height_px": height_px,
		"mode": jump_mode,
	}
	jump_active = false
	jump_held = false
	jump_note_id = 0
	if velocity.y < 0.0:
		velocity.y = 0.0
	last_jump_info = info
	jump_ended.emit(info)
	return info

func dash() -> void:
	if dash_cooldown_timer > 0.0 or dash_timer > 0.0:
		return
	dash_direction = 1 if position.x < 550.0 else -1
	dash_timer = dash_time
	dash_cooldown_timer = dash_cooldown
	velocity.x = float(dash_direction) * dash_speed
	if is_on_floor():
		velocity.y = 0.0
	last_action = "dash"
	dashed.emit({"action": "dash", "direction": dash_direction})

func double_jump() -> void:
	if is_on_floor() or not can_double_jump:
		return
	jump_active = false
	jump_held = false
	jump_note_id = 0
	velocity.y = -sqrt(2.0 * gravity * maxf(0.0, double_jump_height))
	can_double_jump = false
	last_action = "double"

func _step(direction: int) -> void:
	step_direction = direction
	step_timer = step_time
	last_direction = direction
	last_action = "left" if direction < 0 else "right"
	moved.emit("left" if direction < 0 else "right", step_speed * step_time)

func move_left() -> void:
	_step(-1)

func move_right() -> void:
	_step(1)

func trigger_action(action_id: String, note_event: Dictionary = {}, now_ms: int = -1) -> Dictionary:
	var timestamp := now_ms if now_ms > 0 else Time.get_ticks_msec()
	match action_id:
		"jump":
			return start_jump(int(note_event.get("note_id", 0)), timestamp)
		"dash":
			dash()
		"double":
			double_jump()
		"left":
			move_left()
		"right":
			move_right()
	return {}

func reset() -> void:
	position = Vector2(120, 600)
	velocity = Vector2.ZERO
	jump_active = false
	jump_held = false
	jump_note_id = 0
	step_timer = 0.0
	dash_timer = 0.0
	dash_cooldown_timer = 0.0
	can_double_jump = true
	won = false
	last_jump_info = {}
	last_action = ""