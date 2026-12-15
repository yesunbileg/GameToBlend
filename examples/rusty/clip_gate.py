"""One reviewed Rusty Transform take selected by complete serialized identity."""
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256, file_digest
import math
import struct
from zlib import crc32

from gametoblend.common import Hold


BUNDLES = "mognol/StreamingAssets/Standalone/Bundles/"
BASE, CITY = BUNDLES + "base", BUNDLES + "basecityofsun"
BASE_CAB = "CAB-402b8a2afe05cda8cb99607455efc87b"
CITY_CAB = "CAB-6c8ca290717211f4e29460929bba8cb9"
BUNDLE_SHA = {
    BASE: "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
    CITY: "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf",
}
ROOT_TRANSFORM = 3942642451820247161
ROOT = (CITY, CITY_CAB, 1947668777166322497, "GameObject",
        "d7a7506399ce9eae4d2e334239f338b804b7d9dc7726abcf1303a048522c3982")
ANIMATOR = (CITY, CITY_CAB, 198550115063189095, "Animator",
            "e22887a8476880d86df643def49bb89cb4334e87f1f529485ccf3c735cd01abb")
CONTROLLER = (BASE, BASE_CAB, 8128061466599590128, "AnimatorController",
              "4cfac8ce92f2199ead204716fcf50abd3059ebd22576b6310d6ae7a570ad2962")
CLIP = (BASE, BASE_CAB, -6228981631371845295, "AnimationClip",
        "2aeaa81d337c0b3d9d28d7c7990558a4bdccd8ad5e295e7142912026c5a39899")
CLIP_NAME = "Male_walkWithGun"
STREAMED, CONSTANT, DURATION, FPS = 71, 223, 1.3666667938232422, 30
WIDTH = {1: ("location", 3), 2: ("rotation_quaternion", 4), 3: ("scale", 3)}
SENTINEL = -3.4028234663852886e38
ROOT_BIP001 = "28607e858bd4e2af433f3cb3"
LAST_POSITION_KEY = 1.3666666746139526


def _require(test, detail):
    if not test:
        raise ValueError("Rusty source Action: " + detail)


def _pin(graph, reader, pin):
    path, member, pid, cls, digest = pin
    ref = graph.reference(reader)
    _require(ref["file"] == path and ref["container_chain"] == [member]
             and ref["path_id"] == str(pid) and ref["class"] == cls, "scope mismatch " + cls)
    _require(sha256(reader.get_raw_data()).hexdigest() == digest, "raw object mismatch " + cls)
    return dict(ref, sha256=digest, bundle_sha256=BUNDLE_SHA[path])


def _reader(graph, pin):
    path, member, pid, _, _ = pin
    serials = [serial for serial in graph.serialized[member.casefold()]
               if graph.sources[serial] == (path, member)]
    _require(len(serials) == 1, "archive member scope")
    reader = serials[0].objects.get(pid)
    _require(reader is not None, "missing pinned object")
    return reader


def _file_checks(graph):
    for relative, want in BUNDLE_SHA.items():
        path = graph.root / relative
        _require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(graph.root.resolve()),
                 "missing authored bundle")
        before = path.stat()
        with path.open("rb") as file:
            actual = file_digest(file, "sha256").hexdigest()
        after = path.stat()

        def stamp(row):
            return row.st_dev, row.st_ino, row.st_size, row.st_mtime_ns, row.st_ctime_ns

        _require(stamp(before) == stamp(after) and actual == want, "bundle digest mismatch")


