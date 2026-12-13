"""UnityPy adapter. Link source references by serialized file and PathID."""
import math
import posixpath
from collections import Counter, OrderedDict, defaultdict
from copy import copy
from hashlib import sha256
from pathlib import PurePosixPath
from struct import error as StructError
from zlib import crc32

import UnityPy
from PIL import Image
from UnityPy.enums import TextureFormat
from UnityPy.enums.MeshTopology import MeshTopology
from UnityPy.exceptions import TypeTreeError
from UnityPy.files import BundleFile, SerializedFile
from UnityPy.helpers.MeshHelper import MeshHandler
from UnityPy.helpers.PackedBitVector import unpack_floats
from UnityPy.streams import EndianBinaryReader

from .animation import (
    TRANSFORM_BINDINGS,
    channel_sample,
    packed_channels,
    shape_channels,
)
from .cache import SCENE_CODE as STREAMED_SCENE_CODE
from .common import Hold, classify_asset, data_hash, dump, error_text, file_hash
from .effects import EFFECT_RENDERERS, capture_effect
from .library import native_evidence
from .materials import (
    SHADERS,
    TYPED_PREVIEW_PROPERTIES,
    URP_CULL_SHADERS,
    URP_UNLIT,
    UnsupportedAOShadow,
    material_approximations,
    material_checks,
    plan_material,
    reviewed_forward_pass,
)
from .reference_evidence import ReferenceTrace
from .shader_culling import urp_override_conflicts, urp_shader_cull_default
from .static_preview import StaticDraft, draft_id, shadow_leaf
from .texture_precision import PRECISION_LAYOUTS
from .textures import validate_texture, write_rgba_half, write_rgba_precision
from .unityfs_intake import (
    REJECTED as UNITYFS_HEADER_REJECTED,
)
from .unityfs_intake import (
    UNVERIFIED as UNITYFS_INTAKE_UNVERIFIED,
)
from .unityfs_intake import (
    probe as probe_unityfs,
)

RENDERERS = {"MeshRenderer", "SkinnedMeshRenderer"}
UNSUPPORTED_RENDERERS = {
    "SpriteRenderer",
    "BillboardRenderer", "TilemapRenderer", "SpriteShapeRenderer", "Terrain",
    "CanvasRenderer", "VisualEffect",
}
SELECTABLE_COMPONENTS = RENDERERS | EFFECT_RENDERERS | UNSUPPORTED_RENDERERS | {"Light"}
FILE_TYPES = {"Texture2D": "Textures", "Sprite": "UI", "Font": "Fonts", "AudioClip": "Audio"}
UNSUPPORTED_TYPES = {"Texture2DArray": "Textures", "Cubemap": "Textures", "TerrainData": "Environments"}

# Best-effort name/dependency discovery skips known input-decoding failures,
# not arbitrary programming errors; conversion diagnoses the selected roots.
DISCOVERY_READ_ERRORS = (ValueError, EOFError, StructError, TypeTreeError)
# A Unity player opens these authored externals from its own Data/Resources folder:
# the editor path of the default resources is remapped, the extra file is Data-relative.
UNITY_BUILTIN_EXTERNALS = {
    "library/unity default resources": "unity default resources",
    "resources/unity_builtin_extra": "unity_builtin_extra",
}
# Classes whose parsed objects carry vertex, pixel, curve or sample payloads. They are
# parsed again on demand; their decoded results live in the bounded caches below.
UNRETAINED_CLASSES = frozenset({
    "Mesh", "Texture2D", "Texture2DArray", "Texture3D", "Cubemap", "AnimationClip",
    "AudioClip", "Font", "TerrainData", "VideoClip",
})
STREAMED_SCENE_MARKER = "m_IsStreamedSceneAssetBundle"
SHADOW_CAST_OFF = 0
SHADOWS_ONLY = 3  # UnityEngine.Rendering.ShadowCastingMode.ShadowsOnly

# Unity's packed order IDs are XYZ, XZY, YZX, YXZ, ZXY, ZYX. Blender uses the swapped Y/Z basis.
PACKED_EULER_MODES = {0: "XZY", 1: "XYZ", 2: "ZYX", 3: "ZXY", 4: "YXZ", 5: "YZX"}

class UnboundPackedTake(Hold):
    """Supported Transform tracks whose paths are all absent from this owner."""

    def __init__(self, name, bindings):
        self.name = name
        self.bindings = bindings
        missing = ", ".join(sorted({binding["path_hash"] for binding in bindings}))
        super().__init__(f"Clip {name!r} path(s) {missing} matches 0 Transforms under its source Animator")


def values(value, names="xyz"):
    if isinstance(value, dict):
        result = [value[key] for key in names]
    else:
        result = [getattr(value, key) for key in names]
    if not all(math.isfinite(item) for item in result):
        raise Hold("Source contains non-finite values")
    return result


def one_bone_vertex_weights(mesh, decoder, vertex_count):
    """Resolve an indices-only Unity OneBone channel, not missing multi-bone weights."""
    if decoder.m_BoneWeights is not None:
        return decoder.m_BoneWeights
    vd = mesh.m_VertexData
    channels = vd.m_Channels if vd else None
    compressed = mesh.m_CompressedMesh
    variable = mesh.m_VariableBoneCountWeights
    indices = decoder.m_BoneIndices
    if (decoder.version < (2018, 2) or not channels or len(channels) <= 13
            or vd.m_VertexCount != vertex_count or not vd.m_DataSize
            or channels[12].dimension != 0 or channels[13].dimension != 1
            or channels[13].format != 10  # UInt32; only the verified layout
            or mesh.m_Skin or (variable and variable.m_Data)
            or (compressed and (compressed.m_Weights.m_NumItems or compressed.m_BoneIndices.m_NumItems))
            or not indices or len(indices) != vertex_count
            or any(len(row) != 1 or not isinstance(row[0], int) for row in indices)):
        return None
    # A single authored bone index has normalized influence 1. Unity's
    # SkinWeights.OneBone format omits the redundant weight component.
    return [(1.,)] * vertex_count


def _property_value(value):
    if hasattr(value, "m_Texture"):
        pointer = value.m_Texture
        return (f"FileID {pointer.m_FileID} PathID {pointer.m_PathID} "
                f"scale {value.m_Scale!r} offset {value.m_Offset!r}")
    return repr(value)


def source_texture_sampler(texture):
    """Serialized texture fields only; these do not establish shader sampler behavior."""
    settings = texture.m_TextureSettings
    fields = {
        "filter_mode": settings.m_FilterMode, "aniso": settings.m_Aniso, "mip_bias": settings.m_MipBias,
        "wrap_mode": settings.m_WrapMode, "wrap_u": settings.m_WrapU, "wrap_v": settings.m_WrapV,
        "wrap_w": settings.m_WrapW, "mip_count": texture.m_MipCount, "legacy_mipmap": texture.m_MipMap,
        "mips_stripped": texture.m_MipsStripped,
    }
    return {key: value for key, value in fields.items()
            if value is not None and (not isinstance(value, float) or math.isfinite(value))}


def property_map(pairs, owner="Material", table="saved properties"):
    result = {}
    for key, value in pairs or ():
        name = str(getattr(key, "name", key))
        if name in result:
            raise Hold(f"{owner}: duplicate {table} property {name!r} "
                       f"({_property_value(result[name])} and {_property_value(value)})")
        result[name] = value
    return result


def _native_tint_defaults(owner, shader, properties, saved_colors):
    """Only inherit a missing tint that the supported shader actually uses."""
    if shader not in SHADERS:
        return {}
    slot = SHADERS[shader][1]
    if slot is None or slot in saved_colors:
        return {}
    matches = [prop for prop in properties if prop.m_Name == slot]
    if not matches:
        # Legacy shaders can omit declarations. Keep their existing plan,
        # but never record an inferred color as an authored shader default.
        return {}
    if len(matches) != 1 or matches[0].m_Type != 0:  # SerializedPropertyType.Color
        raise Hold(f"{owner}: no saved {slot}; expected one Color declaration in shader {shader!r}")
    rgba = [getattr(matches[0], f"m_DefValue_{i}_", None) for i in range(4)]
    if not all(type(v) in (int, float) and math.isfinite(v) for v in rgba):
        raise Hold(f"{owner}: shader {shader!r} lacks a finite RGBA default for {slot}")
    return {slot: rgba}


def stream_info(name, offset, size, payload):
    """The digest covers just the authored range, before any decoding."""
    info = {"reference": name, "offset": offset, "size": size}
    if payload is not None:
        info["sha256"] = sha256(payload).hexdigest()
    return info


def legacy_clip_pointers(animation):
    return (pointer for pointer in (animation.m_Animation, *(animation.m_Animations or [])) if pointer)


def controller_assets(graph, pointer):
    controller = graph.resolve(pointer)
    if controller.type.name == "AnimatorOverrideController":
        return controller, graph.resolve(graph.get(controller).m_Controller, "AnimatorController")
    if controller.type.name != "AnimatorController":
        raise Hold(f"Animator controller has unsupported source class {controller.type.name}")
    return None, controller


def riff_chunks(data, start, limit):
    """Yield bounded chunk payload spans; RIFF chunk lengths omit word padding."""
    while start < limit:
        if limit - start < 8:
            raise Hold("WAV contains an incomplete RIFF chunk header")
        size = int.from_bytes(data[start + 4:start + 8], "little")
        end = start + 8 + size
        next_chunk = end + (size & 1)
        if next_chunk > limit:
            raise Hold("WAV RIFF chunk extends beyond its containing resource")
        yield data[start:start + 4], start + 8, end
        start = next_chunk


def validate_wave(data):
    # Identify an intact original RIFF/WAVE resource; no codec conversion.
    if int.from_bytes(data[4:8], "little") + 8 != len(data):
        raise Hold("WAV RIFF length differs from the original resource size")
    audio_format = waveform = False
    for kind, start, end in riff_chunks(data, 12, len(data)):
        if kind == b"fmt ":
            if audio_format or end - start < 16:
                raise Hold("WAV has an incomplete or duplicate format chunk")
            audio_format = True
        elif kind == b"data" or (kind == b"LIST" and data[start:min(start + 4, end)] == b"wavl"):
            if not audio_format:
                raise Hold("WAV waveform data has no preceding format chunk")
            if kind == b"data":
                waveform |= end > start
            else:
                for sub_kind, sub_start, sub_end in riff_chunks(data, start + 4, end):
                    waveform |= sub_kind == b"data" and sub_end > sub_start
    if not waveform:
        raise Hold("WAV has no populated waveform data chunk")


def validate_ogg(data):
    """Check complete Ogg page framing (RFC 3533), without decoding packets."""
    pos = 0
    active = set()
    has_payload = False
    while pos < len(data):
        header_end = pos + 27
        if header_end > len(data):
            raise Hold("Ogg has an incomplete page header")
        if data[pos:pos + 5] != b"OggS\x00":
            raise Hold("Ogg page capture pattern or version is invalid")
        flags = data[pos + 5]
        serial = data[pos + 14:pos + 18]
        table_end = header_end + data[pos + 26]
        if table_end > len(data):
            raise Hold("Ogg has an incomplete page segment table")
        page_end = table_end + sum(data[header_end:table_end])
        if page_end > len(data):
            raise Hold("Ogg page payload extends beyond the original resource")
        if flags & 0x02:  # Beginning of logical bitstream
            if serial in active:
                raise Hold("Ogg repeats a beginning-of-stream page")
            active.add(serial)
        elif serial not in active:
            raise Hold("Ogg logical bitstream has no beginning-of-stream page")
        if flags & 0x04:  # End of logical bitstream
            active.remove(serial)
        has_payload |= page_end > table_end
        pos = page_end
    if active:
        raise Hold("Ogg logical bitstream has no end-of-stream page")
    if not has_payload:
        raise Hold("Ogg has no populated page payload")


def audio_suffix(data):
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        validate_wave(data)
        return ".wav"
    if data.startswith(b"OggS"):
        validate_ogg(data)
        return ".ogg"
    if data.startswith((b"FSB4", b"FSB5")):
        return ".fsb"
    if data.startswith(b"ID3"):
        return ".mp3"
    if len(data) > 12 and data[4:8] == b"ftyp":
        return ".m4a"
    raise Hold("Unrecognized original audio payload")


def streamed_scene_evidence(bundle):
    """Identify a scene bundle by its serialized AssetBundle flags, not its name."""
    if not isinstance(bundle, BundleFile):
        return []
    flags = []
    pending = [((), bundle)]
    while pending:
        chain, node = pending.pop()
        if isinstance(node, SerializedFile):
            marker = getattr(node.assetbundle, STREAMED_SCENE_MARKER, None)
            if marker is True or marker is False or node.objects:
                flags.append({
                    "container_chain": list(chain),
                    "field": STREAMED_SCENE_MARKER,
                    "value": marker if isinstance(marker, bool) else None,
                })
        else:
            pending.extend(((*chain, name), child) for name, child in getattr(node, "files", {}).items())
    # A true marker always blocks admission. Other serialized members can share
    # authored references and resources with it; metadata alone cannot prove
    # they form independently extractable, ordinary assets.
    return sorted(flags, key=lambda flag: flag["container_chain"]) if any(
        flag["value"] is True for flag in flags
    ) else []


