// Branching dialogue as plain data: conditions, checks, stepping through, and the Godot loader.
// Conditions use the part of GDScript that Godot's Expression class also reads:
//   has_key and fear < 3        not met_guard or name == "Ada"
import { isObj, str } from './files.js';

export const END = 'END';
const WORD = /^[A-Za-z_]\w*$/, KEY = new Set(['and', 'or', 'not', 'true', 'false']);
export function parse(src) {
  const toks = []; let m; const re = /\s*(?:(-?\d+(?:\.\d+)?)|"((?:[^"\\]|\\.)*)"|([A-Za-z_]\w*)|(==|!=|<=|>=|<|>|\(|\)|!|&&|\|\|))/y;
  src = String(src); while (re.lastIndex < src.trimEnd().length) { const at = re.lastIndex; m = re.exec(src); if (!m) throw Error(`“${src.slice(at).trim().slice(0, 12)}” is not understood.`); toks.push(m[1] != null ? { v: +m[1] } : m[2] != null ? { v: m[2].replace(/\\(.)/g, '$1') } : m[3] ? { w: m[3] } : { o: { '&&': 'and', '||': 'or', '!': 'not' }[m[4]] || m[4] }); }
  toks.forEach(t => { if (KEY.has(t.w)) { if (t.w === 'true' || t.w === 'false') t.v = t.w === 'true'; else t.o = t.w; delete t.w; } });
  let i = 0; const op = (...o) => i < toks.length && o.includes(toks[i].o) ? toks[i++].o : null;
  const or = () => { let a = and(); while (op('or')) a = { op: 'or', a, b: and() }; return a; }, and = () => { let a = not(); while (op('and')) a = { op: 'and', a, b: not() }; return a; }, not = () => op('not') ? { op: 'not', a: not() } : cmp();
  const cmp = () => { const a = atom(), o = op('==', '!=', '<=', '>=', '<', '>'); return o ? { op: o, a, b: atom() } : a; };
  const atom = () => { if (op('(')) { const a = or(); if (!op(')')) throw Error('A closing bracket is missing.'); return a; } const t = toks[i++]; if (!t || t.o) throw Error('A name or value is missing.'); return t.w ? { name: t.w } : { value: t.v }; };
  if (!toks.length) throw Error('It is empty.'); const t = or(); if (i < toks.length) throw Error('There is something extra at the end. Use “and” or “or” between parts.'); return t;
}
export function run(t, vars) {
  if ('value' in t) return t.value; if ('name' in t) return t.name in vars ? vars[t.name] : null;
  const a = run(t.a, vars); if (t.op === 'not') return !a; if (t.op === 'and') return !!a && !!run(t.b, vars); if (t.op === 'or') return !!a || !!run(t.b, vars);
  const b = run(t.b, vars); switch (t.op) { case '==': return a === b; case '!=': return a !== b; case '<': return a < b; case '>': return a > b; case '<=': return a <= b; default: return a >= b; }
}
export const test = (src, vars) => !src || !!run(parse(src), vars);
export const names = t => 'name' in t ? [t.name] : 'value' in t ? [] : [...names(t.a), ...(t.b ? names(t.b) : [])];

// "fear += 1, has_key = true" <-> [{var, op, value}]
export function parseSet(text) {
  return String(text).split(/[,;\n]/).map(s => s.trim()).filter(Boolean).map(s => { const m = /^([A-Za-z_]\w*)\s*(\+=|-=|=)\s*(.+)$/.exec(s); if (!m) throw Error(`“${s}” should look like fear += 1 or has_key = true.`); const p = parse(m[3]); if (!('value' in p)) throw Error(`“${m[3]}” should be a number, true, false or "text".`); if (m[2] !== '=' && typeof p.value !== 'number') throw Error(`${m[1]} ${m[2]} needs a number.`); return { var: m[1], op: m[2], value: p.value }; });
}
export const showSet = s => (Array.isArray(s) ? s : []).filter(isObj).map(x => `${x.var} ${x.op || '='} ${JSON.stringify(x.value)}`).join(', ');
export function apply(set, vars) { const v = { ...vars }; for (const x of Array.isArray(set) ? set : []) if (isObj(x)) v[x.var] = x.op === '+=' ? (+v[x.var] || 0) + x.value : x.op === '-=' ? (+v[x.var] || 0) - x.value : x.value; return v; }