def _clip_shape(clip):
    muscle = clip.m_MuscleClip
    _require(muscle and clip.m_Name == CLIP_NAME and not clip.m_Legacy and clip.m_MuscleClipSize == 21936,
             "unsupported clip encoding")
    _require(clip.m_SampleRate == FPS and muscle.m_StartTime == 0 and muscle.m_StopTime == DURATION
             and clip.m_WrapMode == 0, "unsupported source range")
    _require(not any(getattr(clip, key, None) for key in (
        "m_Events", "m_HasGenericRootTransform", "m_HasMotionFloatCurves",
        "m_PositionCurves", "m_RotationCurves", "m_EulerCurves", "m_ScaleCurves",
        "m_FloatCurves", "m_PPtrCurves", "m_CompressedRotationCurves",
    )), "callbacks, root motion or extra curves")
    _require(not any(getattr(muscle, key, None) for key in (
        "m_LoopTime", "m_LoopBlend", "m_LoopBlendOrientation", "m_LoopBlendPositionXZ",
        "m_LoopBlendPositionY", "m_CycleOffset", "m_Mirror",
    )), "unsupported loop or mirror")
    packed = muscle.m_Clip.data
    _require(packed.m_StreamedClip.curveCount == STREAMED and len(packed.m_StreamedClip.data) == 4041
             and not getattr(packed.m_StreamedClip, "discreteCurveCount", 0)
             and not packed.m_DenseClip.m_CurveCount and len(packed.m_ConstantClip.data) == CONSTANT,
             "unexpected channel partition")
    return packed


def _bindings(package, root, clip):
    """Match CRC paths to reciprocal native Transforms, never by display label."""
    graph = package.graph
    known = defaultdict(list)
    stack = [(root, None, "")]
    visited = set()
    while stack:
        reader, parent, relative = stack.pop()
        actual = graph.get(reader)
        node_id = graph.identity(reader)
        _require(node_id not in visited, "cycle in source hierarchy")
        visited.add(node_id)
        owner = graph.resolve(actual.m_GameObject, "GameObject")
        game_object = graph.get(owner)
        node = package.nodes.get(node_id)
        _require(node and node["game_object"] == graph.identity(owner)
                 and node["name"] == game_object.m_Name and node["parent"] == parent,
                 "package hierarchy mismatch")
        known[crc32(relative.encode("utf-8"))].append((node_id, relative))
        for ptr in actual.m_Children or ():
            child = graph.resolve(ptr, "Transform")
            local = graph.get(child)
            child_go = graph.get(graph.resolve(local.m_GameObject, "GameObject"))
            name = child_go.m_Name
            _require(graph.resolve(local.m_Father, "Transform") is reader and name and "/" not in name,
                     "invalid source hierarchy")
            stack.append((child, node_id, relative + "/" + name if relative else name))

    raw = clip.m_ClipBindingConstant.genericBindings
    _require(Counter(b.attribute for b in raw) == {1: 28, 2: 30, 3: 30}, "unexpected transform partition")
    bindings = []
    used = set()
    offset = 0
    for binding in raw:
        path_hash = binding.path & 0xffffffff
        _require((binding.typeID or binding.classID) == 4 and binding.customType == 0
                 and not binding.script and not binding.isPPtrCurve and not binding.isIntCurve
                 and not getattr(binding, "isSerializeReferenceCurve", False)
                 and path_hash and len(known[path_hash]) == 1, "unbound/non-Transform/root binding")
        node, path = known[path_hash][0]
        prop, width = WIDTH[binding.attribute]
        _require((node, prop) not in used, "duplicate destination")
        used.add((node, prop))
        bindings.append(dict(node=node, source_path=path, path_hash=f"{path_hash:08x}",
                             path=prop, offset=offset, width=width))
        offset += width
    _require(offset == STREAMED + CONSTANT, "channel total")
    return bindings


def _sample_times():
    # Include both 30 Hz whole frames and their half steps. The source's
    # binary32 terminal time is later than the last exact 30 Hz frame.
    return [n / (FPS * 2) for n in range(math.floor(DURATION * FPS * 2) + 1)] + [DURATION]