class UnityGraph:
    def __init__(self, root, names, category_overrides=None, *, scene_exclusions=None):
        self.category_overrides = category_overrides or {}
        self.env = UnityPy.Environment(path=str(root))
        self.root = root
        self.sources = {}
        self.resources = defaultdict(list)
        self.serialized = defaultdict(list)
        self.readers = []
        self.errors = []
        self.input_diagnostics = []
        self.input_evidence = []
        self.objects = {}
        self.containers = defaultdict(set)
        self.reference_trace = None
        self.scene_exclusions = scene_exclusions or {}

        for name in names:
            self._load_input(name)
        self._index_container_paths()

    def _index_file(self, file, physical, chain=()):
        if isinstance(file, SerializedFile):
            self.sources[file] = (physical, *chain)
            self.serialized[file.name.casefold()].append(file)
            self.readers.extend(file.objects.values())
        elif isinstance(file, EndianBinaryReader):
            name = chain[-1] if chain else physical
            key = name.replace("\\", "/").rsplit("/", 1)[-1].casefold()
            self.resources[key].append((physical, chain, file))
        else:
            for name, child in getattr(file, "files", {}).items():
                self._index_file(child, physical, (*chain, name))

    def _admit_input(self, name):
        try:
            receipt = probe_unityfs(self.root / name)
        except (Hold, OSError) as exc:
            code = UNITYFS_HEADER_REJECTED if isinstance(exc, Hold) else UNITYFS_INTAKE_UNVERIFIED
            reason = error_text(exc)
            self.errors.append({"source": name, "reason": reason})
            self.input_diagnostics.append({"source": name, "code": code, "reason": reason})
            return False
        if receipt is not None:
            self.input_evidence.append({
                "source": name, "evidence_scope": "unityfs_header_only", **receipt,
            })
        return True

    def _load_input(self, name):
        try:
            if not self._admit_input(name):
                return
            scene = self.scene_exclusions.get(name)
            if not scene:
                loaded = self.env.load_file(str(self.root / name))
                scene = streamed_scene_evidence(loaded)
            if scene:
                scene_only = all(flag["value"] is True for flag in scene)
                self.input_diagnostics.append({
                    "source": name,
                    "code": STREAMED_SCENE_CODE,
                    "scene_scope": "streamed_only" if scene_only else "mixed_unverified",
                    "reason": (
                        "Streamed Unity scene bundle is unsupported; select ordinary asset bundles."
                        if scene_only else
                        "Unity bundle contains a streamed scene and additional serialized data with "
                        "unverified separation; select a separate ordinary asset bundle."
                    ),
                    "evidence": scene,
                })
                return
            self._index_file(loaded, name)
            if loaded is None or (isinstance(loaded, EndianBinaryReader) and
                                  not name.casefold().endswith((".ress", ".resource"))):
                raise Hold("Expected a readable Unity serialized file or bundle")
        except Exception as exc:
            self.errors.append({"source": name, "reason": error_text(exc)})

    def _index_container_paths(self):
        for serial in self.sources:
            bundle = serial.assetbundle
            if bundle:
                for path, info in bundle.m_Container:
                    try:
                        self.containers[self.identity(self.resolve(info.asset))].add(path)
                    except Exception as exc:
                        self.errors.append({"source": self.sources[serial][0], "reason": error_text(exc)})

    def identity(self, reader):
        return data_hash([self.sources[reader.assets_file], reader.path_id, reader.type.name])[:24]

    def reference(self, reader):
        return {
            "id": self.identity(reader), "file": self.sources[reader.assets_file][0],
            "container_chain": list(self.sources[reader.assets_file][1:]),
            "path_id": str(reader.path_id), "class": reader.type.name,
            "version": str(reader.assets_file.unity_version),
        }

    def get(self, reader):
        key = id(reader)
        parsed = self.objects.get(key)
        if parsed is None:
            parsed = reader.parse_as_object()
            # Payload classes are decoded once into their own caches; retaining every parsed
            # mesh, image and clip made a full index hold all of them until the worker exits.
            if reader.type.name not in UNRETAINED_CLASSES:
                self.objects[key] = parsed
        return parsed

    def _container(self, serial):
        """Source identity of the bundle holding a serialized member; None for a loose file."""
        identity = self.sources[serial]
        return identity[:-1] if len(identity) > 1 else None

    def _member(self, serial):
        return self.sources[serial][-1].replace("\\", "/").casefold()

    def _builtin_data_folder(self, serial):
        """Player Data folder of a loose `<Data>/Resources/<built-in>` file, else None."""
        identity = self.sources[serial]
        path = PurePosixPath(identity[0])
        return path.parent.parent if len(identity) == 1 and path.parent.name.casefold() == "resources" else None

    def _external_options(self, serial, authored):
        """Serialized files named exactly by one authored external path.

        Returns ``(code, options)``; ``code`` is set when the path form itself is
        rejected. No branch falls back to a same-named file in another location.
        """
        external = authored.replace("\\", "/")
        folded = external.casefold()
        origin = self.sources[serial]
        container = self._container(serial)
        if folded.startswith("archive:/"):
            # archive:/<archive>/<member>: Unity mounts a bundle under the name of one of its
            # own serialized members, so the archive and member names must share one container.
            parts = folded[len("archive:/"):].split("/")
            if len(parts) != 2 or not all(parts):
                return "unsupported_external", []
            archive, member = parts
            mounts = {self._container(item) for item in self.serialized[archive]
                      if self._member(item) == archive} - {None}
            options = [item for item in self.serialized[member]
                       if self._container(item) in mounts and self._member(item) == member]
            if container in mounts:
                options = [item for item in options if self._container(item) == container]
            return None, options
        if builtin := UNITY_BUILTIN_EXTERNALS.get(folded):
            # A loose player file sits in its Data folder; a bundle can only use the
            # built-in resources of a Data folder that contains the bundle file.
            location = PurePosixPath(origin[0])
            folders = {location.parent} if container is None else set(location.parents)
            return None, [item for item in self.serialized[builtin] if self._builtin_data_folder(item) in folders]
        if "/" in external or ":" in external:
            if container is not None:
                return "unsupported_external", []
            # An explicit filesystem path is relative to the loose referencing file.
            target = posixpath.normpath(posixpath.join(PurePosixPath(origin[0]).parent, external))
            if external.startswith("/") or ":" in external or target == ".." or target.startswith("../"):
                return "external_outside_source", []
            basename = external.rsplit("/", 1)[-1].casefold()
            return None, [item for item in self.serialized[basename] if self.sources[item] == (target,)]
        if container is None:
            parent = PurePosixPath(origin[0]).parent
            return None, [item for item in self.serialized[folded] if len(self.sources[item]) == 1
                          and PurePosixPath(self.sources[item][0]).parent == parent]
        return None, [item for item in self.serialized[folded] if self._container(item) == container]

    def resolve(self, pointer, expected=None, *, origin=None, relation=None):
        def unresolved(code, reason, **details):
            trace = self.reference_trace
            if trace is not None:
                trace.add(code, pointer, expected, origin=origin, relation=relation, **details)
            return Hold(reason)

        if not pointer:
            raise unresolved("null_pointer", f"Missing Unity reference{f' to {expected}' if expected else ''}")
        file_id, path_id = pointer.m_FileID, pointer.m_PathID
        serial = pointer.assetsfile
        authored = None
        if file_id:
            if file_id <= 0 or file_id > len(serial.externals):
                raise unresolved("invalid_external_index", f"Invalid external file index {file_id} for PathID {path_id}")
            authored = serial.externals[file_id - 1].path
            code, options = self._external_options(serial, authored)
            if code == "external_outside_source":
                raise unresolved(code, f"External Unity file {authored} leaves the source root for PathID {path_id}",
                                 authored=authored)
            if code == "unsupported_external":
                raise unresolved(code, f"Unsupported external Unity path {authored} for PathID {path_id}",
                                 authored=authored)
            if len(options) != 1:
                raise unresolved("ambiguous_external" if options else "missing_external",
                                 f"Missing or ambiguous external Unity file {authored} for PathID {path_id}",
                                 authored=authored, candidates=options)
            serial = options[0]
        reader = serial.objects.get(path_id)
        if reader is None or (expected and reader.type.name != expected):
            raise unresolved("missing_path_id" if reader is None else "class_mismatch",
                             f"Unity PathID {path_id} does not resolve to {expected or 'an object'}",
                             authored=authored, candidates=(serial,) if authored is not None else (),
                             actual=reader.type.name if reader is not None else None)
        return reader

    def _stream_options(self, reader, name):
        path = name.replace("\\", "/")
        basename = path.rsplit("/", 1)[-1]
        options = self.resources.get(basename.casefold(), ())
        source, *chain = self.sources[reader.assets_file]
        if chain:
            # UnityFS archive aliases identify a serialized member and a
            # sibling payload in the same (possibly nested) container.
            if path.casefold().startswith("archive:/"):
                alias = path[len("archive:/"):]
                if alias != f"{chain[-1]}/{basename}":
                    raise Hold(f"Unresolved Unity archive stream alias {name}")
            elif "/" in path or ":" in path:
                raise Hold(f"Unsupported Unity archive stream path {name}")
            return [entry for entry in options if entry[0] == source
                    and entry[1] == (*chain[:-1], basename)]

        if path.startswith("/") or ":" in path:
            raise Hold(f"Invalid loose Unity stream path {name}")
        parent = PurePosixPath(source).parent
        loose = [entry for entry in options if not entry[1]]
        if "/" in path:
            target = posixpath.normpath(posixpath.join(parent, path))
            if target == ".." or target.startswith("../"):
                raise Hold(f"Streamed payload {name} leaves the source root")
            return [entry for entry in loose if entry[0] == target]
        # A bare loose stream path is relative to its serialized file: never use a namesake elsewhere.
        return [entry for entry in loose if PurePosixPath(entry[0]).parent == parent]

    def stream(self, reader, name, offset, size, *, index_only=False):
        options = self._stream_options(reader, name)
        if len(options) != 1:
            raise Hold(f"Missing or ambiguous streamed payload {name}")
        physical, internal, resource = options[0]
        if offset < 0 or size < 1 or offset + size > resource.Length:
            raise Hold(f"Invalid streamed payload range in {name}: offset {offset}, "
                       f"size {size}, resource length {resource.Length}")
        payload = None
        if not index_only:
            resource.Position = offset
            payload = resource.read_bytes(size)
            if len(payload) != size:
                raise Hold(f"Truncated streamed payload {name}: requested {size} bytes, read {len(payload)}")
        return payload, [physical, *internal]

    def object_record(self, reader, name=None, scope=None):
        ref = self.reference(reader)
        container = sorted(self.containers.get(ref["id"], []))
        label = name or getattr(self.get(reader), "m_Name", None) or reader.type.name
        category, basis = ((scope, "source_type") if scope else classify_asset(
            label, container, override=self.category_overrides.get(ref["id"]),
        ))
        return {
            "id": ref["id"], "name": label, "source": ref, "container": container,
            "category": category, "category_basis": basis,
        }


