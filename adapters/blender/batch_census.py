"""Account for every row in the pinned local GDATB catalog, without building assets."""
import argparse
from collections import Counter
from hashlib import file_digest, sha256
from http.client import HTTPConnection, IncompleteRead
import json
import math
from pathlib import Path
import re
from urllib.parse import urlencode

if __package__:
    from . import proof_static as shaders
    from .proof_static import _digest, _graph, parse_json
else:
    import proof_static as shaders
    from proof_static import _digest, _graph, parse_json

DEPENDENCIES = {"builtin_mesh", "builtin_shader", "controller", "cubemap", "material",
                "mesh", "rig", "shader", "texture"}
CATALOG_ROUTES = {
    "action": ("HOLD", "requires exact rig and clip binding"),
    "audio": ("EXCLUDED", "not a Blender object"),
    "bank": ("EXCLUDED", "not a Blender object"),
    "model": ("HOLD", "requires a separate prefab/model assembly profile"),
    "prefab": ("HOLD", "requires a separate prefab/model assembly profile"),
}


class PageUnavailable(ValueError):
    """No trustworthy row content in this response."""


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _int(n, maximum):
    return type(n) is int and 0 <= n <= maximum


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _stable_asset(status, item):
    """Reconstruct the Rust AssetKey plus optional audio media discriminator."""
    path, member, media = item["path_id"], item["member"], item["media_id"]
    _check(isinstance(path, str) and re.fullmatch(r"0|-?[1-9][0-9]{0,18}", path)
           and -(1 << 63) <= int(path) < (1 << 63), "invalid signed asset path ID")
    _check(isinstance(member, str) and member and "\0" not in member, "invalid asset member")
    _check(media is None or _int(media, 2**32-1), "invalid asset media ID")
    key = dict(game_id=status["game"], build_id=status["build"],
               source_sha256=_digest(item["source_sha256"]), serialized_file=member,
               path_id=int(path))
    ident = sha256(_bytes([key, media])).hexdigest()
    _check(ident == _digest(item["id"]), "stable asset identity mismatch")
    _digest(item["sha256"])
    _check(_int(item["size"], 512 << 20), "invalid serialized asset size")
    return ident


PROFILES = ("all", "diffuse", "trainstation", "expanded")
SOURCE_FIELDS = ("source_sha256", "member", "path_id", "name", "sha256")
STATION = "BuildPlayer-TrainStation"


def _visual_proof(selection, ids, shader):
    """Keep ordered typed inputs apart from the per-placement transform."""
    by_id = {a["id"]: a for a in selection["linked"]}
    refs = []
    for role in ("mesh_id", "material_id", "shader_id", "texture_id", "emission_texture_id","ao_texture_id"):
        if role in ids:
            asset = by_id[ids[role]]
            refs.append([role, asset["id"], asset["source_sha256"], asset["sha256"]])
    dependency = sha256(_bytes(["gdatb-slot-v1", 0, refs])).hexdigest()
    tr = next(n for n in selection["objects"] if n["class_id"] == 4)
    renderer = next(n for n in selection["objects"] if n["class_id"] == 23)
    owner = selection["root"]
    transform = {k: tr["metadata"][k] for k in ("position", "rotation", "scale")}
    transform.update(id=tr["id"], path_id=tr["path_id"], parents=tr["initial_hierarchy"]["parents"])
    for item in (transform, *transform["parents"]):
        for name, n in (("position", 3), ("rotation", 4), ("scale", 3)):
            values = item[name]
            _check(type(values) is list and len(values) == n and all(
                   type(v) in (int, float) and math.isfinite(v) for v in values), "invalid placement")
    return dict(source_sha256=owner["source_sha256"], owner_path_id=owner["path_id"],
                renderer_path_id=renderer["path_id"], slot=0, transform=transform,
                shader_sha256=by_id[shader["id"]]["sha256"], dependencies=refs,
                dependency_sha256=dependency)


