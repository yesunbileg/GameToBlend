"""Independent, read-only player gate using pinned UnityPy, never a producer import.

Use this on a private host. The Blender check consumes its packet digest, not
the game directory. There is no dependency on the old v43 interpreter or data.
"""

import argparse
import io
import json
import math
import struct
import sys
import zlib
from collections import defaultdict
from pathlib import Path

import UnityPy
from PIL import Image, ImageChops
from UnityPy.files import SerializedFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from adapters.blender.rig_contract import (
    BUILD,
    check_delta,
    digest,
    read_packet,
    scalar_samples,
    take_set,
)
from examples.character_pilot.character_source import pack_transform, raw_shape_prefix
from game_direct_api.dots import asset_id, require
from game_direct_api.dots_v2 import digest as proof_digest

BUNDLES = (
    "base",
    "basecityofsun",
    "basespringfield",
    "springfield",
    "nonsceneenemiescityofsun",
    "aldaengine",
)


def f32(rows):
    return b"".join(struct.pack(f"<{len(v)}f", *v) for v in rows)


class Player:
    def __init__(self, root, rows):
        require(UnityPy.__version__ == "1.25.4", "version mismatch")
        self.files, self.hashes, self.images, self.peaks = {}, {}, {}, {}
        manifest = json.loads((ROOT / "docs/baseline.json").read_bytes())["files"]
        # Match the first-party manifest by checksum; never read a path
        # taken from an input packet, label, or a guessed bundle name.
        hashes = set()
        for row in rows:
            ctrl = row["controller"]
            refs = [row[k] for k in ("root", "renderer", "mesh", "animator", "avatar")]
            refs.extend([ctrl["source"], ctrl["override"]])
            refs.extend(c["source"] for c in take_set(row))
            refs.extend(s["mesh"] for s in row["surfaces"])
            for m in row["materials"].values():
                refs.extend([m["source"], m["shader"]])
                if m["palette"]:
                    refs.extend([m["palette"]["script"], m["palette"]["setter"]])
            refs.extend(im["source"] for im in row["images"].values())
            hashes.update(x["source_sha256"] for x in refs if x)
        prefix = "mognol/StreamingAssets/Standalone/Bundles/"
        supported = {
            e["path"]
            for e in manifest
            if e["sha256"] in hashes
            and e["path"].startswith(prefix)
            and not e["path"].endswith(".manifest")
        }
        require(len(supported) == len(hashes), "unrecognized actor bundle")
        for tail in sorted(supported | {prefix + name for name in BUNDLES}):
            (entry,) = [f for f in manifest if f["path"] == tail]
            path = root / tail
            require(
                path.resolve(strict=True) == path and path.stat().st_size == entry["size"], "file path"
            )
            raw = path.read_bytes()
            require(digest(raw) == entry["sha256"], "file digest")
            env = UnityPy.load(raw)
            for f in env.cabs.values():
                if not isinstance(f, SerializedFile):
                    continue
                require(
                    f.name not in self.files and f.unity_version == "2019.4.26f1", "serialized member"
                )
                self.files[f.name], self.hashes[f.name] = f, entry["sha256"]

    def uid(self, obj):
        name = obj.assets_file.name
        return asset_id(
            {
                "game_id": "wz2",
                "build_id": BUILD,
                "member": name,
                "source_sha256": self.hashes[name],
                "path_id": str(obj.path_id),
            }
        )

    def obj(self, ref):
        obj = self.files[ref["member"]].objects[int(ref["path_id"])]
        require(
            obj.class_id == ref["class_id"]
            and digest(obj.get_raw_data()) == ref["sha256"]
            and self.uid(obj) == ref["id"],
            "independent source identity",
        )
        return obj

    def edge(self, obj, pointer, kind):
        file = obj.assets_file
        if pointer.m_FileID:
            member = file.externals[pointer.m_FileID - 1].path.split("/")[-1]
            file = self.files[member]
        target = file.objects[pointer.m_PathID]
        require(target.type.name == kind, f"wrong reference class {kind}")
        return target

    def tree(self, row):
        root = self.obj(row["root"])
        table, parents = {}, {}
        for raw in row["nodes"]:
            tr = root.assets_file.objects[int(raw["path_id"])]
            key, t = self.uid(tr), tr.read()
            go = self.edge(tr, t.m_GameObject, "GameObject")
            owner = go.read()
            require(
                key not in table
                and key == raw["id"]
                and self.uid(go) == raw["owner_id"]
                and owner.m_Name == raw["name"]
                and sum(
                    (c.component.m_FileID, c.component.m_PathID) == (0, tr.path_id)
                    for c in owner.m_Component
                )
                == 1,
                "typed node owner",
            )
            for k, v in pack_transform(t).items():
                require(f32([raw[k]]) == f32([v]), "changed authored TRS")
            parent = raw["parent_id"]
            if parent is not None:
                require(
                    parent in table and self.uid(self.edge(tr, t.m_Father, "Transform")) == parent,
                    "source parent",
                )
                path = table[parent]["path"] + "/" + owner.m_Name
                active = table[parent]["active"] and owner.m_IsActive
            else:
                require(go is root and not table, "wrong root")
                path, active = owner.m_Name, owner.m_IsActive
            require(
                path == raw["path"] and bool(active) == raw["active"],
                "wrong transform path or activation",
            )
            table[key] = raw
            parents[key] = [self.uid(self.edge(tr, p, "Transform")) for p in t.m_Children]
        for key, children in parents.items():
            require(children == [k for k, v in table.items() if v["parent_id"] == key], "child order")
        # Source ancestors are intentionally separate from each character.
        tr = root.assets_file.objects[int(row["nodes"][0]["path_id"])]
        top = tr.read()
        for ancestor in row["ancestors"]["parents"]:
            parent = self.edge(tr, top.m_Father, "Transform")
            top = parent.read()
            owner = self.edge(parent, top.m_GameObject, "GameObject").read()
            require(
                parent.assets_file.name == ancestor["member"]
                and str(parent.path_id) == ancestor["path_id"]
                and owner.m_IsActive
                and sum(self.edge(parent, c, "Transform") is tr for c in top.m_Children) == 1,
                "broken source ancestry",
            )
            for k, v in pack_transform(top).items():
                require(f32([ancestor[k]]) == f32([v]), "changed placement TRS")
            tr = parent
        require(top.m_Father.m_PathID == 0, "incomplete source ancestry")
        return table

    def motion(self, row, nodes):
        ref, clip = row["controller"], row["clip"]
        animator = self.obj(row["animator"])
        a = animator.read()
        require(
            self.uid(self.edge(animator, a.m_GameObject, "GameObject")) == row["animator_owner_id"]
            and (
                not a.m_Avatar.m_PathID
                if row["schema"] == "gdatb.rigid-prop-source.v1"
                else self.edge(animator, a.m_Avatar, "Avatar") is self.obj(row["avatar"])
            )
            and a.m_ApplyRootMotion == row["apply_root_motion"]
            and a.m_Enabled,
            "Animator",
        )
        ctrl = self.obj(ref["source"])
        changes = {}
        if ref["override"]:
            start = self.edge(animator, a.m_Controller, "AnimatorOverrideController")
            require(start is self.obj(ref["override"]), "override controller")
            override = start.read()
            require(
                self.edge(start, override.m_Controller, "AnimatorController") is ctrl, "base controller"
            )
            for pair in override.m_Clips:
                k = self.uid(self.edge(start, pair.m_OriginalClip, "AnimationClip"))
                require(k not in changes, "ambiguous override")
                changes[k] = self.uid(self.edge(start, pair.m_OverrideClip, "AnimationClip"))
        else:
            require(
                self.edge(animator, a.m_Controller, "AnimatorController") is ctrl, "direct controller"
            )
        original = [self.uid(self.edge(ctrl, p, "AnimationClip")) for p in ctrl.read().m_AnimationClips]
        require(
            original == ref["originals"]
            and changes.keys() <= set(original)
            and [changes.get(k, k) for k in original] == row["clip_ids"],
            "authored controller order",
        )
        native = self.obj(clip["source"]).read()
        muscle = native.m_MuscleClip
        data = muscle.m_Clip.data
        require(
            native.m_Name == clip["name"]
            and native.m_SampleRate == clip["sample_rate"]
            and not native.m_Events
            and not native.m_HasGenericRootTransform
            and not native.m_HasMotionFloatCurves
            and not muscle.m_LoopBlend
            and not muscle.m_Mirror
            and muscle.m_LoopTime == clip["loop_time"]
            and muscle.m_StartTime == 0.0
            and muscle.m_StopTime == clip["stop"]
            and data.m_DenseClip.m_CurveCount == 0,
            "clip form and clock",
        )
        paths = defaultdict(list)
        prefix = nodes[row["animator_transform_id"]]["path"] + "/"
        for uid, item in nodes.items():
            if item["path"].startswith(prefix):
                paths[zlib.crc32(item["path"][len(prefix) :].encode())].append(uid)
        n = len(clip["bindings"])
        actual = native.m_ClipBindingConstant.genericBindings
        require(len(actual) == n + clip["opaque_count"], "binding count")
        offset = 0
        for b, ref in zip(actual[:n], clip["bindings"], strict=True):
            require(
                b.typeID == 4
                and not (b.customType or b.script or b.isPPtrCurve or b.isIntCurve)
                and paths[b.path] == [ref["node"]]
                and ref["crc32"] == b.path
                and b.attribute == ref["attribute"]
                and offset == ref["offset"],
                "clip target",
            )
            offset += 4 if b.attribute == 2 else 3
        # The seven optional identity Animator lanes follow the *variable*
        # number of TRS constants. Verify the partition independently of the
        # packet; an offset derived from a single profile fails on other takes.
        base = offset - data.m_StreamedClip.curveCount
        require(
            0 <= base and base + clip["opaque_count"] == len(data.m_ConstantClip.data),
            "TRS constant partition",
        )
        for i, b in enumerate(actual[n:]):
            require(
                (b.typeID, b.path, b.attribute, b.customType) == (95, 0, i + 7, 8)
                and data.m_ConstantClip.data[base + i] == float(i == 6),
                "opaque non-TRS constant",
            )
        stream = data.m_StreamedClip
        raw = struct.pack(f"<{len(stream.data)}I", *stream.data)
        values = [[] for _ in range(stream.curveCount)]
        sentinel = [None] * len(values)
        at, last = 0, -math.inf
        while at < len(raw):
            t, count = struct.unpack_from("<fi", raw, at)
            at += 8
            require(t > last and 0 <= count <= len(values), "ordered raw stream")
            for _ in range(count):
                k, *poly = struct.unpack_from("<i4f", raw, at)
                at += 20
                if last == -math.inf:
                    sentinel[k] = poly[-1]
                else:
                    values[k].append([t, *poly])
            last = t
        require(last == math.inf and at == len(raw), "stream endpoint")
        for i, native_terms in enumerate(values):
            require(
                native_terms == clip["streamed"][i]["keys"]
                and sentinel[i] == clip["streamed"][i]["initial"],
                "source cubic coefficients",
            )
        require(list(data.m_ConstantClip.data) == clip["constants"], "source constants")
        rate = 2 * native.m_SampleRate
        times = [i / rate for i in range(math.floor(muscle.m_StopTime * rate) + 1)]
        if times[-1] != muscle.m_StopTime:
            times.append(muscle.m_StopTime)
        require(times == clip["times"], "source sampling grid")
        predicted = clip["samples"] or scalar_samples(clip)
        for t, expected in zip(times, predicted, strict=True):
            sample = []
            for lane in values:
                if t >= lane[-1][0]:
                    sample.append(lane[-1][-1])
                    continue
                t0, a, b, c, y = next(v for v in reversed(lane) if v[0] <= t)
                d = t - t0
                sample.append(y + c * d + b * d * d + a * d * d * d)
            sample.extend(data.m_ConstantClip.data[: offset - len(sample)])
            require(
                len(sample) == offset
                and all(abs(x - y) < 1.0e-10 for x, y in zip(sample, expected, strict=True)),
                "independent source sample",
            )
        return len(times) * offset

    def skin(self, row, observed_defaults):
        renderer = self.obj(row["renderer"])
        d = renderer.read()
        require(
            [self.uid(self.edge(renderer, b, "Transform")) for b in d.m_Bones] == row["joint_ids"]
            and self.uid(self.edge(renderer, d.m_RootBone, "Transform")) == row["root_bone_id"],
            "source bone order",
        )
        mesh = self.edge(renderer, d.m_Mesh, "Mesh")
        require(mesh is self.obj(row["mesh"]), "skin source mesh")
        m = mesh.read()
        count = m.m_VertexData.m_VertexCount
        channel, matrix = raw_shape_prefix(mesh.get_raw_data(), count)
        weights = bytes(m.m_VertexData.m_DataSize)[-count * 32 :]
        require(
            digest(weights) == row["skin"]["vertex_records_sha256"]
            and digest(f32([v for b in matrix for v in b])) == row["skin"]["inverse_binds_sha256"]
            and list(d.m_BlendShapeWeights) == row["shape_weights"],
            "native influence/bind/shape data",
        )
        morph = row["morphs"]
        for ch, src in zip(channel, morph["channels"], strict=True):
            require(ch["name"] == src["name"] and ch["hash"] == src["name_hash"], "morph identity")
            (frame,) = ch["frames"]
            if any(d.m_BlendShapeWeights):
                weight = d.m_BlendShapeWeights[len(observed_defaults)]
                observed_defaults.append(
                    {"name": ch["name"], "weight": weight, "full": frame["weight"]}
                )
            test = morph["frames"][src["frame"]]
            first = test["first"]
            require(
                frame["weight"] == test["weight"]
                and frame["deltas"] == morph["deltas"][first : first + test["count"]],
                "morph deltas",
            )
        return count

    def surface(self, row, part):
        renderer = self.obj(part["renderer"])
        src = renderer.read()
        go = self.edge(renderer, src.m_GameObject, "GameObject")
        require(
            src.m_Enabled
            and self.uid(go) == part["owner_id"]
            and any(c.component.m_PathID == renderer.path_id for c in go.read().m_Component),
            "visible renderer owner",
        )
        if part["skinned"]:
            mesh = self.edge(renderer, src.m_Mesh, "Mesh")
        else:
            (filt,) = [
                go.assets_file.objects[c.component.m_PathID]
                for c in go.read().m_Component
                if go.assets_file.objects[c.component.m_PathID].type.name == "MeshFilter"
            ]
            mesh = self.edge(filt, filt.read().m_Mesh, "Mesh")
        require(mesh is self.obj(part["mesh"]), "part mesh")
        m = mesh.read()
        v = m.m_VertexData
        data = bytes(v.m_DataSize)
        n = v.m_VertexCount
        widths = defaultdict(int)
        for c in v.m_Channels:
            if c.dimension:
                require(c.format in (0, 10), "unexpected format")
                widths[c.stream] += c.dimension * 4
        for j, expected in [(0, part["positions"]), (1, part["normals"]), *enumerate(part["uv"], 4)]:
            c = v.m_Channels[j]
            start = sum((n * widths[i] + 15) & ~15 for i in range(c.stream)) + c.offset
            width = c.dimension * 4
            raw = b"".join(
                data[k : k + width]
                for k in range(start, start + n * widths[c.stream], widths[c.stream])
            )
            require(len(expected) == n and raw == f32(expected), f"channel {j}")
        (sub,) = m.m_SubMeshes
        fmt = "<3H" if m.m_IndexFormat == 0 else "<3I"
        faces = [
            [sub.baseVertex + x for x in f] for f in struct.iter_unpack(fmt, bytes(m.m_IndexBuffer))
        ]
        require(
            sub.firstByte == 0 and sub.indexCount == len(faces) * 3 and faces == part["faces"],
            "topology",
        )
        (ptr,) = src.m_Materials
        mat = self.edge(renderer, ptr, "Material")
        claim = row["materials"][part["material_id"]]
        require(mat is self.obj(claim["source"]), "source slot")
        raw = mat.read()
        require(self.edge(mat, raw.m_Shader, "Shader") is self.obj(claim["shader"]), "shader")
        for name, v in raw.m_SavedProperties.m_Colors:
            require(f32([[v.r, v.g, v.b, v.a]]) == f32([claim["colors"][name]]), "material color")
        for name, v in raw.m_SavedProperties.m_Floats:
            require(f32([[v]]) == f32([[claim["floats"][name]]]), "material float")
        if claim["palette"]:
            palette = claim["palette"]
            setter = self.obj(palette["setter"]).parse_as_dict()
            require(
                setter["m_Enabled"]
                and setter["useAwake"]
                and str(setter["m_GameObject"]["m_PathID"]) == row["root"]["path_id"]
                and str(setter["m_Script"]["m_PathID"]) == palette["script"]["path_id"]
                and [[v[c] for c in "rgba"] for v in setter["data"]] == palette["colors"],
                "source palette",
            )
        for prop, texenv in raw.m_SavedProperties.m_TexEnvs:
            if not texenv.m_Texture.m_PathID:
                continue
            tex = self.edge(mat, texenv.m_Texture, "Texture2D")
            identifier = self.uid(tex)
            evidence = claim["bindings"][prop]
            require(identifier == evidence["texture_id"], "slot texture")
            if not evidence["active"]:
                require(
                    prop == "_DissolveTexture"
                    and claim["kind"] == "worm"
                    and dict(raw.m_SavedProperties.m_Floats)["_DISSOLVE"] == 0.0,
                    "excluded active map",
                )
                continue
            img = row["images"][identifier]
            require(tex is self.obj(img["source"]), "texture id")
            if identifier not in self.images:
                source = tex.read()
                self.images[identifier] = digest(source.get_image_data())
                png = Image.open(io.BytesIO(bytes.fromhex(img["png_hex"])))
                require(
                    png.mode == "RGBA"
                    and png.size == (img["width"], img["height"])
                    and digest(png.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes())
                    == img["source_rgba_sha256"],
                    "PNG orientation or channels",
                )
                reference = source.image.convert("RGBA")
                require(
                    (img["format"], img["mips"]) == (source.m_TextureFormat, source.m_MipCount),
                    "texture metadata",
                )
                require(reference.size == png.size, "source image dimensions")
                diff = ImageChops.difference(png, reference)
                peaks = tuple(hi for _, hi in diff.getextrema())
                check_delta(img["format"], peaks)
                self.peaks[identifier] = peaks
            require(self.images[identifier] == img["payload_sha256"], "full payload")
        return n