def packed_mesh_uvs(mesh, path_id):
    """Decode Unity's flattened channel-major UV storage without losing channel offsets."""
    compressed = mesh.m_CompressedMesh
    packed = compressed.m_UV if compressed else None
    if not packed or not packed.m_NumItems:
        return {}
    packed_vertices = compressed.m_Vertices.m_NumItems
    count = packed_vertices // 3 if packed_vertices else mesh.m_VertexData.m_VertexCount
    label = f"Unity Mesh PathID {path_id} packed UV"
    if count <= 0 or packed_vertices % 3:
        raise Hold(f"{label}: invalid vertex count")
    info = compressed.m_UVInfo or 0
    dims = {}
    if info:
        for index in range(8):
            bits = (info >> (4 * index)) & 0xf
            if bits & 8:
                raise Hold(f"{label}{index}: unsupported packed UV flag 0x{bits:x}")
            if bits & 4:
                dims[f"UV{index}"] = (bits & 3) + 1
    elif packed.m_NumItems in {count * 2, count * 4}:
        dims = {f"UV{index}": 2 for index in range(packed.m_NumItems // (count * 2))}
    claimed_count = sum(dims.values()) * count
    channels = ", ".join(dims) or "unknown channels"
    if not dims or packed.m_NumItems != claimed_count:
        raise Hold(f"{label} ({channels}): {packed.m_NumItems} items do not match the declared channels")
    bits = packed.m_BitSize
    if (bits is None or not 0 <= bits <= 32 or claimed_count * bits > len(packed.m_Data) * 8
            or not all(v is not None and math.isfinite(v) for v in (packed.m_Start, packed.m_Range))):
        raise Hold(f"{label} ({channels}): invalid encoded UV values or truncated payload")
    uvs, cursor = {}, 0
    for channel, dimension in dims.items():
        length = count * dimension
        uvs[channel] = unpack_floats(packed, cursor, length, shape=(dimension,))
        # UnityPy 1.25.4 replaces this cursor with length (rather than adding it).
        cursor += length
    return uvs


def verified_mesh_uvs(mesh, decoder, packed, count, path_id):
    unpacked = {f"UV{i}": getattr(decoder, f"m_UV{i}") for i in range(8)}
    unpacked = {name: coords for name, coords in unpacked.items() if coords is not None} | packed
    if decoder.version[0] >= 2018:
        # UnityPy's channel indices 4–11 correspond to TEXCOORD0–7.
        channels = mesh.m_VertexData.m_Channels or ()
        for index, channel in enumerate(channels[4:12]):
            name = f"UV{index}"
            dimension = channel.dimension & 0xf
            if dimension and name not in packed:
                coords = unpacked.get(name)
                if not coords or any(len(row) != dimension for row in coords):
                    raise Hold(f"Unity Mesh PathID {path_id} {name}: declared {dimension} components "
                               "but source UV data could not be decoded")
    for name, coords in unpacked.items():
        label = f"Unity Mesh PathID {path_id} {name}"
        if len(coords) != count:
            raise Hold(f"{label}: UV count differs from the vertex count")
        dimension = len(coords[0])
        if dimension not in {2, 3, 4}:
            raise Hold(f"{label}: {dimension} components cannot be represented as a Blender UV layer")
        if any(len(row) != dimension for row in coords):
            raise Hold(f"{label}: inconsistent UV component counts")
        if any(not math.isfinite(v) for row in coords for v in row):
            raise Hold(f"{label}: non-finite UV value")
    return unpacked


class Package:
    def __init__(self, graph, cache, entry, *, draft=None):
        self.graph = graph
        self.cache = cache
        self.entry = entry
        self.draft = draft
        self.edges = []
        self.refs = {}
        self.nodes = {}
        self.meshes = {}
        self.materials = {}
        self.held_materials = {}
        self.slot_errors = []
        self.images = {}
        self.actions = []
        self.held_actions = []
        self.omitted_source_actions = []
        self.effects = []
        self.lights = []
        self.lod_components = []
        self.lod_renderers = set()
        self.lod_effect_owners = {}
        self.shadow_candidates = []
        self.has_scripted_components = False
        self.animators = []
        self.legacy = []
        self.issues = []
        self.used_clips = set()

    def link(self, origin, relation, target):
        refs = [self.graph.reference(reader) for reader in (origin, target)]
        for ref in refs:
            self.refs.setdefault(ref["id"], ref)
        self.edges.append({"from": refs[0]["id"], "link": relation, "to": refs[1]["id"]})
        return refs[1]["id"]

    def target(self, origin, relation, pointer, expected=None):
        reader = self.graph.resolve(pointer, expected, origin=origin, relation=relation)
        return reader, self.link(origin, relation, reader)

    def mesh(self, reader):
        uid = self.graph.identity(reader)
        if uid in self.meshes:
            return self.meshes[uid]
        if uid in self.cache.meshes:
            self.cache.meshes.move_to_end(uid)
            self.refs[uid].update(self.cache.mesh_streams.get(uid, {}))
            self.meshes[uid] = self.cache.meshes[uid]
            return self.meshes[uid]
        item = self.graph.get(reader)
        stream = item.m_StreamData
        if stream and stream.path:
            payload, origin = self.graph.stream(reader, stream.path, stream.offset, stream.size)
            # Use the exact resource picked by the graph, including duplicate basenames.
            item.m_VertexData.m_DataSize = payload
            item.m_StreamData = None
            self.cache.mesh_streams[uid] = {
                "stream": origin, "stream_info": stream_info(stream.path, stream.offset, stream.size, payload),
            }
        if uid in self.cache.mesh_streams:
            self.refs[uid].update(self.cache.mesh_streams[uid])
        decoder = MeshHandler(item, endianess=reader.assets_file.header.endian)
        packed_uvs = packed_mesh_uvs(item, reader.path_id)
        decoder.process()
        if not decoder.m_Vertices or not item.m_SubMeshes:
            raise Hold("Unity mesh has no vertices or renderable submeshes")
        # Validate the exact serialized index ranges before UnityPy rounds byte
        # offsets down or reads a full face beyond a submesh's last index.
        index_width = 2 if decoder.m_Use16BitIndices else 4
        buffer_count = len(decoder.m_IndexBuffer) if decoder.m_IndexBuffer is not None else 0
        for index, submesh in enumerate(item.m_SubMeshes):
            offset, count = submesh.firstByte, submesh.indexCount
            label = f"Unity Mesh PathID {reader.path_id} submesh {index}"
            if offset < 0 or offset % index_width:
                raise Hold(f"{label} firstByte {offset} is not a valid {index_width}-byte index offset")
            if count < 0 or offset // index_width + count > buffer_count:
                raise Hold(f"{label} firstByte {offset} and indexCount {count} exceed the "
                           f"{buffer_count}-index buffer")
            if submesh.topology == MeshTopology.Triangles:
                if count % 3:
                    raise Hold(f"{label} triangle indexCount {count} is not a multiple of 3")
            elif decoder.version[0] >= 4 and submesh.topology == MeshTopology.Quads and count % 4:
                raise Hold(f"{label} quad indexCount {count} is not a multiple of 4")
        # UnityPy rewrites indexCount when decoding triangle strips. Later renderers
        # can refer to this same parsed Mesh, so keep its serialized ranges intact.
        index_counts = [submesh.indexCount for submesh in item.m_SubMeshes]
        try:
            triangles = decoder.get_triangles()
        finally:
            for submesh, count in zip(item.m_SubMeshes, index_counts, strict=True):
                submesh.indexCount = count
        size = len(decoder.m_Vertices)
        faces, slots, repeated, seen = [], [], [], set()
        for index, (submesh, group) in enumerate(zip(item.m_SubMeshes, triangles, strict=True)):
            base = getattr(submesh, "baseVertex", None) or 0
            for face in group:
                face = [vertex + base for vertex in face]
                if len(face) != 3 or len(set(face)) != 3 or min(face) < 0 or max(face) >= size:
                    raise Hold(f"Invalid triangle indices {face} in Unity Mesh PathID {reader.path_id} submesh {index}")
                key = tuple(sorted(face))
                if key in seen:
                    repeated.append(len(faces))
                seen.add(key)
                faces.append(face)
                slots.append(index)
        if not faces:
            raise Hold("Unity mesh has no faces")
        if any(len(layer) != size for layer in (
            decoder.m_Normals, decoder.m_Colors, decoder.m_Tangents,
        ) if layer is not None):
            raise Hold("Mesh attribute length differs from the vertex count")
        uvs = verified_mesh_uvs(item, decoder, packed_uvs, size, reader.path_id)
        self.meshes[uid] = {
            "id": uid, "name": item.m_Name, "vertices": decoder.m_Vertices, "faces": faces,
            "slots": slots, "submeshes": len(triangles), "normals": decoder.m_Normals,
            "colors": decoder.m_Colors, "tangents": decoder.m_Tangents,
            "blend_shapes": shape_channels(item.m_Shapes, size),
            "uvs": uvs,
            **({"repeated_triangles": repeated} if repeated else {}),
        }
        # Keep skin data available to each renderer sharing the source mesh.
        bind = []
        for matrix in item.m_BindPose or []:
            bind.append([values(matrix, [f"e{row}{col}" for col in range(4)]) for row in range(4)])
        variable = item.m_VariableBoneCountWeights
        self.meshes[uid]["skin_data"] = {
            "bind": bind, "indices": decoder.m_BoneIndices,
            "weights": one_bone_vertex_weights(item, decoder, size),
            "variable_influences": bool(variable and variable.m_Data),
            "bone_hashes": [int(h) & 0xffffffff for h in (item.m_BoneNameHashes or [])],
            "root_hash": int(getattr(item, "m_RootBoneNameHash", 0) or 0) & 0xffffffff,
        }
        self.cache.remember_mesh(self.meshes[uid])
        return self.meshes[uid]

    def material(self, reader):
        uid = self.graph.identity(reader)
        if uid in self.materials:
            return
        material = self.graph.get(reader)
        self.refs[uid]["name"] = material.m_Name
        shader_reader, shader_id = self.target(reader, "shader", material.m_Shader, "Shader")
        shader = self.graph.get(shader_reader)
        name = getattr(shader.m_ParsedForm, "m_Name", None) or shader.m_Name
        props = getattr(getattr(shader.m_ParsedForm, "m_PropInfo", None), "m_Props", None) or []
        shader_properties = None
        shader_recipe = None
        if name in TYPED_PREVIEW_PROPERTIES:
            shader_properties = {prop.m_Name: prop.m_Type for prop in props}
            if self.cache.material_preview:
                if shader_id not in self.cache.shader_recipes:
                    digest = sha256(shader_reader.get_raw_data()).hexdigest()
                    self.cache.shader_recipes[shader_id] = reviewed_forward_pass(
                        name, str(shader_reader.assets_file.unity_version), digest,
                    )
                shader_recipe = self.cache.shader_recipes[shader_id]
        properties = material.m_SavedProperties
        owner = f"Material {material.m_Name!r} PathID {reader.path_id} ({uid})"
        floats = property_map(properties.m_Floats, owner, "m_Floats")
        ints = property_map(properties.m_Ints, owner, "m_Ints")
        for key in ints:
            if key in floats and floats[key] != ints[key]:
                raise Hold(f"{owner}: Conflicting {key} material values "
                           f"m_Floats={floats[key]!r} and m_Ints={ints[key]!r}")
        colors = {key: values(value, "rgba")
                  for key, value in property_map(properties.m_Colors, owner, "m_Colors").items()}
        texenvs = property_map(properties.m_TexEnvs, owner, "m_TexEnvs")
        keywords = material.m_ValidKeywords
        if keywords is None:
            keywords = material.m_ShaderKeywords or []
        textures = {
            slot: {
                "reference": [item.m_Texture.m_FileID, str(item.m_Texture.m_PathID)] if item.m_Texture else None,
                "scale": values(item.m_Scale, "xy"), "offset": values(item.m_Offset, "xy"),
            } for slot, item in texenvs.items()
        }

        sampling_preview = []
        cubemaps = {}
        cube_slots = {prop.m_Name for prop in props if prop.m_Type == 4 and prop.m_DefTexture.m_TexDim == 4}

        def resolve_texture(slot, usage="color"):
            # Compiled normal payloads can use platform-specific swizzles.
            if usage == "normal":
                return None
            if slot in cube_slots:
                cube, cube_id = self.target(reader, slot, texenvs[slot].m_Texture, "Cubemap")
                texture = self.graph.get(cube)
                self.refs[cube_id].update(name=texture.m_Name, source_sampler=source_texture_sampler(texture))
                if texture.m_Width <= 0 or texture.m_Height != texture.m_Width or texture.m_ImageCount != 6:
                    raise Hold(f"Cubemap PathID {cube.path_id} lacks six square source faces")
                stream = texture.m_StreamData
                receipt = {}
                if stream and stream.path:
                    payload, origin = self.graph.stream(
                        cube, stream.path, stream.offset, stream.size, index_only=self.cache.index_only,
                    )
                    receipt = {"stream": origin, "stream_info": stream_info(stream.path, stream.offset, stream.size, payload)}
                elif texture.image_data:
                    receipt = {"sha256": sha256(texture.image_data).hexdigest()}
                else:
                    raise Hold(f"Cubemap PathID {cube.path_id} has no verified payload")
                self.refs[cube_id].update(receipt)
                cubemaps[slot] = {"id": cube_id, "width": texture.m_Width, "faces": 6,
                                  "format": texture.m_TextureFormat, "mips": texture.m_MipCount,
                                  "color_space": texture.m_ColorSpace, **receipt}
                raise Hold(f"Cubemap {slot} requires verified face orientation and Unity reflection sampling")
            texture, image_id = self.target(reader, slot, texenvs[slot].m_Texture, "Texture2D")
            tex = self.graph.get(texture)
            self.refs[image_id].update(name=tex.m_Name, source_sampler=source_texture_sampler(tex))
            mode = tex.m_TextureSettings.m_FilterMode
            label = f"Texture2D PathID {texture.path_id} bound to {slot} uses m_FilterMode={mode}"
            if mode not in {0, 1, 2}:
                raise Hold(f"{label}: unknown filter mode")
            single_mip = tex.m_MipCount == 1 or (tex.m_MipCount is None and tex.m_MipMap is False)
            authored_chain = ((tex.m_MipCount is not None and tex.m_MipCount > 1)
                              or (tex.m_MipCount is None and tex.m_MipMap is True))
            filter_name = ("point", "bilinear", "trilinear")[mode]
            base_mip_preview = authored_chain or bool(tex.m_MipsStripped) or (mode == 2 and not single_mip)
            if base_mip_preview and not self.cache.material_preview:
                raise Hold(f"{label}: {filter_name} mip filtering is not preserved")
            image = self.cache.texture(texture)
            if image.get("stream"):
                self.refs[image_id]["stream"] = image["stream"]
                self.refs[image_id]["stream_info"] = image["stream_info"]
            if image["wrap"] not in {0, 1}:
                raise Hold(f"Texture {image['name']!r} uses unsupported wrap settings")
            if base_mip_preview:
                preview_filter = "Closest" if mode == 0 else "Linear"
                sampling_preview.append(f"{label}: Blender uses {preview_filter} on the base mip only; "
                                        f"Unity {filter_name} sampling is not reconstructed")
                image_id += "-base-mip-preview"
                image = image | {"id": image_id, "filter": min(mode, 1), "source_filter": mode}
            if usage == "packed":
                image_id += "-packed"
                image = image | {"id": image_id, "alpha_mode": "CHANNEL_PACKED"}
            self.images[image_id] = image | {
                "planned_sampler": {"filter_mode": min(mode, 1), "wrap_mode": image["wrap"],
                                    "base_mip_only": base_mip_preview},
            }
            return {"image": image_id, "scale": textures[slot]["scale"], "offset": textures[slot]["offset"]}

        shader_cull_default = None
        if name in URP_CULL_SHADERS:
            if "_Cull" not in floats and "_Cull" not in ints:
                shader_cull_default = urp_shader_cull_default(shader.m_ParsedForm, allow_untagged=name == URP_UNLIT)
            else:
                override = floats.get("_Cull", ints.get("_Cull"))
                if urp_override_conflicts(shader.m_ParsedForm, override):
                    raise Hold(f"Material {material.m_Name!r}: _Cull override conflicts with a serialized color pass")
        try:
            inherited = _native_tint_defaults(owner, name, props, colors)
            planned = plan_material(
                uid, material.m_Name, name, shader_id, textures=textures, floats=floats, ints=ints,
                colors=colors | inherited,
                keywords=keywords.split() if isinstance(keywords, str) else keywords,
                render_queue=material.m_CustomRenderQueue, preview=self.cache.material_preview,
                resolve_texture=resolve_texture, shader_properties=shader_properties,
                shader_cull_default=shader_cull_default, shader_recipe=shader_recipe,
            )
            if inherited:
                # Do not relabel serialized shader defaults as material overrides.
                planned["original"].update(colors=colors, shader_color_defaults=inherited)
        except Hold as exc:
            # Planning can stop at a shader keyword before visiting any texture.
            # Preserve authored ownership for repair without sampling unknown data.
            if not isinstance(exc, UnsupportedAOShadow) and uid not in self.held_materials:
                linked = {edge["link"] for edge in self.edges if edge["from"] == uid}
                for slot, item in texenvs.items():
                    if slot in linked or not item.m_Texture:
                        continue
                    try:
                        kind = "Cubemap" if slot in cube_slots else "Texture2D"
                        image = self.graph.resolve(item.m_Texture, kind, origin=reader, relation=slot)
                        image_id = self.link(reader, slot, image)
                        texture = self.graph.get(image)
                        self.refs[image_id].update(name=texture.m_Name, source_sampler=source_texture_sampler(texture))
                    except DISCOVERY_READ_ERRORS:
                        # The original material HOLD remains authoritative.
                        continue
                if all(math.isfinite(v) for tex in textures.values() for v in (*tex["scale"], *tex["offset"])):
                    self.held_materials[uid] = {
                        "id": uid, "name": material.m_Name, "shader": name, "shader_id": shader_id,
                        "original": {"texture_slots": textures, "keywords": keywords, "render_queue": material.m_CustomRenderQueue},
                        "error": str(exc),
                    }
            raise
        if cubemaps:
            planned["approximation"]["cubemap_slots"] = cubemaps
        if sampling_preview:
            if planned["approximation"] is None:
                planned["approximation"] = {"reasons": []}
            planned["approximation"]["reasons"].extend(dict.fromkeys(sampling_preview))
        self.materials[uid] = planned

    def visit(self, reader, parent=None, active=True, runtime_controlled=False):
        item = self.graph.get(reader)
        uid = self.graph.identity(reader)
        if uid in self.nodes:
            raise Hold("Unity Transform hierarchy has a repeated node or cycle")
        game_object, gid = self.target(reader, "game_object", item.m_GameObject, "GameObject")
        obj = self.graph.get(game_object)
        components = self.cache.components(game_object)
        kinds = {comp.type.name for comp in components}
        self.has_scripted_components |= "MonoBehaviour" in kinds
        runtime_controlled |= bool(kinds & {"MonoBehaviour", "Animation", "Animator"})
        matched = [ref for ref in components if ref.type.name in {"Transform", "RectTransform"}]
        if matched != [reader]:
            raise Hold(f"GameObject {obj.m_Name!r} has an invalid Transform binding")
        node = {
            "id": uid, "game_object": gid, "name": obj.m_Name,
            "parent": parent, "position": values(item.m_LocalPosition),
            "rotation": values(item.m_LocalRotation, "xyzw"), "scale": values(item.m_LocalScale),
            "active_self": bool(obj.m_IsActive), "active": bool(active and obj.m_IsActive), "renderers": [],
        }
        self.nodes[uid] = node
        for comp in components:
            kind = comp.type.name
            if self.draft and kind in {"Animation", "Animator", "Light", *EFFECT_RENDERERS}:
                component = self.require_owner(comp, game_object)
                if kind == "Animator" and component.m_HasTransformHierarchy is False:
                    raise Hold("Animator uses an optimized Transform hierarchy")
                self.link(game_object, "omitted_component", comp)
                self.draft.omit_component(self.graph.reference(comp), node["name"])
                continue
            if kind in RENDERERS:
                renderer_id = self.link(game_object, "renderer", comp)
                try:
                    shadow_candidate = (
                        self.cache.material_preview and node["active"] and parent is not None
                        and not item.m_Children and (self.draft or not runtime_controlled)
                        and shadow_leaf(obj.m_Name, components, static=bool(self.draft))
                    )
                    self.renderer(comp, node, game_object, components, renderer_id, shadow_candidate=shadow_candidate)
                except Exception as exc:
                    self.issues.append(f"{obj.m_Name} {kind}: {error_text(exc)}")
            elif kind in {"Animation", "Animator"}:
                try:
                    self.require_owner(comp, game_object)
                    self.link(game_object, "animation_component", comp)
                    (self.animators if kind == "Animator" else self.legacy).append((comp, uid))
                except Exception as exc:
                    self.issues.append(f"{obj.m_Name} {kind}: {error_text(exc)}")
            elif kind in EFFECT_RENDERERS:
                self.lod_effect_owners[self.graph.identity(comp)] = game_object
                effect = capture_effect(self, game_object, comp, node, components, runtime_controlled)
                self.effects.append(effect)
                self.issues.extend(f"{obj.m_Name} {kind} PathID {comp.path_id}: {reason}"
                                   for reason in effect["reasons"])
            elif kind == "Light":
                label = f"{obj.m_Name} Light PathID {comp.path_id}"
                try:
                    light = self.require_owner(comp, game_object)
                    spot_angle = getattr(light, "m_SpotAngle", None)
                    values_to_check = [light.m_Intensity, light.m_Range]
                    if spot_angle is not None:
                        values_to_check.append(spot_angle)
                    if not all(map(math.isfinite, values_to_check)):
                        raise Hold("Source Light intensity, range or spot angle is not finite")
                    self.link(game_object, "light_component", comp)
                    # Unity can serialize m_Enabled as a byte. Preserve it
                    # without guessing an on/off state from other values.
                    enabled_raw = int(light.m_Enabled)
                    enabled = bool(enabled_raw) if enabled_raw in (0, 1) else None
                    self.lights.append({
                        "source": self.graph.reference(comp), "owner": self.graph.reference(game_object),
                        "transform": uid, "type": int(light.m_Type), "color": values(light.m_Color, "rgba"),
                        "intensity": light.m_Intensity, "range": light.m_Range, "spot_angle": spot_angle,
                        "enabled_component_raw": enabled_raw, "enabled_component": enabled,
                        "active_self": node["active_self"], "active_in_hierarchy": node["active"],
                        "initial_serialized_gate": enabled if node["active"] else False,
                    })
                    if enabled is None:
                        self.issues.append(f"{label}: non-binary m_Enabled={enabled_raw}; "
                                           "initial component state is not verified")
                    self.issues.append(f"{label}: Unity lighting and runtime on/off are not verified")
                except Exception as exc:
                    self.issues.append(f"{label}: {error_text(exc)}")
            elif kind == "LODGroup":
                self.lod_components.append((comp, game_object, uid))
            elif kind in UNSUPPORTED_RENDERERS:
                self.issues.append(f"{obj.m_Name} uses {kind}")
        for child in item.m_Children or []:
            child_reader, child_id = self.target(reader, "child", child)
            actual_parent = self.graph.resolve(self.graph.get(child_reader).m_Father)
            if child_reader.type.name not in {"Transform", "RectTransform"} or actual_parent != reader:
                raise Hold("Unity child link disagrees with the source parent")
            self.visit(child_reader, uid, node["active"], runtime_controlled)

    def require_owner(self, reader, expected):
        obj = self.graph.get(reader)
        actual = self.graph.resolve(obj.m_GameObject, "GameObject")
        if actual != expected:
            found = self.graph.reference(actual)
            wanted = self.graph.reference(expected)
            raise Hold(f"{reader.type.name} PathID {reader.path_id} declares GameObject PathID {found['path_id']} "
                       f"in {found['file']}, but the component list belongs to GameObject PathID {wanted['path_id']} "
                       f"in {wanted['file']}")
        return obj

    def check_material_inputs(self, converted, mesh):
        emission = converted["emission"]
        has_texture = (converted["base"] or converted["normal"] or converted["metallic_map"]
                       or (emission and emission["texture"]))
        uv_map = converted.get("uv_map", "UV0")
        if has_texture and uv_map not in mesh["uvs"]:
            raise Hold(f"A textured material has no source {uv_map} layer")
        if self.draft:
            self.draft.check_inputs(converted, mesh)
            return
        if converted.get("vertex_color") and not mesh["colors"]:
            raise Hold(f"Source material {converted['name']!r} requires authored vertex colors")
        if (layer := converted.get("layer")) and layer["uv_map"] not in mesh["uvs"]:
            raise Hold(f"Source material {converted['name']!r} needs {layer['uv_map']} for {layer['texture_slot']}")

    def renderer(self, reader, node, game_object, components, renderer_id, *, shadow_candidate=False):
        obj = self.require_owner(reader, game_object)
        self.lod_renderers.add(renderer_id)
        cast_shadows = getattr(obj, "m_CastShadows", None)
        if cast_shadows == SHADOWS_ONLY:
            ref = self.graph.reference(reader)
            raise Hold(f"{ref['file']} {reader.type.name} PathID {ref['path_id']} uses m_CastShadows=3 "
                       "(ShadowsOnly): no verified Blender mapping that hides the surface from the camera "
                       "while retaining cast shadows")
        if cast_shadows is not None and cast_shadows not in {SHADOW_CAST_OFF, 1, 2}:
            ref = self.graph.reference(reader)
            raise Hold(f"{ref['file']} {reader.type.name} PathID {ref['path_id']} has unknown "
                       f"m_CastShadows={cast_shadows}")
        batch = getattr(obj, "m_StaticBatchInfo", None)
        if ((batch and batch.subMeshCount) or getattr(obj, "m_SubsetIndices", None)
                or getattr(obj, "m_AdditionalVertexStreams", None) or getattr(obj, "m_EnlightenVertexStream", None)):
            raise Hold("Renderer uses static batching or additional vertex streams")
        if reader.type.name == "MeshRenderer":
            filters = [item for item in components if item.type.name == "MeshFilter"]
            if len(filters) != 1:
                raise Hold("MeshRenderer has no unique MeshFilter")
            owner = filters[0]
            mesh_owner = self.require_owner(owner, game_object)
            self.link(reader, "mesh_filter", owner)
        else:
            owner, mesh_owner = reader, obj
        source_mesh, mesh_id = self.target(owner, "mesh", mesh_owner.m_Mesh, "Mesh")
        self.cache.used_meshes.add(mesh_id)
        mesh = self.mesh(source_mesh)
        materials, shadow_errors, errors = [], [], []
        if len(obj.m_Materials) != mesh["submeshes"]:
            raise Hold("Material slot count differs from Unity submesh count")
        for index, pointer in enumerate(obj.m_Materials):
            mid = None
            try:
                material, mid = self.target(reader, f"material[{index}]", pointer, "Material")
                self.material(material)
                self.check_material_inputs(self.materials[mid], mesh)
            except DISCOVERY_READ_ERRORS as exc:
                if (isinstance(exc, UnsupportedAOShadow) and shadow_candidate and obj.m_Enabled
                        and not mesh["blend_shapes"] and not any(mesh["skin_data"].values())):
                    shadow_errors.append(exc)
                    continue
                # Keep inspecting the other submeshes for repair and owner lookup.
                # No part of an incomplete renderer may enter a Blender build.
                self.slot_errors.append({"renderer_id": renderer_id, "slot_index": index, "material_id": mid,
                                         "error": error_text(exc)})
                errors.append(exc)
                continue
            materials.append(mid)
        if errors:
            for exc in errors[1:] + shadow_errors:
                self.issues.append(f"{node['name']} {reader.type.name}: {error_text(exc)}")
            raise errors[0]
        if shadow_errors:
            if materials:
                raise shadow_errors[0]
            if self.draft:
                # Record the GameObject's listed behaviours by ClassID only. Do not
                # deserialize script fields or infer how they control the surface.
                for component in components:
                    if component.type.name == "MonoBehaviour":
                        self.link(game_object, "omitted_component", component)
                        self.draft.omit_component(self.graph.reference(component), node["name"])
            self.shadow_candidates.append((node["id"], renderer_id, str(shadow_errors[0])))
            return
        skin = None
        morph_only = False
        shape_weights = [0.] * len(mesh["blend_shapes"])
        if reader.type.name == "SkinnedMeshRenderer":
            weights = getattr(obj, "m_BlendShapeWeights", None)
            if weights:
                if len(weights) != len(shape_weights) or not all(map(math.isfinite, weights)):
                    raise Hold("Renderer blend shape weight count or values differ from its source mesh")
                shape_weights = weights
            bone_ids = [
                self.target(reader, f"bone[{index}]", bone, "Transform")[1]
                for index, bone in enumerate(obj.m_Bones)
            ]
            root_bone = getattr(obj, "m_RootBone", None)
            if root_bone:
                self.target(reader, "root_bone", root_bone, "Transform")
            data = mesh["skin_data"]
            ref = self.graph.reference(reader)
            label = f"Skin in {ref['file']} PathID {ref['path_id']} (Mesh PathID {source_mesh.path_id})"
            if data["variable_influences"]:
                raise Hold(f"{label} uses a variable bone influence stream")
            if not bone_ids:
                morph_only = bool(mesh["blend_shapes"]) and not (
                    root_bone or data["bind"] or data["bone_hashes"] or data["root_hash"]
                    or data["weights"] or data["indices"])
                if not morph_only:
                    raise Hold(f"{label} has no explicit bone pointers and cannot prove a bone-free morph-only mesh")
            if not morph_only:
                if len(set(bone_ids)) != len(bone_ids):
                    raise Hold(f"{label} has {len(set(bone_ids))} distinct bone pointers of {len(bone_ids)}")
                if len(data["bind"]) != len(bone_ids):
                    raise Hold(f"{label} expected {len(bone_ids)} bind poses from source bone pointers, "
                               f"found {len(data['bind'])}")
                count = len(mesh["vertices"])
                weight_rows = len(data["weights"] or [])
                index_rows = len(data["indices"] or [])
                if weight_rows != count or index_rows != count:
                    raise Hold(f"{label} expected {count} vertex weight and index rows, found {weight_rows} and {index_rows}")
                weights = []
                for indices, influence in zip(data["indices"], data["weights"], strict=True):
                    value = [[int(index), weight] for index, weight in zip(indices, influence, strict=True) if weight > 0]
                    if (any(not math.isfinite(w) or w < 0 for w in influence)
                            or any(not 0 <= idx < len(bone_ids) for idx, weight in value)
                            or len({idx for idx, weight in value}) != len(value)
                            or not math.isclose(sum(w for _, w in value), 1, abs_tol=0.002)):
                        raise Hold("Skinned mesh has invalid or unsupported source weights")
                    weights.append(value)
                skin = {"bones": bone_ids, "bind": data["bind"], "weights": weights}
        node["renderers"].append({
            "id": renderer_id, "mesh": mesh_id, "materials": materials,
            "component_enabled": bool(obj.m_Enabled),
            "cast_shadows_mode": int(cast_shadows) if cast_shadows is not None else None,
            "morph_only": morph_only,
            "enabled": bool(obj.m_Enabled and node["active"]), "skin": skin, "blend_weights": shape_weights,
        })

    def lod_group(self, reader, owner, node_id):
        group = self.require_owner(reader, owner)
        ref = self.graph.reference(reader)
        self.link(owner, "lod_group", reader)
        if not math.isfinite(group.m_Size) or group.m_Size < 0:
            raise Hold(f"Invalid LODGroup size {group.m_Size:g}")
        levels = []
        effect_ids = set()
        previous = 1.
        for index, level in enumerate(group.m_LODs):
            height = level.screenRelativeHeight
            if not 0 <= height <= previous:
                raise Hold(f"LOD {index} screen-relative threshold {height:g} is outside [0, {previous:g}]")
            previous = height
            width = level.fadeTransitionWidth
            if width is not None and not 0 <= width <= 1:
                raise Hold(f"LOD {index} fade transition width {width:g} is outside [0, 1]")
            ids, pointers = [], []
            for slot, item in enumerate(level.renderers):
                pointer = item.renderer
                pointers.append([pointer.m_FileID, str(pointer.m_PathID)])
                if not pointer:
                    ids.append(None)
                    continue
                relation = f"lod[{index}].renderer[{slot}]"
                try:
                    target = self.graph.resolve(pointer, origin=reader, relation=relation)
                except Hold as exc:
                    raise Hold(f"LOD {index} renderer slot {slot} FileID {pointer.m_FileID} "
                               f"PathID {pointer.m_PathID}: {exc}") from exc
                # A source LOD pointer can cross Transform branches within the exported root.
                uid = self.graph.identity(target)
                effect_owner = self.lod_effect_owners.get(uid)
                if effect_owner is not None:
                    self.require_owner(target, effect_owner)
                    effect_ids.add(uid)
                elif uid not in self.lod_renderers:
                    target_ref = self.graph.reference(target)
                    raise Hold(f"LOD {index} renderer slot {slot} points to {target_ref['file']} "
                               f"{target.type.name} PathID {target.path_id} outside the verified renderers of this asset")
                ids.append(self.link(reader, relation, target))
            levels.append({"screen_relative_height": height, "fade_transition_width": width,
                           "fade_mode": level.fadeMode, "renderer_ids": ids, "renderer_pointers": pointers})
        metadata = {
            "source": ref, "owner": self.graph.reference(owner), "transform": node_id,
            "enabled": bool(group.m_Enabled), "local_reference_point": values(group.m_LocalReferencePoint),
            "size": group.m_Size, "fade_mode": group.m_FadeMode, "animate_cross_fading": group.m_AnimateCrossFading,
            "last_lod_is_billboard": group.m_LastLODIsBillboard, "global_illumination_lod": group.m_GlobalIlluminationLOD,
            "levels": levels,
        }
        if effect_ids:
            metadata["effect_renderer_ids"] = sorted(effect_ids)
        return metadata

    def lod_previews(self, renderers):
        groups, owners = [], {}
        members, visible = set(), set()
        for reader, owner, node in self.lod_components:
            ref = self.graph.reference(reader)
            label = f"{ref['file']} LODGroup PathID {ref['path_id']} on GameObject PathID {owner.path_id}"
            try:
                group = self.lod_group(reader, owner, node)
                groups.append(group)
                if group.get("effect_renderer_ids"):
                    for uid in group["effect_renderer_ids"]:
                        target = self.refs[uid]
                        self.issues.append(
                            f"{label}: {target['class']} PathID {target['path_id']} in {target['file']} "
                            "is linked in source, but LOD-controlled effect playback is unsupported"
                        )
                    # Preserve the source evidence without treating effects as mesh previews.
                    continue
                levels = group["levels"]
                ids = {uid for level in levels for uid in level["renderer_ids"] if uid is not None}
                members.update(ids)
                if group["enabled"] and levels:
                    for uid in sorted(ids):
                        if uid in owners:
                            target = self.refs[uid]
                            raise Hold(f"Renderer PathID {target['path_id']} also belongs to enabled "
                                       f"LODGroup PathID {owners[uid]['path_id']} in {owners[uid]['file']}")
                        owners[uid] = ref
                    visible.update(levels[0]["renderer_ids"])
            except Exception as exc:
                self.issues.append(f"{label}: {error_text(exc)}")
        for renderer in renderers:
            uid = renderer["id"]
            if uid in members:
                renderer["lod_visible"] = uid not in owners or uid in visible
                renderer["enabled"] &= renderer["lod_visible"]
        # Membership alone does not make geometry visible: the renderer
        # component and its GameObject ancestor chain must also be enabled.
        # Otherwise the thumbnail fallback would unhide geometry that remains
        # hidden in the saved LOD asset.
        if groups and renderers and not any(r["enabled"] for r in renderers):
            self.issues.append("No initially visible LOD level 0 or independent source renderer "
                               "is available for a static thumbnail")
        return groups

    def original_animations(self):
        for comp, node in self.animators:
            try:
                obj = self.graph.get(comp)
                if obj.m_Avatar:
                    self.target(comp, "avatar", obj.m_Avatar, "Avatar")
                if obj.m_HasTransformHierarchy is False:
                    self.issues.append("Animator uses an optimized Transform hierarchy")
                if obj.m_Controller:
                    self.controller_clips(comp, node, obj)
            except Exception as exc:
                self.issues.append(f"Animator: {error_text(exc)}")
        for comp, node in self.legacy:
            try:
                obj = self.graph.get(comp)
                clips = {}
                for pointer in legacy_clip_pointers(obj):
                    clip = self.graph.resolve(pointer, "AnimationClip", origin=comp, relation="legacy_clip")
                    clips[self.graph.identity(clip)] = clip
                for reader in (clips[uid] for uid in sorted(clips)):
                    clip_id = self.link(comp, "legacy_clip", reader)
                    self.used_clips.add(clip_id)
                    self.action(reader, clip_id, node, comp)
            except Exception as exc:
                self.issues.append(f"Animation: {error_text(exc)}")

    def controller_clips(self, component, root_id, animator):
        override_controller, reader = controller_assets(self.graph, animator.m_Controller)
        self.link(component, "controller", override_controller or reader)
        overrides = {}
        if override_controller is not None:
            original_ids = set()
            for override in self.graph.get(override_controller).m_Clips or []:
                original, original_id = self.target(override_controller, "m_OriginalClip", override.m_OriginalClip,
                                                    "AnimationClip")
                # A repeated original does not prove which replacement (or
                # unoverridden take) the controller actually selects.
                if original_id in original_ids:
                    raise Hold(f"AnimatorOverrideController PathID {override_controller.path_id} has duplicate "
                               f"override for original AnimationClip PathID {original.path_id}")
                original_ids.add(original_id)
                self.used_clips.add(original_id)
                if override.m_OverrideClip:
                    clip, clip_id = self.target(override_controller, "m_OverrideClip", override.m_OverrideClip, "AnimationClip")
                    self.used_clips.add(clip_id)
                    overrides[original_id] = (clip, clip_id)
            self.link(override_controller, "base_controller", reader)
        takes = {}
        for pointer in self.graph.get(reader).m_AnimationClips or []:
            clip, clip_id = self.target(reader, "controller_clip", pointer, "AnimationClip")
            self.used_clips.add(clip_id)
            effective, effective_id = overrides.get(clip_id, (clip, clip_id))
            takes[effective_id] = effective
        omitted = []
        validated = False
        for clip_id, clip in takes.items():
            if animator.m_HasTransformHierarchy is False:
                continue
            try:
                self.action(clip, clip_id, root_id, component)
                validated = True
            except UnboundPackedTake as exc:
                omitted.append({
                    "name": exc.name, "source": self.refs[clip_id], "owner": self.refs[root_id],
                    "owner_component": self.refs[self.graph.identity(component)],
                    "unmatched_bindings": exc.bindings, "playback_validation": "not_run",
                    "reason": str(exc),
                })
            except Exception as exc:
                source = self.graph.reference(clip)
                self.issues.append(f"{source['file']} PathID {source['path_id']}: {error_text(exc)}")
        for take in omitted:
            ref = take["source"]
            if validated:
                self.omitted_source_actions.append(take)
            else:
                self.issues.append(f"{ref['file']} PathID {ref['path_id']}: {take['reason']}; "
                                   "no independently bound take remains for this Animator")

    def packed_action(self, clip, clip_id, root_id, component=None):
        muscle = clip.m_MuscleClip
        if clip.m_Events:
            raise Hold(f"Clip {clip.m_Name!r} has Unity event callbacks")
        if clip.m_HasMotionFloatCurves or muscle.m_Mirror:
            raise Hold(f"Clip {clip.m_Name!r} uses motion float curves or mirroring")
        generic_root = bool(clip.m_HasGenericRootTransform)
        if not math.isfinite(muscle.m_CycleOffset):
            raise Hold(f"Clip {clip.m_Name!r} has a non-finite loop cycle offset")
        unqualified_loop = muscle.m_CycleOffset or (muscle.m_LoopTime and muscle.m_LoopBlend)
        duration, decoded = packed_channels(clip)
        unmapped = []
        if generic_root:
            # Diagnostic only: the exact serialized local Euler track on an
            # Animator's root is not its Unity-evaluated root motion.
            root_reason = f"Clip {clip.m_Name!r} uses unverified generic root motion"
            root_curves = [(target, keys) for target, keys in decoded
                           if (target.typeID or target.classID) == 4 and not target.path and target.attribute == 4]
            if len(root_curves) != 1:
                raise Hold(root_reason)
            if len(decoded) > 1:
                # Ensure the other records are only native scalar channels on
                # the same, unique source MeshRenderer. Preserve their raw IDs
                # but not their values or any guessed material meaning.
                renderers = [item["id"] for item in self.nodes[root_id]["renderers"]
                             if self.refs[item["id"]]["class"] == "MeshRenderer"]
                if len(renderers) != 1:
                    raise Hold(root_reason)
                attributes = set()
                for target, keys in decoded:
                    if target is root_curves[0][0]:
                        continue
                    attribute = target.attribute & 0xffffffff
                    if ((target.typeID or target.classID) != 23 or target.path or target.customType != 22
                            or target.script or target.isPPtrCurve or target.isIntCurve
                            or len(keys) != 1 or attribute in attributes):
                        raise Hold(root_reason)
                    attributes.add(attribute)
                    unmapped.append({"renderer": renderers[0], "class_id": 23,
                                     "custom_type": 22, "attribute": f"0x{attribute:08x}"})
            decoded = root_curves
        children = defaultdict(list)
        for uid, node in self.nodes.items():
            children[node["parent"]].append((uid, node["name"]))
        paths = defaultdict(list)
        paths[0].append((root_id, "", True))
        stack = [(root_id, "", True)]
        while stack:
            parent, prefix, parent_valid = stack.pop()
            for uid, name in children[parent]:
                path = f"{prefix}/{name}" if prefix else name
                valid = parent_valid and bool(name) and "/" not in name
                # Keep ambiguous aliases in the lookup so they cannot be
                # mistaken for a wholly unrelated/unbound packed take.
                paths[crc32(path.encode("utf-8"))].append((uid, path, valid))
                stack.append((uid, path, valid))

        unbound = {}
        # Only an entirely unbound, otherwise supported Transform take can be
        # omitted. A partial, ambiguous, or runtime-dependent take remains HOLD.
        if not unqualified_loop and not generic_root:
            for target, _ in decoded:
                kind = target.typeID or target.classID
                path_hash = target.path & 0xffffffff
                prop, _ = TRANSFORM_BINDINGS.get(target.attribute, (None, 1))
                custom_types = PACKED_EULER_MODES if prop == "rotation_euler" else (0,)
                key = (path_hash, target.attribute)
                if (kind != 4 or target.isPPtrCurve or target.isIntCurve or target.script
                        or prop is None or target.customType not in custom_types
                        or paths[path_hash] or key in unbound):
                    break
                unbound[key] = {"path_hash": f"0x{path_hash:08x}", "attribute": target.attribute,
                                "custom_type": target.customType, "property": prop}
            else:
                if unbound:
                    raise UnboundPackedTake(clip.m_Name, list(unbound.values()))

        curves, edges, targets = [], [], set()
        for target, keys in decoded:
            kind = target.typeID or target.classID
            path_hash = target.path & 0xffffffff
            if kind == 95:
                # Unity ClassID identifies the component, not the runtime property.
                raise Hold(f"Clip {clip.m_Name!r} has unsupported packed binding class 95 (Animator), "
                           f"attribute {target.attribute}, path 0x{path_hash:08x}, custom type "
                           f"{target.customType}; Unity runtime target and playback are not verified")
            if kind not in {1, 4, 137} or target.isPPtrCurve or target.isIntCurve or target.script:
                raise Hold(f"Clip {clip.m_Name!r} has unsupported packed binding class {kind}, "
                           f"attribute {target.attribute}, path 0x{path_hash:08x}")
            matches = paths[path_hash]
            if len(matches) != 1:
                raise Hold(f"Clip {clip.m_Name!r} path 0x{path_hash:08x} matches {len(matches)} Transforms "
                           "under its source Animator")
            node, source_path, valid = matches[0]
            if not valid:
                raise Hold(f"Clip {clip.m_Name!r} path 0x{path_hash:08x} matches ambiguous hierarchy "
                           "path segments under its source Animator")
            if kind == 1:
                if (target.attribute & 0xffffffff != crc32(b"m_IsActive") or target.customType != 0
                        or node == root_id or len(keys) != 1
                        or any(key[1] not in (0., 1.) or key[2] or key[3] or key[5]
                               or (i < len(keys[0])-1 and key[4] != "CONSTANT"
                                   and key[1] != keys[0][i+1][1])
                               for i, key in enumerate(keys[0]))):
                    raise Hold(f"Clip {clip.m_Name!r} uses unsupported non-binary or root activation")
                # Only static visual descendants; disabling an Animator or a skinned/effect owner
                # requires a separate Unity-runtime adapter.
                pending = [node]
                while pending:
                    uid = pending.pop()
                    if any(owner == uid for _, owner in self.animators + self.legacy):
                        raise Hold("Activation subtree contains its own animation component")
                    if any(r["skin"] or r.get("line") or self.meshes[r["mesh"]].get("blend_shapes")
                           for r in self.nodes[uid]["renderers"]):
                        raise Hold("Activation of skinned, morph, or effect geometry needs separate validation")
                    pending.extend(child for child, _ in children[uid])
                keys = [[[key[0], key[1], 0., 0., "CONSTANT", 0.] for key in keys[0]]]
                prop = "activation"
                binding = {"node": node, "path": prop}
                destination, relation = node, f"m_IsActive:{source_path}"
            elif kind == 4:
                prop, _ = TRANSFORM_BINDINGS.get(target.attribute, (None, 1))
                custom_types = PACKED_EULER_MODES if prop == "rotation_euler" else (0,)
                if prop is None or target.customType not in custom_types:
                    raise Hold(f"Clip {clip.m_Name!r} uses unsupported Transform attribute {target.attribute}, "
                               f"custom type {target.customType}")
                binding = {"node": node, "path": prop}
                if prop == "rotation_euler":
                    binding["rotation_order"] = PACKED_EULER_MODES[target.customType]
                destination, relation = node, f"{prop}:{source_path}"
            else:
                shape_hash = target.attribute & 0xffffffff
                shapes = [(renderer["id"], shape["name"]) for renderer in self.nodes[node]["renderers"]
                          for shape in self.meshes[renderer["mesh"]]["blend_shapes"] if shape["hash"] == shape_hash]
                if len(shapes) != 1 or target.customType not in {0, 20}:
                    raise Hold(f"Clip {clip.m_Name!r} blend shape 0x{shape_hash:08x} matches "
                               f"{len(shapes)} channels on source path {source_path!r}")
                destination, shape_name = shapes[0]
                prop = f"blendShape.{shape_name}"
                binding = {"renderer": destination, "shape": shape_hash, "path": prop}
                relation = f"{prop}:{source_path}"
            if (destination, prop) in targets:
                raise Hold(f"Clip {clip.m_Name!r} binds {prop!r} twice on {source_path!r}")
            targets.add((destination, prop))
            curves.append(binding | {"channels": keys})
            edges.append({"from": clip_id, "link": relation, "to": destination})
        action = {
            "id": clip_id, "name": clip.m_Name, "owner": root_id, "encoding": "packed",
            "wrap": 2 if muscle.m_LoopTime else 1, "duration": duration,
            "sample_rate": clip.m_SampleRate, "curves": curves,
        }
        if unqualified_loop or generic_root:
            # Proven authored curves do not qualify Unity's runtime loop
            # correction or root motion. Do not enqueue these Blender jobs.
            reasons = []
            if unqualified_loop:
                reasons.append("a loop cycle offset or loop pose blending")
            if generic_root:
                reasons.append("a generic root Transform requiring Unity root-motion evaluation")
            if unmapped:
                reasons.append("unmapped MeshRenderer scalar bindings")
            reason = f"Clip {clip.m_Name!r} uses " + " and ".join(reasons)
            loop_settings = {"loop_time": bool(muscle.m_LoopTime),
                             "loop_pose_blend": bool(muscle.m_LoopBlend),
                             "cycle_offset": muscle.m_CycleOffset}
            held = action | {"hold_reason": reason, "source_loop_settings": loop_settings}
            if generic_root:
                held["source_generic_root_transform"] = True
            if unmapped:
                held["unmapped_source_bindings"] = unmapped
            if component is not None:
                held["owner_component"] = self.graph.identity(component)
            self.held_actions.append(held)
            self.edges.extend(edges)
            raise Hold(reason)
        self.edges.extend(edges)
        self.actions.append(action)

    def action(self, reader, clip_id, root_id, component=None):
        clip = self.graph.get(reader)
        if not clip.m_Legacy and clip.m_MuscleClipSize:
            self.packed_action(clip, clip_id, root_id, component)
            return
        unsupported = (
            "m_CompressedRotationCurves", "m_EulerCurves",
            "m_FloatCurves", "m_PPtrCurves", "m_Events", "m_MuscleClipSize",
            "m_HasMotionFloatCurves", "m_HasGenericRootTransform", "m_Compressed",
        )
        # Parse the raw record too. Older UnityPy class variants can omit optional fields.
        raw = reader.parse_as_dict()
        if not (raw.get("m_Legacy") or raw.get("m_AnimationType") == 1) or any(raw.get(key) for key in unsupported):
            raise Hold(f"Clip {clip.m_Name!r} uses unsupported legacy curves or events")
        wrap = clip.m_WrapMode
        if wrap == 0 and component is not None and component.type.name == "Animation":
            # A Default clip inherits the serialized legacy Animation state.
            wrap = self.graph.get(component).m_WrapMode
        if wrap not in {0, 1, 2, 8}:
            raise Hold(f"Clip {clip.m_Name!r} has unsupported wrap mode {wrap}")
        children = defaultdict(list)
        for uid, spec in self.nodes.items():
            children[spec["parent"]].append((spec["name"], uid))
        bindings = {}
        for prop, curves in (("location", raw["m_PositionCurves"]), ("scale", raw["m_ScaleCurves"]),
                             ("rotation_quaternion", raw.get("m_RotationCurves", []))):
            for curve in curves:
                node = root_id
                if curve["path"]:
                    for name in curve["path"].split("/"):
                        matches = [uid for label, uid in children[node] if label == name]
                        if len(matches) != 1:
                            raise Hold(f"Clip {clip.m_Name!r} has an ambiguous or missing path {curve['path']!r}")
                        node = matches[0]
                key = (node, prop)
                if key in bindings:
                    raise Hold(f"Clip {clip.m_Name!r} binds {prop} twice on one Transform")
                animation = curve["curve"]
                if any(animation[mode] not in {0, 2} for mode in ("m_PreInfinity", "m_PostInfinity")):
                    raise Hold(f"Clip {clip.m_Name!r} uses unsupported curve extrapolation")
                keys = []
                for sample in animation["m_Curve"]:
                    time = sample["time"]
                    if (not math.isfinite(time) or time < 0 or (keys and time <= keys[-1][0])
                            or sample.get("weightedMode", 0)):
                        raise Hold(f"Clip {clip.m_Name!r} has unsupported key timing or weights")
                    names = "xyzw" if prop == "rotation_quaternion" else "xyz"
                    value, incoming, outgoing = (values(sample[field], names) for field in ("value", "inSlope", "outSlope"))
                    if prop == "rotation_quaternion":
                        if (not math.isclose(sum(v*v for v in value), 1., abs_tol=.002)
                                or any(incoming) or any(outgoing)
                                or (keys and sum(a*b for a,b in zip(keys[-1][1], value, strict=True)) < 0)):
                            raise Hold(f"Clip {clip.m_Name!r} quaternion curve needs verified nonzero tangents or sign handling")
                    keys.append([time, value, incoming, outgoing])
                if not keys:
                    raise Hold(f"Clip {clip.m_Name!r} has an empty Transform curve")
                bindings[key] = keys
                self.edges.append({"from": clip_id, "link": f"{prop}:{curve['path']}", "to": node})
        if not bindings:
            raise Hold(f"Clip {clip.m_Name!r} has no supported Transform curves")
        if wrap == 2:
            ranges = {(keys[0][0], keys[-1][0]) for keys in bindings.values()}
            start, end = next(iter(ranges))
            if len(ranges) != 1 or start != 0 or end <= start:
                raise Hold(f"Looping clip {clip.m_Name!r} has different curve ranges")
        self.actions.append({
            "id": clip_id, "name": clip.m_Name, "owner": root_id,
            "wrap": wrap, "sample_rate": clip.m_SampleRate,
            "duration": max(keys[-1][0] for keys in bindings.values()),
            "curves": [
                {"node": node, "path": prop, "channels": [
                    [[t, v[i], a[i], b[i], "BEZIER", 0.] for t, v, a, b in keys] for i in range(4)
                ]} if prop == "rotation_quaternion" else {"node": node, "path": prop, "keys": keys}
                for (node, prop), keys in bindings.items()
            ],
        })

    def decorative_shadow_previews(self, renderers, lod_groups):
        if not self.shadow_candidates:
            return []
        reasons = []
        lod_ids = {rid for group in lod_groups for level in group["levels"] for rid in level["renderer_ids"]}
        bone_ids = {edge["to"] for edge in self.edges
                    if edge["link"] == "root_bone" or edge["link"].startswith("bone[")}
        # Unsupported animation or behaviours may point to the candidate without
        # a complete binding graph. Do not read scripts or guess what they control.
        safe = (not self.issues and not self.animators and not self.legacy and (self.draft or not self.has_scripted_components)
                and any(item["enabled"] for item in renderers))
        for node_id, renderer_id, reason in self.shadow_candidates:
            node = self.nodes[node_id]
            owner = self.refs[node["game_object"]]
            renderer = self.refs[renderer_id]
            label = (f"{owner['file']} ShadowPlane GameObject PathID {owner['path_id']} "
                     f"MeshRenderer PathID {renderer['path_id']}")
            if not safe or renderer_id in lod_ids or node_id in bone_ids:
                self.issues.append(f"{label}: {reason}")
            else:
                reasons.append(f"{label}: omitted the isolated decorative renderer: {reason}")
                if self.draft:
                    self.draft.omit_component(renderer, node["name"])
        return reasons

    def extract(self, root):
        game_object = self.graph.resolve(self.graph.get(root).m_GameObject, "GameObject")
        self.link(game_object, "transform", root)
        self.visit(root)
        self.original_animations()
        rendered = [render for node in self.nodes.values() for render in node["renderers"]]
        lod_groups = self.lod_previews(rendered)
        for renderer in rendered:
            skin = renderer["skin"]
            if skin and not set(skin["bones"]) <= self.nodes.keys():
                self.issues.append("Skin bones reference Transforms outside this asset")
        if not rendered and not self.issues:
            self.issues.append("No reconstructable source mesh")
        if (any(b["path"] == "activation" for c in self.actions for b in c["curves"])
                and rendered and not any(r["enabled"] for r in rendered)):
            self.issues.append("Activation asset has no initially visible source renderer for the thumbnail")
        preview_reasons = self.decorative_shadow_previews(rendered, lod_groups)
        for take in self.omitted_source_actions:
            ref, owner = take["source"], take["owner_component"]
            preview_reasons.append(f"{ref['file']} PathID {ref['path_id']} not exported "
                                   f"(Animator PathID {owner['path_id']} in {owner['file']}): {take['reason']}")
        for group in lod_groups:
            if group.get("effect_renderer_ids"):
                continue
            ref = group["source"]
            visibility = ("Static level 0 visibility" if group["enabled"] and group["levels"]
                          else "Source renderer visibility")
            preview_reasons.append(f"{ref['file']} LODGroup PathID {ref['path_id']}: "
                                   f"{visibility} recorded for the preview. Unity camera transitions, "
                                   "cross-fading and culling have not been verified")
        for clip in self.actions:
            if clip.get("encoding") != "packed" and any(b["path"] == "rotation_quaternion" for b in clip["curves"]):
                source = self.refs[clip["id"]]
                preview_reasons.append(f"{source['file']} PathID {source['path_id']}: "
                                       "Legacy quaternion source keys and component curves preserved; "
                                       "Unity runtime interpolation has not been independently compared")
            if any(binding["path"] == "activation" for binding in clip["curves"]):
                source = self.refs[clip["id"]]
                preview_reasons.append(f"{source['file']} PathID {source['path_id']}: "
                                       "GameObject activation maps render visibility and evaluated viewport geometry; "
                                       "Unity runtime activation beyond visual geometry is not verified")
        for mesh_id in dict.fromkeys(renderer["mesh"] for renderer in rendered):
            mesh = self.meshes[mesh_id]
            if repeated := mesh.get("repeated_triangles"):
                if self.draft:
                    self.meshes[mesh_id] = self.draft.separate_faces(mesh, rendered)
                else:
                    self.issues.append(f"Mesh {mesh['name']!r} has {len(repeated)} repeated triangle(s) that "
                                       "Blender removes. Use --static-preview for a separate mesh draft")
            shading = sorted({kind for channel in mesh.get("blend_shapes", []) for frame in channel["frames"]
                              for kind in ("normal", "tangent") if frame[kind]})
            if shading:
                source = self.refs[mesh_id]
                preview_reasons.append(
                    f"{source['file']} Mesh PathID {source['path_id']}: Blender evaluates blend shape positions "
                    f"and stores source {' and '.join(shading)} deltas as mesh attributes"
                )
        bindings = [b for clip in self.actions for b in clip["curves"]]
        features = {
            "versions": sorted({ref["version"] for ref in self.refs.values()}),
            "shaders": sorted({material["shader"] for material in self.materials.values()}),
            "uv_layers": sorted({uv for mesh in self.meshes.values() for uv in mesh["uvs"]}),
            "images": bool(self.images), "skin": any(item["skin"] for item in rendered),
            "legacy_animation": any(clip.get("encoding") != "packed" for clip in self.actions),
            "packed_animation": any(clip.get("encoding") == "packed" for clip in self.actions),
            "blend_shapes": any(mesh["blend_shapes"] for mesh in self.meshes.values()),
            "line_renderer": any(render.get("line") for render in rendered),
            "cast_shadows_off": any(r.get("cast_shadows_mode") == SHADOW_CAST_OFF for r in rendered),
            "morph_only": any(r.get("morph_only") for r in rendered),
            "normal_w": any(mesh["normals"] and len(mesh["normals"][0]) == 4
                            for mesh in (self.meshes[r["mesh"]] for r in rendered)),
            "activation": any(b["path"] == "activation" for b in bindings),
            "shape_animation": any("renderer" in b for b in bindings),
            "legacy_quaternion": any(b["path"] == "rotation_quaternion" for clip in self.actions
                                     if clip.get("encoding") != "packed" for b in clip["curves"]),
            "streamed_jumps": any(key[5] for b in bindings for channel in b.get("channels", []) for key in channel),
            "loop": any(c["wrap"] == 2 and c["duration"] > 0 for c in self.actions),
            "clamp_forever": any(c["wrap"] == 8 for c in self.actions),
        }
        extended_uvs = {mesh_id: {name: len(rows[0]) for name, rows in self.meshes[mesh_id]["uvs"].items()
                                   if len(rows[0]) > 2} for mesh_id in sorted({item["mesh"] for item in rendered})}
        if extended_uvs := {mesh_id: channels for mesh_id, channels in extended_uvs.items() if channels}:
            features["uv_extra_components"] = extended_uvs
        if any(mesh.get("source_vertices") for mesh in self.meshes.values()):
            features["separated_triangles"] = True
        data = {
            "asset": self.entry, "nodes": list(self.nodes.values()), "meshes": self.meshes,
            "materials": self.materials, "images": self.images, "actions": self.actions,
            "dependencies": self.refs, "edges": self.edges, "features": features,
            "preview_reasons": preview_reasons,
        }
        if self.draft:
            if self.issues:
                raise Hold(self.issues[0])
            if not any(renderer["enabled"] for renderer in rendered):
                raise Hold("No visible mesh for a static preview")
            data["static_preview"] = self.draft.finish(self.materials)
            if not self.draft.omissions:
                raise Hold("No supported static omission applies to this root")
            features["static_preview"] = True
            preview_reasons.insert(0, "Static draft of a blocked source. Only the initial mesh appearance is included")
            preview_reasons.extend(dict.fromkeys(item["reason"] for item in self.draft.omissions))
        # Draft finalization may replace a live layer with a retained texture.
        # Require evidence for the graph that will actually be sent to Blender.
        features["material_checks"] = material_checks(self.materials)
        if self.held_materials:
            data["held_materials"] = self.held_materials
        if self.slot_errors:
            data["slot_errors"] = self.slot_errors
        if self.held_actions:
            data["held_actions"] = self.held_actions
        if self.omitted_source_actions:
            data["omitted_source_actions"] = self.omitted_source_actions
        if self.effects:
            data["effects"] = self.effects
        if lod_groups:
            data["lod_groups"] = lod_groups
        return data


class UnityCache:
    def __init__(self, graph, stage, index_only=False, material_preview=False):
        self.graph = graph
        self.stage = stage
        self.index_only = index_only
        self.material_preview = material_preview
        self.images = {}
        self.component_cache = {}
        self.mesh_streams = {}
        self.meshes = OrderedDict()
        self.mesh_size = 0
        self.shader_recipes = {}
        self.used_meshes = set()
        (stage / "images").mkdir()

    def remember_mesh(self, mesh):
        # Only immutable decoded arrays are shared. Visibility, slot order,
        # bone bindings and morph weights still belong to each renderer.
        cost = len(mesh["vertices"]) + len(mesh["faces"])
        limit = 600_000
        if cost > limit or mesh["blend_shapes"]:
            return
        while self.mesh_size + cost > limit:
            _, old = self.meshes.popitem(last=False)
            self.mesh_size -= len(old["vertices"]) + len(old["faces"])
        self.meshes[mesh["id"]] = mesh
        self.mesh_size += cost

    def components(self, game_object):
        key = id(game_object)
        if key not in self.component_cache:
            result = []
            for item in self.graph.get(game_object).m_Component:
                pointer = item[1] if isinstance(item, tuple) else item.component
                if pointer:
                    # ClassIDs identify renderers without executing or decoding MonoBehaviour scripts.
                    result.append(self.graph.resolve(pointer, origin=game_object, relation="component"))
            if len({id(component) for component in result}) != len(result):
                raise Hold(f"GameObject PathID {game_object.path_id} lists the same Unity component more than once")
            self.component_cache[key] = result
        return self.component_cache[key]

    def has_selected_dependency(self, components, selection):
        graph = self.graph
        kinds = {component.type.name for component in components}
        for component in components:
            kind = component.type.name
            pointers, target = (), ""
            try:
                if selection["Mesh"] and (kind == "SkinnedMeshRenderer" or kind == "MeshFilter" and "MeshRenderer" in kinds):
                    pointers, target = (graph.get(component).m_Mesh,), "Mesh"
                elif selection["Mesh"] and kind == "ParticleSystemRenderer":
                    renderer = graph.get(component)
                    pointers = tuple(getattr(renderer, field, None) for field in ("m_Mesh", "m_Mesh1", "m_Mesh2", "m_Mesh3"))
                    target = "Mesh"
                elif selection["AnimationClip"] and kind == "Animation":
                    pointers, target = legacy_clip_pointers(graph.get(component)), "AnimationClip"
                elif selection["AnimationClip"] and kind == "Animator":
                    controller_pointer = graph.get(component).m_Controller
                    if not controller_pointer:
                        continue
                    override, base = controller_assets(graph, controller_pointer)
                    pointers = list(graph.get(base).m_AnimationClips or [])
                    if override is not None:
                        for clip in graph.get(override).m_Clips or []:
                            pointers.extend((clip.m_OriginalClip, clip.m_OverrideClip))
                    target = "AnimationClip"
            except DISCOVERY_READ_ERRORS:
                # The selected package's main conversion reports malformed relationships.
                continue
            for pointer in pointers:
                if not pointer:
                    continue
                try:
                    if id(graph.resolve(pointer, target)) in selection[target]:
                        return True
                except Hold:
                    continue
        return False

    def texture(self, reader):
        uid = self.graph.identity(reader)
        if uid not in self.images:
            texture = copy(self.graph.get(reader))
            stream = texture.m_StreamData
            streamed = bool(stream and stream.path)
            length = stream.size if streamed else len(texture.image_data)
            try:
                if streamed:
                    payload, origin = self.graph.stream(
                        reader, stream.path, stream.offset, stream.size, index_only=self.index_only,
                    )
                    evidence = {"stream": origin, "stream_info": stream_info(stream.path, stream.offset, stream.size, payload)}
                else:
                    evidence = {"stream": None}
                validate_texture(texture, reader, length)
            except Hold as exc:
                raise Hold(f"{uid}: {exc}") from exc
            if streamed and not self.index_only:
                texture.image_data = payload
                texture.m_StreamData = None
            settings = texture.m_TextureSettings
            u = settings.m_WrapU if settings.m_WrapU is not None else settings.m_WrapMode
            v = settings.m_WrapV if settings.m_WrapV is not None else settings.m_WrapMode
            if self.index_only:
                self.images[uid] = {"id": uid, "name": texture.m_Name, "wrap": u if u == v else None, **evidence}
                return self.images[uid]
            size = [texture.m_Width, texture.m_Height]
            if texture.m_TextureFormat == TextureFormat.RGBAHalf:
                path = self.stage / "images" / f"{uid}.exr"
                write_rgba_half(path, texture, reader)
                alpha_mode = "CHANNEL_PACKED"
            elif texture.m_TextureFormat in PRECISION_LAYOUTS:
                path = self.stage / "images" / f"{uid}.exr"
                write_rgba_precision(path, texture, reader)
                alpha_mode = "CHANNEL_PACKED"
            else:
                image = texture.image
                if list(image.size) != size or not image.width or not image.height:
                    raise Hold(f"Texture {texture.m_Name!r} did not decode at the source dimensions")
                path = self.stage / "images" / f"{uid}.png"
                image.save(path, format="PNG")
                alpha_mode = "STRAIGHT"
            settings = texture.m_TextureSettings
            wrap_u = settings.m_WrapU if settings.m_WrapU is not None else settings.m_WrapMode
            wrap_v = settings.m_WrapV if settings.m_WrapV is not None else settings.m_WrapMode
            self.images[uid] = {
                "id": uid, "name": texture.m_Name, "path": path.relative_to(self.stage).as_posix(),
                "sha256": file_hash(path), "size": size, "wrap": wrap_u if wrap_u == wrap_v else None,
                "filter": settings.m_FilterMode, "color_space": texture.m_ColorSpace, **evidence,
                "alpha_mode": alpha_mode,
            }
        return self.images[uid]

    def atlas_sprite(self, reader, sprite):
        """Decode only proven full-size rectangular bindings, without UnityPy pointer fallback."""
        graph = self.graph
        atlas_reader = graph.resolve(sprite.m_SpriteAtlas, "SpriteAtlas")
        atlas = graph.get(atlas_reader)
        key = sprite.m_RenderDataKey
        rows = [data for candidate, data in atlas.m_RenderDataMap if candidate == key]
        if key is None or len(rows) != 1:
            raise Hold("Sprite render-data key must occur exactly once in its referenced atlas")
        if atlas.m_PackedSprites and sum(
            graph.resolve(pointer, "Sprite") is reader for pointer in atlas.m_PackedSprites
        ) != 1:
            raise Hold("Sprite membership does not match its referenced atlas")
        data = rows[0]
        if atlas.m_IsVariant or data.downscaleMultiplier != 1 or data.secondaryTextures:
            raise Hold("SpriteAtlas variant, rescale or secondary textures are not supported")
        # Only packed rectangles, with no rotation or reserved bits beyond mesh type.
        if (data.settingsRaw & ~64) != 3:
            raise Hold("SpriteAtlas packing is not a supported unrotated rectangle")
        for offset in (data.textureRectOffset, data.atlasRectOffset):
            if offset is not None and (offset.x != 0 or offset.y != 0):
                raise Hold("Trimmed or offset SpriteAtlas rectangles are not supported")
        x, y, w, h = values(data.textureRect, ("x", "y", "width", "height"))
        if (w, h) != (sprite.m_Rect.width, sprite.m_Rect.height) or any(
            v < 0 or v != int(v) for v in (x, y, w, h)
        ) or w == 0 or h == 0:
            raise Hold("SpriteAtlas rectangle is not a full-size integer pixel rectangle")
        x, y, w, h = map(int, (x, y, w, h))

        def load(pointer):
            source = graph.resolve(pointer, "Texture2D")
            info = self.texture(source)
            path = self.stage / info["path"]
            if path.suffix != ".png":
                raise Hold("SpriteAtlas requires a PNG-decodable Texture2D")
            with Image.open(path) as image:
                return source, image.copy()

        source, image = load(data.texture)
        if x + w > image.width or y + h > image.height:
            raise Hold("SpriteAtlas rectangle extends beyond the declared texture")
        # Staged Texture2D PNGs are top-down; Unity SpriteAtlas textureRect is bottom-up.
        box = (x, image.height - y - h, x + w, image.height - y)
        meta = {
            "atlas_id": graph.identity(atlas_reader), "texture_id": graph.identity(source),
            "size": [w, h], "texture_rect": [x, y, w, h],
        }
        result = image.crop(box).convert("RGBA")
        if data.alphaTexture:
            alpha_source, alpha = load(data.alphaTexture)
            if alpha.size != image.size:
                raise Hold("SpriteAtlas separate alpha texture dimensions differ")
            result.putalpha(alpha.crop(box).convert("RGB").getchannel("R"))
            meta["alpha_texture_id"] = graph.identity(alpha_source)
        return result, meta

    def export_file(self, reader):
        graph = self.graph
        entry = graph.object_record(reader, scope=FILE_TYPES[reader.type.name])
        item = graph.get(reader)
        kind = reader.type.name
        if kind == "Texture2D":
            image = self.texture(reader)
            return entry | {
                "staged_file": image["path"], "file_meta": {key: value for key, value in image.items() if key != "path"},
                "status": "FILE",
            }
        suffix = ".png"
        stream = None
        receipt = {}
        if kind == "AudioClip":
            if item.m_AudioData:
                data = bytes(item.m_AudioData)
            elif item.m_Resource and item.m_Resource.m_Source:
                res = item.m_Resource
                data, stream = graph.stream(reader, res.m_Source, res.m_Offset, res.m_Size)
                receipt["stream_info"] = stream_info(res.m_Source, res.m_Offset, res.m_Size, data)
            else:
                raise Hold("AudioClip has no original payload")
            suffix = audio_suffix(data)
            meta = {"stream": stream, **receipt, "channels": item.m_Channels, "sample_rate": item.m_Frequency,
                    "seconds": item.m_Length, "subsound_index": item.m_SubsoundIndex}
        elif kind == "Font":
            data = bytes(item.m_FontData)
            signatures = {b"OTTO": ".otf", b"\x00\x01\x00\x00": ".ttf", b"true": ".ttf", b"ttcf": ".ttc"}
            suffix = signatures.get(data[:4])
            if not suffix or len(data) < 12:
                raise Hold("Font has no recognized original font payload")
            meta = {"font_names": item.m_FontNames}
        elif item.m_SpriteAtlas:
            image, meta = self.atlas_sprite(reader, item)
        else:
            # UnityPy's SpriteHelper resolves dependencies on its own and its cache keys
            # omit the serialized file identity. Use only explicit unambiguous references.
            if item.m_AtlasTags:
                raise Hold("SpriteAtlas tags alone do not identify an unambiguous atlas")
            if any(len(items) > 1 for items in (*graph.serialized.values(), *graph.resources.values())):
                raise Hold("Sprite has potentially ambiguous serialized or streamed dependencies")
            source = graph.resolve(item.m_RD.texture, "Texture2D")
            source_size = self.texture(source)["size"]
            # For rectangular render data, Pillow would silently pad outside
            # the texture or round fractional coordinates. Neither is source data.
            if item.m_RD.settingsRaw & 0b10:  # SpriteSettings.packingMode == Rectangle
                rect = values(item.m_RD.textureRect, ("x", "y", "width", "height"))
                if any(not math.isfinite(v) or v < 0 or v != int(v) for v in rect):
                    raise Hold("Sprite rectangle must use non-negative integer pixel coordinates")
                x, y, w, h = rect
                if not w or not h or x + w > source_size[0] or y + h > source_size[1]:
                    raise Hold("Sprite rectangle is empty or extends beyond the declared texture")
            alpha = None
            if item.m_RD.alphaTexture:
                alpha = graph.resolve(item.m_RD.alphaTexture, "Texture2D")
                self.texture(alpha)
            item.assets_file._cache.clear()
            image = item.image
            meta = {"texture_id": graph.identity(source), "size": list(image.size)}
            if alpha:
                meta["alpha_texture_id"] = graph.identity(alpha)
        path = self.stage / "files" / f"{entry['id']}{suffix}"
        if kind == "Sprite":
            image.save(path, format="PNG")
        else:
            path.write_bytes(data)
        meta["sha256"] = file_hash(path)
        return entry | {"staged_file": path.relative_to(self.stage).as_posix(), "file_meta": meta, "status": "FILE"}


def source_action_evidence(spec):
    """Summarize successfully bound source actions without asserting playback."""
    refs = spec["dependencies"]
    nodes = {node["id"]: node for node in spec["nodes"]}
    summaries = []
    for action in [*spec["actions"], *spec.get("held_actions", ())]:
        tracks = []
        held = "hold_reason" in action
        for binding in action["curves"]:
            uid = binding.get("node") or binding["renderer"]
            prop = binding["path"]
            track = {"target": refs[uid], "property": prop}
            if uid in nodes:
                track["target_name"] = nodes[uid]["name"]
            if prop == "activation":
                track["target_game_object"] = refs[nodes[uid]["game_object"]]
                keys = []
                # Repeated identical state samples add no new transition evidence.
                for time, value, *_ in binding["channels"][0]:
                    enabled = bool(value)
                    if not keys or keys[-1][1] != enabled:
                        keys.append([time, enabled])
                track["activation_keys"] = keys
            if held:
                samples = []
                for time in sorted({0., action["duration"] / 2, action["duration"]}):
                    try:
                        value = [channel_sample(channel, time) for channel in binding["channels"]]
                    except ArithmeticError:
                        break
                    if not all(map(math.isfinite, value)):
                        break
                    samples.append({"time_seconds": time, "value": value})
                else:
                    track["authored_samples"] = samples
            tracks.append(track)
        summary = {
            "name": action["name"], "source": refs[action["id"]], "owner": refs[action["owner"]],
            "encoding": action.get("encoding", "legacy"), "duration": action["duration"],
            "sample_rate": action["sample_rate"], "wrap": action["wrap"], "bindings": tracks,
        }
        if held:
            summary.update(playback_validation="not_run", hold_reason=action["hold_reason"],
                           source_loop_settings=action["source_loop_settings"])
            if action.get("owner_component") in refs:
                summary["owner_component"] = refs[action["owner_component"]]
            if action.get("source_generic_root_transform"):
                summary["source_generic_root_transform"] = True
            if unmapped := action.get("unmapped_source_bindings"):
                summary["source_binding_coverage"] = {"proven": len(tracks), "unmapped": len(unmapped)}
                summary["unmapped_source_bindings"] = [
                    item | {"renderer": refs[item["renderer"]]} for item in unmapped
                ]
        summaries.append(summary)
    return summaries


def _find_named_dependencies(graph, selected, filter_read_error):
    """Find selected mesh/clip names independently of their owning GameObject."""
    selection = {"Mesh": set(), "AnimationClip": set()}
    for reader in graph.readers:
        kind = reader.type.name
        if kind in selection:
            try:
                if selected(graph.object_record(reader)):
                    selection[kind].add(id(reader))
            except DISCOVERY_READ_ERRORS as exc:
                filter_read_error(reader, exc)
    return selection


def _native_asset_output(entry, spec, issues, stage, index_only):
    """Finalize an inspected hierarchy without conflating source and build proof."""
    entry = entry | native_evidence(spec)
    if issues:
        if spec["actions"] or spec.get("held_actions"):
            entry = entry | {"source_actions": source_action_evidence(spec)}
        return entry | {"status": "HOLD", "reasons": sorted(set(issues)),
                        "dependencies": spec["dependencies"], "edges": spec["edges"]}

    if not index_only:
        path = stage / "specs" / f"{entry['id']}.json"
        dump(path, spec)
    status = {"status": "SOURCE_PASS"} if index_only else {
        "status": "BUILD", "spec": path.relative_to(stage).as_posix(),
    }
    result = entry | status | {
        "features": spec["features"], "dependencies": spec["dependencies"], "edges": spec["edges"],
        "material_approximations": material_approximations(spec["materials"]),
    }
    if not index_only:
        result["content_sha256"] = file_hash(path)
    return result


def _static_variant(graph, cache, root, original, stage, index_only):
    # Traverse from scratch, with no playback bindings or effect material
    # state inherited from the held attempt. Keep the original trace intact.
    entry = {key: original[key] for key in ("name", "source", "container", "category", "category_basis")}
    entry.update(id=draft_id(original["id"]), name=original["name"] + " · Static")
    draft = StaticDraft(original["id"])
    package = Package(graph, cache, entry, draft=draft)
    trace = graph.reference_trace
    graph.reference_trace = ReferenceTrace(graph.sources)
    try:
        spec = package.extract(root)
        if package.issues:
            raise Hold(package.issues[0])
        entry = entry | {"static_preview": spec["static_preview"], "preview_reasons": spec["preview_reasons"]}
        if spec.get("lod_groups"):
            entry["lod_groups"] = spec["lod_groups"]
        result = _native_asset_output(entry, spec, [], stage, index_only)
        graph.reference_trace.attach([result], 0)
        return result
    finally:
        graph.reference_trace = trace


def extract(root, stage, detected, only=None, selected_file=None, *, index_only=False, material_preview=False,
            category_overrides=None, asset_id=None, scene_exclusions=None, static_preview=False):
    names = detected["unity-native"] + detected.get("unity-resource", [])
    options = {"category_overrides": category_overrides} if category_overrides else {}
    if scene_exclusions:
        options["scene_exclusions"] = scene_exclusions
    graph = UnityGraph(root, names, **options)
    cache = UnityCache(graph, stage, index_only, material_preview or static_preview)
    (stage / "files").mkdir()
    (stage / "specs").mkdir()
    readers = sorted(graph.readers, key=lambda reader: (*graph.sources[reader.assets_file], reader.path_id))
    if selected_file:
        readers = [reader for reader in readers if graph.sources[reader.assets_file][0] == selected_file]
    entries = []
    clip_ids = set()
    traversed = set()
    term = only.casefold() if only else ""
    targets = {asset_id} if isinstance(asset_id, str) else set(asset_id or ())

    def selected(entry):
        return not term or term in " ".join([entry["name"], *entry["container"]]).casefold()

    def filter_read_error(reader, exc):
        ref = graph.reference(reader)
        graph.input_diagnostics.append({
            "source": ref["file"], "code": "incomplete_unity_filter_discovery",
            "reason": f"--only could not determine a match for {ref['class']} PathID "
                      f"{ref['path_id']}: {error_text(exc)}",
            "evidence": ref,
        })

    selection = _find_named_dependencies(graph, selected, filter_read_error) if term else {}
    has_named_dependencies = any(selection.values())

    for reader in readers:
        if reader.type.name not in {"Transform", "RectTransform"}:
            continue
        matched = not term and not asset_id
        entry = None
        start = len(entries)
        trace = None
        try:
            trans = graph.get(reader)
            if trans.m_Father:
                continue
            trace = graph.reference_trace = ReferenceTrace(graph.sources)
            obj_reader = graph.resolve(trans.m_GameObject, "GameObject", origin=reader, relation="game_object")
            uid = graph.identity(obj_reader)
            if targets and uid not in targets and not (static_preview and draft_id(uid) in targets):
                continue
            entry = graph.object_record(obj_reader)
            matched = selected(entry)
            # Complete root discovery includes roots whose first mesh is on a descendant.
            stack = [reader]
            visited = set()
            useful = False
            while stack:
                item = stack.pop()
                if id(item) in visited:
                    raise Hold("Unity Transform hierarchy has a cycle or a duplicate child")
                visited.add(id(item))
                transform = graph.get(item)
                gm = graph.resolve(transform.m_GameObject, "GameObject", origin=item, relation="game_object")
                if not matched:
                    matched = selected(graph.object_record(gm))
                components = cache.components(gm)
                useful |= any(comp.type.name in SELECTABLE_COMPONENTS for comp in components)
                if not matched and has_named_dependencies:
                    # Name filtering deliberately ignores unresolved speculative
                    # links. Only record diagnostics from actual asset inspection.
                    graph.reference_trace = None
                    try:
                        matched = cache.has_selected_dependency(components, selection)
                    finally:
                        graph.reference_trace = trace
                stack.extend(graph.resolve(child, origin=item, relation="child_transform")
                             for child in transform.m_Children or [])
            if not matched or not useful:
                continue
            traversed.update(visited)
            package = Package(graph, cache, entry)
            spec = package.extract(reader)
            if package.effects:
                entry = entry | {"effects": package.effects}
            if package.lights:
                entry = entry | {"source_lights": package.lights}
            if spec.get("lod_groups"):
                entry = entry | {"lod_groups": spec["lod_groups"]}
            if spec["preview_reasons"]:
                entry = entry | {"preview_reasons": spec["preview_reasons"]}
            if spec.get("omitted_source_actions"):
                entry = entry | {"omitted_source_actions": spec["omitted_source_actions"]}
            clip_ids.update(package.used_clips)
            original = _native_asset_output(entry, spec, package.issues, stage, index_only)
            if targets and uid not in targets and not package.issues:
                continue
            entries.append(original)
            if static_preview and package.issues:
                trace.attach(entries, start)
                trace = graph.reference_trace = None
                try:
                    draft = _static_variant(graph, cache, reader, entry, stage, index_only)
                except Exception as exc:
                    original["static_preview_error"] = error_text(exc)
                else:
                    original["static_preview_id"] = draft["id"]
                    entries.append(draft)
        except Exception as exc:
            if matched:
                fallback = entry or graph.object_record(reader, f"Transform {reader.path_id}")
                entries.append(fallback | {"status": "HOLD", "reasons": [error_text(exc)]})
            elif isinstance(exc, DISCOVERY_READ_ERRORS):
                filter_read_error(reader, exc)
            else:
                raise
        finally:
            graph.reference_trace = None
            if trace is not None:
                trace.attach(entries, start)

    for reader in readers:
        if asset_id:
            break
        kind = reader.type.name
        if kind not in (FILE_TYPES.keys() | UNSUPPORTED_TYPES.keys() | {"Mesh", "AnimationClip", "GameObject"}):
            continue
        start = len(entries)
        trace = graph.reference_trace = ReferenceTrace(graph.sources)
        try:
            entry = graph.object_record(reader, scope=FILE_TYPES.get(kind, UNSUPPORTED_TYPES.get(kind)))
            if not selected(entry):
                continue
            if kind in FILE_TYPES:
                if index_only and kind == "Texture2D":
                    image = cache.texture(reader)
                    entry["file_meta"] = {key: image[key] for key in ("stream", "stream_info") if key in image}
                entries.append(entry | {"status": "INDEXED"} if index_only else cache.export_file(reader))
            elif kind in UNSUPPORTED_TYPES:
                entries.append(entry | {"status": "HOLD", "reasons": [f"{kind} has no verified adapter"]})
            elif kind == "AnimationClip" and entry["id"] not in clip_ids:
                entries.append(entry | {"status": "HOLD", "reasons": ["No provable binding to a converted asset"]})
            elif index_only and kind == "AnimationClip":
                entries.append(entry | {"status": "INDEXED"})
            elif kind == "Mesh" and entry["id"] not in cache.used_meshes:
                entries.append(entry | {"status": "HOLD", "reasons": ["No verified renderer, material slots or pivot for this mesh"]})
            elif kind == "Mesh" and index_only and term:
                entries.append(entry | {"status": "INDEXED"})
            elif kind == "GameObject":
                comps = cache.components(reader)
                if any(r.type.name in SELECTABLE_COMPONENTS for r in comps) and not any(
                    id(r) in traversed for r in comps if r.type.name in {"Transform", "RectTransform"}
                ):
                    kind = "Renderer" if any(r.type.name in SELECTABLE_COMPONENTS - {"Light"} for r in comps) else "Light"
                    entries.append(entry | {"status": "HOLD", "reasons": [f"{kind} is outside a verified Transform hierarchy"]})
        except Exception as exc:
            fallback = graph.object_record(reader, f"{kind} {reader.path_id}", FILE_TYPES.get(kind))
            entries.append(fallback | {"status": "HOLD", "reasons": [error_text(exc)]})
        finally:
            graph.reference_trace = None
            trace.attach(entries, start)

    return {
        "entries": sorted(entries, key=lambda entry: (entry["category"], entry["name"].casefold(), entry["id"])),
        "inventory": dict(Counter(reader.type.name for reader in readers)),
        "unity_versions": sorted({str(serial.unity_version) for serial in graph.sources}),
        "errors": graph.errors,
        "input_diagnostics": [item for item in graph.input_diagnostics
                              if not selected_file or item["source"] == selected_file
                              or item["code"] in {UNITYFS_HEADER_REJECTED, UNITYFS_INTAKE_UNVERIFIED}],
        "input_evidence": sorted(
            (item for item in graph.input_evidence if not selected_file or item["source"] == selected_file),
            key=lambda item: item["source"],
        ),
    }