def _supplement(selection, tint):
    # Cheap exact prefilter before retrying the complete ordered graph verifier.
    # It does not establish eligibility. Multi-slot, outside-profile and unknown
    # sources remain HOLD; typed transforms cannot widen legacy recipes.
    materials = [a for a in selection["linked"] if a["type"] == "material"]
    programs = [a for a in selection["linked"] if a["type"] == "shader"]
    if len(materials) != 1 or len(programs) != 1:
        return None
    material, shader = materials[0], programs[0]["sha256"]
    if ((shader == shaders.NOFOG_SHADER and material["sha256"] == shaders.NOFOG_MATERIAL)
            or (shader == shaders.AO_SHADER and material["sha256"] in shaders.AO_RECIPES)):
        return dict(typed_slots=True,cohort="supplemental")
    if (tint and shader == shaders.CORE_SHADER and material["id"] == getattr(shaders,"TINT_ID",None)
            and material["sha256"] == getattr(shaders,"TINT_MATERIAL",None)):
        return dict(typed_slots=True,cohort="supplemental",supplemental_tint=True)
    return None


def instance_row(status, scene, offset, selection, *, profile=None, supplemental=False, supplemental_tint=False):
    row = dict(scope="scene_instance", scene=scene, offset=offset, owner_id=None,
               status="HOLD", reason="invalid owner identity")
    try:
        owner = selection["root"]
        ident = _stable_asset(status, owner)
        _check(owner["type"] == "instance" and owner["member"] == scene
               and owner["media_id"] is None, "unexpected scene owner")
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return row
    row["owner_id"] = ident
    if profile:
        row.update({field: owner[field] for field in SOURCE_FIELDS})
    try:
        if profile == "trainstation" and scene != STATION:
            return dict(row, reason="outside TrainStation emission profile")
        try:
            ids, _, material, shader = _graph(status, selection,
                                              allow_emission=profile in ("all", "trainstation", "expanded"))
        except ValueError:
            if profile != "expanded" or not supplemental:
                raise
            flags = _supplement(selection, supplemental_tint)
            if not flags:
                raise
            ids, _, material, shader = _graph(status, selection,allow_emission=True,typed=True)
            row.update(flags)
        if profile == "all" and "emission_texture_id" in ids and scene != STATION:
            return dict(row, reason="reviewed dual material outside TrainStation; use expanded profile")
        if profile == "trainstation" and "emission_texture_id" not in ids:
            return dict(row, reason="outside TrainStation emission profile")
        if profile:
            ids.update(material_id=material["id"], shader_id=shader["id"])
            row.update(_visual_proof(selection, ids, shader))
        else:
            ids.update(material_id=material["id"])
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError, IndexError) as error:
        message = str(error) if isinstance(error, ValueError) else ""
        row["reason"] = (message.removeprefix("static packet: ")
                         if message.startswith("static packet: ") else "invalid selection")
        return row
    return dict(row, **{k: v for k, v in ids.items() if k != "owner_id"},
                status="CANDIDATE",
                reason="static metadata gate passed; payload and Blender not checked")


def asset_row(status, offset, item):
    ident = _stable_asset(status, item)
    kind = item["type"]
    _check(isinstance(kind, str) and re.fullmatch(r"[a-z_]{1,64}", kind), "empty/invalid asset type")
    stage, reason = CATALOG_ROUTES.get(kind, ("HOLD", "unsupported catalog asset type"))
    if kind in DEPENDENCIES:
        stage, reason = "DEPENDENCY", "not a standalone renderer owner in this profile"
    return dict(scope="catalog_asset", offset=offset, id=ident, type=kind, status=stage, reason=reason)


def _status(status):
    _check(isinstance(status, dict) and status.get("game") == "wz2"
           and _digest(status.get("build")) and _int(status.get("verified_sources"), 10_000)
           and status["verified_sources"] > 0, "invalid source status")
    for key, cap in (("assets", 1_000_000), ("instances", 500_000), ("scenes", 2_000)):
        _check(_int(status.get(key), cap), "invalid catalog count: " + key)
    counts = status.get("counts")
    _check(isinstance(counts, dict) and len(counts) <= 128
           and all(_int(n, status["assets"]) for n in counts.values())
           and sum(counts.values()) == status["assets"], "invalid counts by asset type")
    return status


def _scene_list(scenes, status):
    _check(isinstance(scenes, list) and len(scenes) == status["scenes"], "invalid scene list")
    out = {}
    for scene in scenes:
        name, size = scene["name"], scene["instances"]
        _check(isinstance(name, str) and 0 < len(name) <= 255 and "\0" not in name
               and name not in out and _int(size, status["instances"]), "invalid/duplicate scene")
        out[name] = size
    _check(sum(out.values()) == status["instances"], "scene counts do not cover the catalog")
    return sorted(out.items())