def main():
    p = argparse.ArgumentParser()
    for key in ("source", "packet", "digest", "report"):
        p.add_argument(key)
    args = p.parse_args()
    rows = read_packet(args.packet, args.digest)
    source = Player(Path(args.source).resolve(strict=True), rows)
    proofs = []
    for r in rows:
        nodes = source.tree(r)
        if "additional_clips" in r:
            require(
                source.uid(source.obj(r["placement_root"])) == r["nodes"][0]["id"]
                and source.uid(source.obj(r["renderer_owner"])) == r["owner_id"],
                "typed placement or renderer owner",
            )
        motion = [
            {
                "clip_id": clip["source"]["id"],
                "points": len(clip["times"]),
                "scalars": source.motion(dict(r, clip=clip), nodes),
                "binding_sha256": proof_digest(clip["bindings"]),
            }
            for clip in take_set(r)
        ]
        source_defaults = []
        proofs.append(
            {
                "renderer_id": r["renderer_id"],
                "clip_id": r["clip"]["source"]["id"],
                "joints": len(r["joint_ids"]),
                "records": source.skin(r, source_defaults),
                "scalars": motion[0]["scalars"],
                "vertices": sum(source.surface(r, part) for part in r["surfaces"]),
            }
        )
        if source_defaults:
            proofs[-1]["source_morph_defaults"] = source_defaults
        if "additional_clips" in r:
            # Mirror fields whose values were independently checked against
            # source tree order, influence bytes and native stream bindings.
            proofs[-1].update(
                takes=motion,
                hierarchy_sha256=proof_digest(r["nodes"]),
                joint_order_sha256=proof_digest(r["joint_ids"]),
                morph_sha256=proof_digest(r["morphs"]),
                inverse_binds_sha256=r["skin"]["inverse_binds_sha256"],
                vertex_records_sha256=r["skin"]["vertex_records_sha256"],
                source_apply_root_motion=r["apply_root_motion"],
            )
    with Path(args.report).open("x") as out:
        json.dump(
            {
                "schema": "gdatb.rig-player-check.v1",
                "sha256": args.digest,
                "proofs": proofs,
                "source_max_rgba_delta": source.peaks,
                "runtime_verified": False,
            },
            out,
            sort_keys=True,
        )
    print("Player cross-check:", proofs)


if __name__ == "__main__":
    main()