def select_rusty_action(package, component, root_id):
    """Add exactly the reviewed Action to the reviewed root using Package.action."""
    graph = package.graph
    _require(not package.actions and not package.held_actions, "more than one authored take")
    ap = _pin(graph, component, ANIMATOR)
    animator = graph.get(component)
    _require(animator.m_Enabled == 1 and animator.m_HasTransformHierarchy is True
             and not animator.m_ApplyRootMotion, "unsupported Animator flags")
    owner = graph.resolve(animator.m_GameObject, "GameObject")
    op = _pin(graph, owner, ROOT)
    source_refs = graph.get(owner).m_Component
    transforms = [graph.resolve(p.component, "Transform") for p in source_refs
                  if p.component.m_FileID == 0 and p.component.m_PathID == ROOT_TRANSFORM]
    _require(len(transforms) == 1 and graph.identity(transforms[0]) == root_id
             and sum(graph.resolve(p.component) is component for p in source_refs) == 1,
             "root/component scope")
    _file_checks(graph)
    ctrlptr = animator.m_Controller
    alias = f"archive:/{BASE_CAB}/{BASE_CAB}"
    _require(ctrlptr.m_FileID == 2 and ctrlptr.assetsfile.externals[1].path == alias, "controller archive alias")
    controller = graph.resolve(ctrlptr, "AnimatorController")
    cp = _pin(graph, controller, CONTROLLER)
    pointers = graph.get(controller).m_AnimationClips
    _require(len(pointers) == 35 and [i for i, p in enumerate(pointers)
                                    if p.m_FileID == 0 and p.m_PathID == CLIP[2]] == [8],
             "controller clip membership")
    clip_reader = graph.resolve(pointers[8], "AnimationClip")
    cl = _pin(graph, clip_reader, CLIP)
    clip = graph.get(clip_reader)
    packed = _clip_shape(clip)
    bindings = _bindings(package, transforms[0], clip)
    native_terminal = _native_terminal(packed, bindings)
    package.link(component, "controller", controller)
    cid = package.link(controller, "controller_clip", clip_reader)
    package.used_clips.add(cid)
    try:
        package.action(clip_reader, cid, root_id, component)
    except Hold:
        raise
    _require(len(package.actions) == 1 and not package.held_actions, "binding failed")
    action = package.actions[0]
    actual = [(b["node"], b["path"], len(b["channels"])) for b in action["curves"]]
    _require(action["id"] == cid and action["owner"] == root_id and action["name"] == CLIP_NAME
             and action["sample_rate"] == FPS and action["duration"] == DURATION
             and action["wrap"] == 1 and action["encoding"] == "packed"
             and actual == [(b["node"], b["path"], b["width"]) for b in bindings],
             "decoder changed or omitted authored tracks")
    action["source_sample_count"] = len(_sample_times())
    return dict(root=op, root_transform=graph.reference(transforms[0]), animator=ap, controller=cp,
                clip=cl, clip_name=CLIP_NAME, duration=DURATION, sample_rate=FPS,
                controller_clip_index=8, streamed_scalars=STREAMED, constant_scalars=CONSTANT,
                bindings=bindings, native_terminal_position=native_terminal, runtime_verified=False)


def select_pinned_action(package, component, root_id, pinned="Rusty"):
    _require(pinned == "Rusty", "unknown pilot asset")
    return select_rusty_action(package, component, root_id)


def _stream_parts(packed):
    # Independent from Package.action's conversion to Blender Bézier points.
    # Each streamed record carries coefficients already in polynomial form.
    stream = packed.m_StreamedClip.data
    raw = struct.pack(f"<{len(stream)}I", *stream)
    initial = {}
    channels = [[] for _ in range(STREAMED)]
    cursor, previous = 0, -math.inf
    while cursor < len(raw):
        at, count = struct.unpack_from("<fi", raw, cursor)
        cursor += 8
        _require(at > previous and 0 <= count <= STREAMED and cursor + count * 20 <= len(raw),
                 "invalid streamed frame")
        _require(at == SENTINEL or 0 <= at <= DURATION
                 or (at == math.inf and not count and cursor == len(raw)), "source time out of range")
        previous = at
        seen = set()
        for _ in range(count):
            index, a, b, c, d = struct.unpack_from("<i4f", raw, cursor)
            cursor += 20
            _require(0 <= index < STREAMED and index not in seen and all(map(math.isfinite, (a, b, c, d))),
                     "invalid streamed polynomial")
            seen.add(index)
            if at == SENTINEL:
                initial[index] = d
            else:
                channels[index].append((at, a, b, c, d))
    _require(previous == math.inf and len(initial) == STREAMED, "missing stream bounds")
    return channels, initial