def _paged(get, endpoint, total, limit, scene=None):
    def one(offset, count):
        params = dict(limit=count, offset=offset)
        if scene is not None:
            params["scene"] = scene
        response = get(endpoint, urlencode(params))
        if not isinstance(response, dict):
            raise PageUnavailable()
        if type(response.get("total")) is int:
            _check(response["total"] == total, "page total changed")
        items = response.get("items")
        if (type(response.get("total")) is not int or type(response.get("offset")) is not int
                or response["offset"] != offset or not isinstance(items, list)
                or len(items) != count
                or (scene is not None and response.get("evidence") != "SERIALIZED_SCENE")):
            raise PageUnavailable()
        return items

    for offset in range(0, total, limit):
        count = min(limit, total-offset)
        try:
            items = one(offset, count)
        except PageUnavailable:
            # A malformed owner can abort an entire native page. Retry only the
            # affected offsets; never let one unavailable owner hide siblings.
            for i in range(offset, offset+count):
                if count == 1:
                    yield i, None
                    continue
                try:
                    value, = one(i, 1)
                except PageUnavailable:
                    value = None
                yield i, value
        else:
            yield from enumerate(items, offset)


def _write_line(stream, value):
    # Each line is independently parseable and the scope is never implied.
    stream.write(_bytes(value) + b"\n")


def _write_file(path, value):
    with path.open("xb") as fd:
        _write_line(fd, value)


def _file_digest(path):
    with path.open("rb") as fd:
        return file_digest(fd, "sha256").hexdigest()


