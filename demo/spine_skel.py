"""Read and write the binary Spine 2.1 skeletons (.skel) of Darkest Dungeon.

A skeleton is plain dicts and lists, in the order of the file. read() and write() are
the same description run in two directions, so what one understands the other can make.
"""
import struct


class _Reader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def raw(self, fmt, _=None):
        value, = struct.unpack_from(fmt, self.data, self.at)
        self.at += struct.calcsize(fmt)
        return value

    def int(self, _=None):
        value = shift = 0
        while True:
            b = self.raw("B")
            value |= (b & 127) << shift
            shift += 7
            if b < 128:
                return value

    def str(self, _=None):
        """None and "" are different: length 0 and 1."""
        n = self.int()
        if n == 0:
            return None
        self.at += n - 1
        return self.data[self.at - n + 1:self.at].decode("utf-8")

    def list(self, _, item):
        return [item(self, None) for _ in range(self.int())]

    def array(self, fmt, _=None):
        return [self.raw(fmt) for _ in range(self.int())]

    def frames(self, _, item):
        n = self.int()
        return [item(self, None, i == n - 1) for i in range(n)]


class _Writer:
    def __init__(self):
        self.out = bytearray()

    def raw(self, fmt, value):
        self.out += struct.pack(fmt, value)
        return value

    def int(self, value):
        n = value
        while n > 127:
            self.out.append(n & 127 | 128)
            n >>= 7
        self.out.append(n)
        return value

    def str(self, value):
        data = b"" if value is None else value.encode("utf-8")
        self.int(0 if value is None else len(data) + 1)
        self.out += data
        return value

    def list(self, value, item):
        self.int(len(value))
        return [item(self, v) for v in value]

    def array(self, fmt, value):
        self.int(len(value))
        return [self.raw(fmt, v) for v in value]

    def frames(self, value, item):
        self.int(len(value))
        return [item(self, v, i == len(value) - 1) for i, v in enumerate(value)]


F, B, I, S = ">f", "B", ">I", ">H"


def _fields(io, old, spec):
    new = {}
    for name, kind in spec:
        value = None if old is None else old[name]
        new[name] = io.int(value) if kind == "int" else io.str(value) if kind == "str" else io.raw(kind, value)
    return new


def _bone(io, b):
    # parent counts from 1; 0 is none
    return _fields(io, b, [("name", "str"), ("parent", "int"), ("x", F), ("y", F), ("scale_x", F), ("scale_y", F),
                           ("rotation", F), ("length", F), ("flip_x", B), ("flip_y", B),
                           ("inherit_scale", B), ("inherit_rotation", B)])


def _ik(io, k):
    k = k or {}
    return {"name": io.str(k.get("name")), "bones": io.list(k.get("bones"), lambda io, v: io.int(v)),
            "target": io.int(k.get("target")), "mix": io.raw(F, k.get("mix")), "bend": io.raw("b", k.get("bend"))}


def _slot(io, s):
    return _fields(io, s, [("name", "str"), ("bone", "int"), ("color", I), ("attachment", "str"), ("blend", "int")])


REGION, BOX, MESH, SKINNED = range(4)