export const shape = d => !isObj(d) ? 'It should contain one conversation, inside { and }.' : !Array.isArray(d.nodes) ? 'It has no list of “nodes”, so it is not a conversation this editor made.' : d.nodes.some(n => !isObj(n) || typeof n.id !== 'string' || !n.id) ? 'Every node needs a text “id”.' : d.nodes.some(n => (n.choices != null && !(Array.isArray(n.choices) && n.choices.every(isObj))) || (n.branches != null && !(Array.isArray(n.branches) && n.branches.every(isObj)))) ? 'The choices of a node should be a list of groups.' : d.variables != null && !isObj(d.variables) ? '“variables” should be a group of names and values.' : null;
export const exits = n => [...(n.choices || []).map(c => ({ to: c.to, if: c.if, choice: c })), ...((n.choices || []).length ? [] : [...(n.branches || []).map(b => ({ to: b.to, if: b.if, branch: b })), { to: n.next, next: true }])];
// Problems a player would run into. level "bad" stops the conversation; "warn" is worth a look.
export function validate(d) {
  const out = [], add = (level, node, text) => out.push({ level, node, text }), by = new Map(), vars = new Set(Object.keys(d.variables || {})), used = new Set();
  for (const n of d.nodes) { if (by.has(n.id)) add('bad', n.id, `Two nodes are called “${n.id}”.`); else by.set(n.id, n); if (n.id === END) add('bad', n.id, 'END is a reserved name.'); }
  if (!d.nodes.length) { add('bad', null, 'There are no nodes yet.'); return out; } if (!by.has(d.start)) add('bad', null, d.start ? `The first node “${d.start}” does not exist.` : 'No first node is chosen.');
  const cond = (n, c, what) => { if (!c) return; try { for (const v of names(parse(c))) { used.add(v); if (!vars.has(v)) add('warn', n.id, `${what} uses “${v}”, which is not in the list of variables.`); } } catch (e) { add('bad', n.id, `${what} has a condition that can’t be read: ${e.message}`); } }, sets = (n, s) => { for (const x of Array.isArray(s) ? s : []) if (isObj(x)) { used.add(x.var); if (!vars.has(x.var)) add('warn', n.id, `It changes “${x.var}”, which is not in the list of variables.`); } };
  const into = new Map();
  for (const n of d.nodes) {
    if (!str(n.text).trim()) add('warn', n.id, 'It has no text.'); sets(n, n.set); const cs = n.choices || [];
    cs.forEach((c, i) => { cond(n, c.if, `Choice ${i + 1}`); sets(n, c.set); if (!str(c.text).trim()) add('warn', n.id, `Choice ${i + 1} has no text.`); }); (cs.length ? [] : n.branches || []).forEach((b, i) => { if (!b.if) add('warn', n.id, `Branch ${i + 1} has no condition, so nothing after it is used.`); cond(n, b.if, `Branch ${i + 1}`); });
    if (cs.length && cs.every(c => c.if)) add('warn', n.id, 'Every choice has a condition. If none is true, the player is stuck.');
    for (const e of exits(n)) { const l = e.choice ? `Choice “${str(e.choice.text).slice(0, 30)}”` : e.branch ? 'A branch' : 'It'; if (!e.to) add('bad', n.id, e.next ? 'Dead end: choose what comes next, or let the conversation end here.' : `${l} leads nowhere.`); else if (e.to !== END && !by.has(e.to)) add('bad', n.id, `${l} leads to “${e.to}”, which does not exist.`); else into.set(e.to, [...(into.get(e.to) || []), n.id]); }
  }
  const spread = (from, next) => { const seen = new Set(from), q = [...from]; while (q.length) for (const t of next(q.pop())) if (!seen.has(t)) { seen.add(t); q.push(t); } return seen; };
  if (by.has(d.start)) { const seen = spread([d.start], id => by.has(id) ? exits(by.get(id)).map(e => e.to).filter(t => by.has(t)) : []), ends = spread([END], id => into.get(id) || []); for (const n of by.values()) { if (!seen.has(n.id)) add('warn', n.id, 'Nothing leads here, so players never see it.'); else if (!ends.has(n.id) && exits(n).every(e => e.to)) add('warn', n.id, 'From here the conversation can never end.'); } }
  for (const v of vars) if (!used.has(v)) add('warn', null, `The variable “${v}” is never used.`); return out;
}
export const start = d => { const n = d.nodes.find(x => x.id === d.start); if (!n) throw Error('The first node does not exist.'); return { node: n, vars: apply(n.set, d.variables || {}) }; };
export const choices = s => (s.node.choices || []).map(c => { let on = false, err; try { on = test(c.if, s.vars); } catch (e) { err = e.message; } return { c, on, err }; });
// Follows a choice, or the branches and next node when there is none. Returns null at the end.
export function follow(d, s, c) {
  let vars = c ? apply(c.set, s.vars) : s.vars, to = c ? c.to : null; if (!c) { const b = (s.node.branches || []).find(x => test(x.if, vars)); to = b ? b.to : s.node.next; }
  if (to === END) return null; const n = d.nodes.find(x => x.id === to); if (!n) throw Error(to ? `“${to}” does not exist.` : 'This node leads nowhere.'); return { node: n, vars: apply(n.set, vars) };
}
// Places nodes in columns by their distance from the start.
export function layout(d) {
  const by = new Map(d.nodes.map(n => [n.id, n])), depth = new Map(), q = by.has(d.start) ? [d.start] : []; if (q.length) depth.set(d.start, 0);
  while (q.length) { const id = q.shift(); for (const e of exits(by.get(id))) if (by.has(e.to) && !depth.has(e.to)) { depth.set(e.to, depth.get(id) + 1); q.push(e.to); } }
  const max = Math.max(0, ...depth.values()), cols = []; for (const n of d.nodes) { const c = depth.has(n.id) ? depth.get(n.id) : max + 1; (cols[c] = cols[c] || []).push(n.id); } return cols.map(c => c || []);
}