def run(get, out, *, profile=None, compact=False, supplemental=False, supplemental_tint=False):
    _check((not supplemental or profile == "expanded") and (not supplemental_tint or supplemental),
           "supplemental recipes require expanded scope")
    supplements = {"supplemental":Counter()} if supplemental else {}
    if supplemental_tint:
        supplements["supplemental_tint"] = Counter()

    def stream(name):
        if compact:
            from game_direct_api.static_streams import writer
            return writer(out/name,compact=True)
        return (out/name).open("xb")

    tail = ".gz" if compact else ""
    _check(profile is None or profile in PROFILES, "unsupported batch profile")
    status = _status(get("/v1/status"))
    scenes = _scene_list(get("/v1/scenes"), status)
    _write_file(out/"status.json", status)
    # Stable first occurrence follows lexical scene then exact numeric owner
    # order from the server (no timing, labels, payload hashes or filename joins).
    variants, owners, assets = {}, set(), set()
    instances = dict(expected=status["instances"], routed=0, mapped=0, missing_identity=0,
                     duplicates=0, candidates=0, held=0, unique_object_local_variants=0,
                     variant_aliases=0)
    reasons, states, by_type = Counter(), Counter(), Counter()
    scenes_summary = []
    with stream("instances.jsonl") as fd:
        for scene, total in scenes:
            census = dict(scene=scene, expected=total, missing_identity=0, candidates=0)
            for i, selection in _paged(get, "/v1/instances", total, 32, scene):
                row = instance_row(status, scene, i, selection, profile=profile,
                                   supplemental=supplemental, supplemental_tint=supplemental_tint)
                if selection is None:
                    row["reason"] = "instance page unavailable"
                owner = row["owner_id"]
                instances["routed"] += 1
                if owner is None:
                    instances["missing_identity"] += 1
                    census["missing_identity"] += 1
                elif owner in owners:
                    row = dict(scope="scene_instance", scene=scene, offset=i, owner_id=owner,
                               status="HOLD", reason="duplicate owner identity")
                    instances["duplicates"] += 1
                else:
                    owners.add(owner)
                if row["status"] == "CANDIDATE":
                    if profile:
                        payload = ["gdatb-static-object-local-v2", status["build"], row["dependency_sha256"]]
                    else:
                        payload = ["gdatb-static-object-local-v1", status["build"],
                                   row["mesh_id"], row["material_id"], row["texture_id"]]
                    variant = sha256(_bytes(payload)).hexdigest()
                    rep = variants.setdefault(variant, owner)
                    if row.get("typed_slots"):
                        supplements["supplemental"][variant] += 1
                    if row.get("supplemental_tint"):
                        supplements["supplemental_tint"][variant] += 1
                    row.update(variant_id=variant, representative_owner_id=rep)
                    instances["candidates"] += 1
                    census["candidates"] += 1
                else:
                    reasons[row["reason"]] += 1
                    instances["held"] += 1
                _write_line(fd, row)
            scenes_summary.append(census)

    catalog = dict(expected=status["assets"], routed=0, mapped=0, missing_identity=0, duplicates=0)
    with stream("assets.jsonl") as fd:
        for i, record in _paged(get, "/v1/assets", status["assets"], 200):
            row = dict(scope="catalog_asset", offset=i, id=None, type=None,
                       status="HOLD", reason="catalog page unavailable" if record is None
                       else "invalid catalog identity or type")
            if record is not None:
                try:
                    row = asset_row(status, i, record)
                    if profile:
                        row.update({field: record[field] for field in (*SOURCE_FIELDS, "media_id")})
                except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
                    pass
            ident = row["id"]
            catalog["routed"] += 1
            if ident is None:
                catalog["missing_identity"] += 1
            elif ident in assets or ident in owners:
                catalog["duplicates"] += 1
                row.update(status="HOLD", reason="duplicate catalog identity")
            else:
                assets.add(ident)
                by_type[row["type"]] += 1
            states[row["status"]] += 1
            _write_line(fd, row)

    final_status = _status(get("/v1/status"))
    _check(final_status == status, "source status changed during census")
    instances["mapped"] = len(owners)
    catalog["mapped"] = len(assets)
    instances["unique_object_local_variants"] = len(variants)
    instances["variant_aliases"] = instances["candidates"] - len(variants)
    instances["hold_reasons"] = dict(sorted(reasons.items()))
    catalog["statuses"] = dict(sorted(states.items()))
    catalog["by_type"] = dict(sorted(by_type.items()))
    intact = (all(t["expected"] == t["routed"] == t["mapped"] and
                  not t["missing_identity"] and not t["duplicates"] for t in (instances, catalog))
              and by_type == Counter(status["counts"]))
    report = dict(schema="gdatb.census.v1", scope="LOCAL_SERIALIZED_METADATA",
                  game=status["game"], build=status["build"], verified_sources=status["verified_sources"],
                  coverage_complete=intact, blender_outputs_verified=0, ready=False,
                  runtime_verified=False, instances=instances, catalog=catalog, scenes=scenes_summary,
                  files={x: _file_digest(out/x) for x in ("status.json", "instances.jsonl"+tail, "assets.jsonl"+tail)})
    if profile:
        report["profile"] = profile
    for key, counts in supplements.items():
        report[key] = dict(variants=len(counts), placements=sum(counts.values()))
    _write_file(out/"summary.json", report)
    return report


def local_get(port, cap=32 << 20):
    def get(endpoint, query=""):
        # Plain loopback and explicitly enumerated GET routes only. No process
        # inspection, external endpoints, gameplay, or resolver/network fallback.
        _check(endpoint in ("/v1/status", "/v1/scenes", "/v1/assets", "/v1/instances"), "unknown route")
        connection = HTTPConnection("127.0.0.1", port, timeout=30)
        try:
            connection.request("GET", endpoint + ("?" + query if query else ""))
            response = connection.getresponse()
            if response.status in (400, 404, 422):
                raise PageUnavailable()
            if response.status != 200:
                raise ValueError("backend HTTP " + str(response.status))
            raw = response.read(cap + 1)
            if len(raw) > cap:
                raise PageUnavailable()
            return parse_json(raw)
        except (IncompleteRead, RecursionError, UnicodeError, json.JSONDecodeError):
            raise PageUnavailable() from None
        finally:
            connection.close()
    return get


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int, help="local GDATB backend port")
    parser.add_argument("output", type=Path, help="existing isolated directory; no file overwrite")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or args.output.is_symlink() or not args.output.is_dir():
        parser.error("expected a valid loopback port and an ordinary output directory")
    try:
        report = run(local_get(args.port), args.output)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["coverage_complete"] else 2
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as cause:
        parser.exit(2, "census failed: " + str(cause) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