def _attachment(io, a):
    a = a or {}
    new = {"key": io.str(a.get("key")), "name": io.str(a.get("name")), "type": io.raw(B, a.get("type"))}
    kind = new["type"]
    if kind == REGION:
        new.update(_fields(io, a or None, [("path", "str"), ("x", F), ("y", F), ("scale_x", F), ("scale_y", F),
                                           ("rotation", F), ("width", F), ("height", F), ("color", I)]))
    elif kind == BOX:
        new["vertices"] = io.array(F, a.get("vertices"))
    elif kind in (MESH, SKINNED):
        new["path"] = io.str(a.get("path"))
        new["uvs"] = io.array(F, a.get("uvs"))
        new["triangles"] = io.array(S, a.get("triangles"))
        if kind == MESH:
            new["vertices"] = io.array(F, a.get("vertices"))
        else:
            new["vertices"] = io.list(a.get("vertices"), None) if False else _skinned(io, a.get("vertices"), len(new["uvs"]) // 2)
        new["color"] = io.raw(I, a.get("color"))
        new["hull"] = io.int(a.get("hull"))
    else:
        raise ValueError(f"attachment type {kind}")
    return new


def _skinned(io, value, count):
    """Per vertex: [bone, x, y, weight] for each bone. The file counts floats, one for each number."""
    total = io.int(None if value is None else sum(1 + 4 * len(v) for v in value))
    new = []
    for i in range(count):
        old = value[i] if value is not None else None
        n = int(io.raw(F, None if old is None else len(old)))
        new.append([[io.raw(F, None if old is None else old[j][k]) for k in range(4)] for j in range(n)])
    if total != sum(1 + 4 * len(v) for v in new):
        raise ValueError("weights")
    return new


def _skin_slots(io, slots):
    return io.list(slots, lambda io, s: {"slot": io.int(s and s["slot"]),
                                         "attachments": io.list(s and s["attachments"], _attachment)})


def _event(io, e):
    e = e or {}
    # The number is stored with its sign in the lowest bit; it is kept like that.
    return {"name": io.str(e.get("name")), "int": io.int(e.get("int")), "float": io.raw(F, e.get("float")),
            "string": io.str(e.get("string"))}


def _curve(io, f, last):
    """None (linear), "stepped" or the four numbers of a Bezier curve. The last frame has none."""
    if last:
        return None
    curve = f and f["curve"]
    kind = io.raw(B, None if f is None else 0 if curve is None else 1 if curve == "stepped" else 2)
    return [None, "stepped"][kind] if kind < 2 else [io.raw(F, curve and curve[i]) for i in range(4)]


SCALE, ROTATE, TRANSLATE, ATTACHMENT, COLOR, FLIP_X, FLIP_Y = range(7)


def _timeline(io, t):
    kind = io.raw(B, t and t["type"])

    def frame(io, f, last):
        new = {"time": io.raw(F, f and f["time"])}
        if kind == ATTACHMENT:
            new["name"] = io.str(f and f["name"])
        elif kind == COLOR:
            new["color"] = io.raw(I, f and f["color"])
        elif kind == ROTATE:
            new["angle"] = io.raw(F, f and f["angle"])
        elif kind in (SCALE, TRANSLATE):
            new["x"], new["y"] = io.raw(F, f and f["x"]), io.raw(F, f and f["y"])
        elif kind in (FLIP_X, FLIP_Y):
            new["flip"] = io.raw(B, f and f["flip"])
        else:
            raise ValueError(f"timeline type {kind}")
        if kind in (COLOR, ROTATE, SCALE, TRANSLATE):
            new["curve"] = _curve(io, f, last)
        return new
    return {"type": kind, "frames": io.frames(t and t["frames"], frame)}


def _on(io, entry):
    return {"index": io.int(entry and entry["index"]), "timelines": io.list(entry and entry["timelines"], _timeline)}


def _animation(io, a, events):
    a = a or {}
    new = {"name": io.str(a.get("name")), "slots": io.list(a.get("slots"), _on), "bones": io.list(a.get("bones"), _on)}

    def ik_frame(io, f, last):
        n = _fields(io, f, [("time", F), ("mix", F), ("bend", "b")])
        n["curve"] = _curve(io, f, last)
        return n
    new["ik"] = io.list(a.get("ik"), lambda io, k: {"index": io.int(k and k["index"]),
                                                    "frames": io.frames(k and k["frames"], ik_frame)})

    def ffd_frame(io, f, last):
        n = {"time": io.raw(F, f and f["time"]), "end": io.int(f and f["end"])}
        if n["end"]:
            n["start"] = io.int(f and f["start"])
            n["offsets"] = [io.raw(F, f and f["offsets"][i]) for i in range(n["end"])]
        n["curve"] = _curve(io, f, last)
        return n
    new["ffd"] = io.list(a.get("ffd"), lambda io, s: {
        "skin": io.int(s and s["skin"]), "slots": io.list(s and s["slots"], lambda io, l: {
            "slot": io.int(l and l["slot"]), "meshes": io.list(l and l["meshes"], lambda io, m: {
                "name": io.str(m and m["name"]), "frames": io.frames(m and m["frames"], ffd_frame)})})})
    new["draw_order"] = _draw_order(io, a.get("draw_order"))

    def event(io, e):
        n = _fields(io, e, [("time", F), ("event", "int"), ("int", "int"), ("float", F), ("has_string", B)])
        n["string"] = io.str(e and e["string"]) if n["has_string"] else None
        return n
    new["events"] = io.list(a.get("events"), event)
    return new


def _draw_order(io, value):
    def change(io, c):
        offsets = io.list(c and c["offsets"], lambda io, o: _fields(io, o, [("slot", "int"), ("amount", "int")]))
        return {"offsets": offsets, "time": io.raw(F, c and c["time"])}
    return io.list(value, change)


def _skeleton(io, s):
    s = s or {}
    new = {"hash": io.str(s.get("hash")), "version": io.str(s.get("version")),
           "width": io.raw(F, s.get("width")), "height": io.raw(F, s.get("height")), "extras": io.raw(B, s.get("extras"))}
    if new["extras"]:
        raise ValueError("a skeleton with the editor's extras is not supported")
    new["bones"] = io.list(s.get("bones"), _bone)
    new["ik"] = io.list(s.get("ik"), _ik)
    new["slots"] = io.list(s.get("slots"), _slot)
    new["skin"] = _skin_slots(io, s.get("skin"))
    new["skins"] = io.list(s.get("skins"), lambda io, k: {"name": io.str(k and k["name"]),
                                                          "slots": _skin_slots(io, k and k["slots"])})
    new["events"] = io.list(s.get("events"), _event)
    new["animations"] = io.list(s.get("animations"), lambda io, a: _animation(io, a, new["events"]))
    return new


def read(data):
    io = _Reader(data)
    skeleton = _skeleton(io, None)
    if io.at != len(data):
        raise ValueError(f"{len(data) - io.at} bytes left over")
    return skeleton


def write(skeleton):
    io = _Writer()
    _skeleton(io, skeleton)
    return bytes(io.out)