def _native_terminal(packed, bindings):
    anchors = [b for b in bindings if b["node"] == ROOT_BIP001 and b["path"] == "location"]
    _require(len(anchors) == 1 and anchors[0]["source_path"] == "Root/Bip001"
             and anchors[0]["offset"] == 0 and anchors[0]["width"] == 3,
             "wrong terminal position binding")
    tracks, _ = _stream_parts(packed)
    terminal = []
    for branch in tracks[:3]:
        t, a, b, c, value = branch[-1]
        _require(t == LAST_POSITION_KEY and (a, b, c) == (0., 0., 0.),
                 "unsupported terminal polynomial")
        terminal.append(dict(time=t, value=value, raw_key_count=len(branch)))
    return terminal


def omit_redundant_endpoint(spec_action, evidence):
    """Remove just three generated constant stop anchors on this reviewed clip.

    Blender 5.3 coalesces even representable keys spaced a few millionths of
    a frame apart. Reject all other close native data. The outgoing constant
    hold was read directly from the raw streamed lanes, and the old source
    duration still controls the NLA endpoint. Do not trim any native row.
    """
    _require(evidence["clip"]["sha256"] == CLIP[-1]
             and spec_action["id"] == evidence["clip"]["id"]
             and spec_action["name"] == CLIP_NAME and spec_action["duration"] == DURATION
             and spec_action["owner"] == evidence["root_transform"]["id"]
             and spec_action["sample_rate"] == FPS and spec_action["wrap"] == 1,
             "wrong terminal clip scope")
    targets = [b for b in spec_action["curves"] if b["node"] == ROOT_BIP001 and b["path"] == "location"]
    _require(len(targets) == 1 and len(targets[0]["channels"]) == 3
             and len(evidence["native_terminal_position"]) == 3, "missing terminal position channels")
    channels = targets[0]["channels"]
    for keys, raw in zip(channels, evidence["native_terminal_position"], strict=True):
        _require(len(keys) == raw["raw_key_count"] + 1, "unexpected terminal key count")
        last_native, anchor = keys[-2:]
        _require(last_native[0] == raw["time"] == LAST_POSITION_KEY
                 and last_native[1] == raw["value"] and last_native[3:] == [0., "CONSTANT", 0.]
                 and anchor == [DURATION, raw["value"], 0., 0., "CONSTANT", 0.],
                 "terminal anchors are not constant serialized holds")
    targets[0]["channels"] = [keys[:-1] for keys in channels]
    spec_action["redundant_generated_stop_anchors_omitted"] = 3
    return 3


def _stream_values(packed, times):
    channels, initial = _stream_parts(packed)
    constants = list(packed.m_ConstantClip.data)
    _require(all(map(math.isfinite, constants)), "nonfinite constant channel")
    keys = [[row[0] for row in branch] for branch in channels]
    rows = []
    for t in times:
        cols = []
        for index, choice in enumerate(channels):
            hit = bisect_right(keys[index], t) - 1
            if hit == -1:
                cols.append(initial[index])
            else:
                x, a, b, c, d = choice[hit]
                # The terminal key retains its value beyond its authored range.
                dt = 0.0 if hit == len(choice) - 1 else t - x
                cols.append(((a * dt + b) * dt + c) * dt + d)
        rows.append(cols + constants)
    return rows


def raw_playback_oracle(graph_or_package, evidence):
    """Independent raw scalar samples; not Blender keys and not live Unity."""
    graph = getattr(graph_or_package, "graph", graph_or_package)
    reader = _reader(graph, CLIP)
    _require(_pin(graph, reader, CLIP) == evidence["clip"], "oracle identity")
    data = _clip_shape(graph.get(reader))
    times = _sample_times()
    rows = _stream_values(data, times)
    return dict(times=times, rows=rows, clip_sha256=CLIP[-1], bindings=evidence["bindings"],
                clip_id=evidence["clip"]["id"], root_id=evidence["root_transform"]["id"],
                clip_name=CLIP_NAME, sample_rate=FPS, duration=DURATION, runtime_verified=False)