export const example = () => ({ format: 'pocket-dialogue', version: 1, title: 'Example: the locked cellar', start: 'knock', variables: { fear: 0, has_key: false }, nodes: [
  { id: 'knock', speaker: 'Caretaker', text: 'You came back. Nobody comes back after dark.', choices: [{ text: 'What is behind the cellar door?', to: 'warning', set: [{ var: 'fear', op: '+=', value: 1 }] }, { text: 'I only want to warm up.', to: 'stove' }, { text: 'Leave.', to: END }] },
  { id: 'warning', speaker: 'Caretaker', text: 'It was knocking before the house was built. Do not knock back.', choices: [{ text: 'Knock back.', to: 'answer', set: [{ var: 'fear', op: '+=', value: 2 }] }, { text: 'Step away from the door.', to: 'stove' }] },
  { id: 'stove', speaker: '', text: 'The stove is cold. Under the ash lies a small iron key.', choices: [{ text: 'Take the key.', to: 'cellar', if: 'not has_key', set: [{ var: 'has_key', op: '=', value: true }] }, { text: 'Leave it, and leave the house.', to: END }] },
  { id: 'answer', speaker: '', text: 'Three knocks answer, from your side of the door.', branches: [{ if: 'fear >= 3', to: 'run' }], next: 'stove' },
  { id: 'cellar', speaker: 'Voice below', text: 'You brought the key. Good. Now turn off the light.', choices: [{ text: 'Turn off the light.', to: END }, { text: 'Run.', to: 'run' }] },
  { id: 'run', speaker: '', text: 'The front door is where you left it. The street is not.', next: END }] });

export const LOADER = `# Plays conversations made in POCKET OS Game Workspace. Written for Godot 4.
# NOT TESTED IN GODOT: it was generated on a phone, where Godot can't run. Try it on a small
# scene first and read any error in the Output panel.
#
#   var talk := PocketDialogue.new()
#   if talk.load_file("res://design/dialogue/example.json"):
#       show_line(talk.speaker(), talk.text(), talk.choices())
#   talk.choose(0)      # follow the first entry of talk.choices()
#   talk.advance()      # when choices() is empty
#   talk.finished       # true once the conversation is over
class_name PocketDialogue
extends RefCounted

var variables: Dictionary = {}
var finished := true
var _nodes: Dictionary = {}
var _node: Dictionary = {}


func load_file(path: String) -> bool:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		push_error("Could not open %s" % path)
		return false
	var data = JSON.parse_string(file.get_as_text())
	if typeof(data) != TYPE_DICTIONARY or not data.has("nodes"):
		push_error("%s is not a conversation" % path)
		return false
	_nodes.clear()
	for node in data["nodes"]:
		_nodes[node["id"]] = node
	variables = data.get("variables", {}).duplicate()
	finished = false
	_enter(data.get("start", ""))
	return not finished


func speaker() -> String:
	return str(_node.get("speaker", ""))


func text() -> String:
	return str(_node.get("text", ""))


# The choices the player may pick now. Pass a position in this list to choose().
func choices() -> Array:
	return _node.get("choices", []).filter(func(c): return check(str(c.get("if", ""))))


func choose(index: int) -> void:
	var open := choices()
	if index < 0 or index >= open.size():
		return
	_apply(open[index].get("set", []))
	_enter(str(open[index].get("to", "")))


func advance() -> void:
	if not _node.get("choices", []).is_empty():
		return
	for branch in _node.get("branches", []):
		if check(str(branch.get("if", ""))):
			_enter(str(branch.get("to", "")))
			return
	_enter(str(_node.get("next", "")))


func check(condition: String) -> bool:
	if condition.strip_edges().is_empty():
		return true
	var expression := Expression.new()
	if expression.parse(condition, PackedStringArray(variables.keys())) != OK:
		push_error("Condition not understood: %s" % condition)
		return false
	var result = expression.execute(variables.values(), null, false)
	return not expression.has_execute_failed() and bool(result)


func _enter(id: String) -> void:
	if id == "END" or not _nodes.has(id):
		if id != "END":
			push_error("The conversation leads to a missing node: '%s'" % id)
		_node = {}
		finished = true
		return
	_node = _nodes[id]
	_apply(_node.get("set", []))


func _apply(changes: Array) -> void:
	for change in changes:
		var name := str(change["var"])
		match str(change.get("op", "=")):
			"+=":
				variables[name] = variables.get(name, 0) + change["value"]
			"-=":
				variables[name] = variables.get(name, 0) - change["value"]
			_:
				variables[name] = change["value"]
`;
