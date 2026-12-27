"""Speak with Kokoro while setting the length, pitch and loudness of every sound.

The model predicts all three inside itself. `controllable` adds them as inputs
to the model as it is loaded (the file on disk is not changed, and no extra
package is needed: an ONNX file is a protobuf message, edited here directly).
With neutral inputs the edited model gives the same audio as the original.

    model = Control(model_path)
    audio = model.speak(tokens, style, plan)        # see delivery.Plan
"""
import numpy as np

SAMPLES_PER_STEP = 600          # 25 ms at 24 kHz: the unit of a sound's length
_PITCH_PER_STEP = 2             # pitch and loudness have two points per unit


def _varint(b, i):
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        if c < 128:
            return n, i
        shift += 7


def _fields(b):
    """(field number, value, whole field) for each field of a protobuf message."""
    i = 0
    while i < len(b):
        start = i
        key, i = _varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(b, i)
        else:
            if wire == 2:
                size, i = _varint(b, i)
            elif wire in (1, 5):
                size = 8 if wire == 1 else 4
            else:
                raise ValueError("not a model file")
            value = b[i:i + size]
            i += size
        yield num, value, b[start:i]


def _number(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def _message(num, payload):
    return _number(num << 3 | 2) + _number(len(payload)) + bytes(payload)


def _texts(num, values):
    return b"".join(_message(num, v.encode()) for v in values)


def _value_info(name, dims):
    shape = b"".join(_message(1, _message(2, d.encode())) for d in dims)
    tensor = _number(1 << 3) + _number(1) + _message(2, shape)         # 1 = float
    return _message(1, name.encode()) + _message(2, _message(1, tensor))


def _node(op, name, inputs, outputs):
    return _texts(1, inputs) + _texts(2, outputs) + _message(3, name.encode()) + _message(4, op.encode())


def _read_node(raw):
    body = next(v for num, v, _ in _fields(raw) if num == 1)
    node = {"in": [], "out": [], "name": "", "op": "", "raw": raw, "body": body}
    for num, value, _ in _fields(body):
        if num in (1, 2, 3, 4):
            text = bytes(value).decode()
            if num == 1:
                node["in"].append(text)
            elif num == 2:
                node["out"].append(text)
            elif num == 3:
                node["name"] = text
            else:
                node["op"] = text
    return node


def _renamed(node, outputs):
    """The same node, attributes and all, with other output names."""
    kept = b"".join(bytes(raw) for num, _, raw in _fields(node["body"]) if num != 2)
    return kept + _texts(2, outputs)


def controllable(model_bytes):
    """(edited model, its predicting part alone, names of the length, pitch and loudness outputs).
    Raises ValueError for a model this does not understand."""
    model = memoryview(model_bytes)
    graph = next((v for num, v, _ in _fields(model) if num == 7), None)
    if graph is None:
        raise ValueError("not a model file")
    nodes, rest = [], []
    for num, _, raw in _fields(graph):
        if num == 1:
            nodes.append(_read_node(raw))
        else:
            rest.append(bytes(raw))
    users = {}
    for node in nodes:
        for name in node["in"]:
            users.setdefault(name, []).append(node)

    def final(part):
        """The last step of the curve that starts in the layer called `part`."""
        node = next((n for n in nodes if part in n["name"]), None)
        while node is not None:
            after = users.get(node["out"][0], [])
            if len(after) != 1 or after[0]["name"].startswith("/decoder/"):
                return node
            node = after[0]
        raise ValueError(f"no {part} in this model")

    divide = next((n for n in nodes if n["op"] == "Div" and "speed" in n["in"]), None)
    if divide is None:
        raise ValueError("no length step in this model")
    lengths = next((n for n in users.get(divide["out"][0], []) if n["op"] == "Round"), None)
    clipped = users.get(lengths["out"][0], []) if lengths else []
    if not clipped or clipped[0]["op"] != "Clip":
        raise ValueError("no length step in this model")
    curves = {"av_pitch": final("F0_proj"), "av_energy": final("N_proj")}

    body = []
    for node in nodes:
        if node is divide:          # length x av_length, before it is rounded
            body.append(_message(1, _node("Mul", "av_length_mul", [node["in"][0], "av_length"], ["av_long"])))
            body.append(_message(1, _node("Div", node["name"], ["av_long"] + node["in"][1:], node["out"])))
            continue
        added = next((key for key, n in curves.items() if n is node), None)
        if added:                   # curve + av_pitch / av_energy
            before = node["out"][0] + "_av"
            body.append(_message(1, _renamed(node, [before])))
            body.append(_message(1, _node("Add", added + "_add", [before, added], node["out"])))
            continue
        body.append(bytes(node["raw"]))
    body += rest
    body.append(_message(11, _value_info("av_length", ["sounds"])))
    body.append(_message(11, _value_info("av_pitch", ["one", "points"])))
    body.append(_message(11, _value_info("av_energy", ["one", "points"])))
    outputs = [clipped[0]["out"][0], curves["av_pitch"]["out"][0], curves["av_energy"]["out"][0]]
    body += [_message(12, _value_info(name, ["a", "b"])) for name in outputs]

    edited = b"".join(body)
    full = b"".join(_message(7, edited) if num == 7 else bytes(raw) for num, _, raw in _fields(model))
    small = _only(edited, outputs)
    first = b"".join(_message(7, small) if num == 7 else bytes(raw) for num, _, raw in _fields(model))
    return full, first, outputs


def _only(graph, outputs):
    """The part of the graph that `outputs` need: the predictions, without the
    step that turns them into sound (which is most of the work)."""
    parts = list(_fields(memoryview(graph)))
    needed, kept = set(outputs), set()
    for position in range(len(parts) - 1, -1, -1):          # nodes are listed in order of use
        num, _, raw = parts[position]
        if num == 1:
            node = _read_node(raw)
            if needed.intersection(node["out"]):
                kept.add(position)
                needed.update(node["in"])
    out = []
    for position, (num, value, raw) in enumerate(parts):
        if num == 1:
            if position in kept:
                out.append(bytes(raw))
        elif num == 5:                                      # a constant: its name is field 8
            if any(n == 8 and bytes(v).decode() in needed for n, v, _ in _fields(value)):
                out.append(bytes(raw))
        elif num == 12:
            if any(n == 1 and bytes(v).decode() in outputs for n, v, _ in _fields(value)):
                out.append(bytes(raw))
        elif num != 13:                                     # 13: notes about removed values
            out.append(bytes(raw))
    return b"".join(out)


class Control:
    def __init__(self, model_path):
        import onnxruntime as rt
        with open(model_path, "rb") as f:
            full, first, self.outputs = controllable(f.read())
        options = rt.SessionOptions()
        options.enable_cpu_mem_arena = False        # this is a second copy of the model: keep it small
        self.session = rt.InferenceSession(full, options, providers=["CPUExecutionProvider"])
        self.predict = rt.InferenceSession(first, options, providers=["CPUExecutionProvider"])

    def speak(self, tokens, style, plan):
        """Audio (float32, 24 kHz) for the token ids, shaped by `plan`."""
        count = len(tokens) + 2                                 # a pause at each end
        feed = {"tokens": np.array([[0, *tokens, 0]], dtype=np.int64),
                "style": np.asarray(style, dtype=np.float32),
                "speed": np.array([1.0], dtype=np.float32),
                "av_length": np.asarray(plan.length, dtype=np.float32),
                "av_pitch": np.zeros((1, 1), np.float32),
                "av_energy": np.zeros((1, 1), np.float32)}
        if len(feed["av_length"]) != count:
            raise ValueError("plan does not fit the text")
        # first what the model would do on its own, then the same with the curves changed
        steps, pitch, level = self.predict.run(self.outputs, feed)
        steps = np.asarray(steps).ravel().astype(int)
        where = np.repeat(np.arange(count), steps * _PITCH_PER_STEP)    # which sound each point is in
        pitch = np.asarray(pitch).ravel()
        if len(pitch) != len(where):
            raise ValueError("unexpected pitch curve")
        add_pitch, add_energy = plan.curves(pitch, np.asarray(level).ravel(), where)
        feed["av_pitch"] = add_pitch.astype(np.float32)[None, :]
        feed["av_energy"] = add_energy.astype(np.float32)[None, :]
        audio = np.asarray(self.session.run(["audio"], feed)[0], dtype=np.float32).ravel()

        owner = np.repeat(np.arange(count), steps * SAMPLES_PER_STEP)
        if len(owner) == len(audio):
            audio = plan.loudness(audio, owner)
            # drop the long silences at both ends
            start = max(steps[0] * SAMPLES_PER_STEP - 1200, 0)
            end = len(audio) - max(steps[-1] * SAMPLES_PER_STEP - 2400, 0)
            audio = audio[start:end]
        return audio
