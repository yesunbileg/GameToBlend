"""Read Unity editor packages and prepare exact GUID/slot mappings for FBX."""
import hashlib
import math
import re
import shutil
import struct
import tarfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import yaml
from PIL import Image

from .common import Hold, classify_asset, data_hash, dump, error_text, file_hash
from .materials import material_approximations, plan_material

MEMBER = re.compile(r"(?:\./)?([0-9a-fA-F]{32})/(pathname|asset|asset\.meta)")
TEXTURE_TYPES = {".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".webp"}
SUPPORT_TYPES = {".fbx": "FBX", ".mat": "Material", ".shader": "Shader"}
BUILTIN_STANDARD = ("0000000000000000f000000000000000", "46")
MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_BUFFERED_TEXT_BYTES = 128 * 1024 * 1024
MAX_MEMBER_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = 4 * 1024 * 1024 * 1024
MAX_TAR_HEADERS = 200_000
MAX_TAR_METADATA_BYTES = 64 * 1024
MAX_TAR_TOTAL_METADATA_BYTES = 32 * 1024 * 1024
MAX_TAR_METADATA_CHAIN = 16
MAIN_TEXTURE_FILE_ID = "2800000"
MAIN_SHADER_FILE_ID = "4800000"


class UnityYamlLoader(yaml.BaseLoader):
    """Keep identifiers lexical and reject repeated fields in a Unity file."""

    def construct_mapping(self, node, deep=False):
        fields = {}
        for key, value in node.value:
            name = self.construct_object(key, deep=deep)
            if name in fields:
                raise Hold(f"Repeated Unity YAML field {name!r}")
            fields[name] = self.construct_object(value, deep=deep)
        return fields


def unity_switch(value):
    normalized = str(value).casefold()
    if normalized in {"1", "true"}:
        return True
    if normalized in {"0", "false"}:
        return False
    raise Hold(f"Invalid Unity boolean {value!r}")


def unity_yaml(content):
    text = content.decode("utf-8-sig")
    text = re.sub(r"(?m)^--- !u!\d+ &-?\d+(?: stripped)?\s*$", "---", text)
    data = yaml.load(text, Loader=UnityYamlLoader)
    if not isinstance(data, dict):
        raise Hold("Unity YAML does not contain one record")
    return data


def properties(value):
    if isinstance(value, dict):
        return value
    result = {}
    for item in value or []:
        if not isinstance(item, dict) or len(item) != 1 or result.keys() & item.keys():
            raise Hold("Malformed or duplicate Unity material property")
        result.update(item)
    return result


def channels(value, names, default):
    result = [float(value.get(key, fallback)) for key, fallback in zip(names, default, strict=True)]
    if not all(math.isfinite(number) for number in result):
        raise Hold("Non-finite Unity material value")
    return result


def parse_material_list(text):
    """Keep ordered slots scoped to their source prefab and mesh."""
    result = {}
    prefab = mesh = None

    def save(slots):
        if mesh is None:
            return
        key = (prefab, mesh)
        if key in result and result[key] != slots:
            raise Hold(f"Conflicting MaterialList entries for {prefab!r} / {mesh!r}")
        result[key] = slots

    slots = []
    for line in text.splitlines():
        key, sep, value = line.strip().partition(":")
        if key not in {"Prefab Name", "Mesh Name", "Slot"}:
            continue
        value = value.strip()
        if not sep or not value:
            raise Hold("Incomplete MaterialList entry")
        if key == "Prefab Name":
            save(slots)
            prefab, mesh, slots = value, None, []
        elif key == "Mesh Name":
            if prefab is None:
                raise Hold("MaterialList mesh has no prefab")
            save(slots)
            mesh, slots = value, []
        else:
            if mesh is None:
                raise Hold("MaterialList slot has no mesh")
            # Parentheses can belong to either the source material name or a texture hint.
            slots.append(value)
    save(slots)
    return result


def open_package(path):
    # An archive-local counter also covers metadata tarfile processes before it
    # yields members, including empty entries that add nothing to byte budgets.
    count = metadata_total = consecutive = 0
    metadata_types = {tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE,
                      tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK}

    class BoundedTarInfo(tarfile.TarInfo):
        def _proc_member(self, archive):
            # The stdlib dispatches here before reading extension payloads.
            nonlocal count, metadata_total, consecutive
            count += 1
            if count > MAX_TAR_HEADERS:
                raise Hold(f"Package exceeds the {MAX_TAR_HEADERS}-header limit")
            if self.type == tarfile.GNUTYPE_SPARSE:
                raise Hold("Sparse tar members are not supported in Unity packages")
            if self.type in metadata_types:
                if not 0 <= self.size <= MAX_TAR_METADATA_BYTES:
                    raise Hold(f"Package exceeds the {MAX_TAR_METADATA_BYTES}-byte tar metadata limit")
                metadata_total += self.size
                consecutive += 1
                if metadata_total > MAX_TAR_TOTAL_METADATA_BYTES:
                    raise Hold(f"Package exceeds the {MAX_TAR_TOTAL_METADATA_BYTES}-byte total tar metadata limit")
                if consecutive > MAX_TAR_METADATA_CHAIN:
                    raise Hold(f"Package exceeds the {MAX_TAR_METADATA_CHAIN}-header tar metadata chain limit")
            else:
                consecutive = 0
            return super()._proc_member(archive)

        def _proc_gnusparse_10(self, *_):
            # PAX sparse 1.0 reads an additional map from the stream before
            # yielding a member. This private parser hook keeps that read out.
            raise Hold("Sparse tar members are not supported in Unity packages")

    return tarfile.open(path, mode="r|gz", tarinfo=BoundedTarInfo)


class PackArchive:
    def __init__(self, path):
        self.path = Path(path)
        self.source = self._source_signature()
        self.assets = {}
        self.has_payload = set()
        self.sizes = {}
        seen = set()
        with open_package(path) as archive:
            for member in self.bounded_members(archive):
                parts = MEMBER.fullmatch(member.name)
                if not parts:
                    continue
                guid, field = parts[1].casefold(), parts[2]
                if not member.isfile() or (guid, field) in seen:
                    raise Hold(f"Invalid or repeated package member {guid}/{field}")
                seen.add((guid, field))
                self.sizes[guid, field] = member.size
                if field == "pathname":
                    if member.size > 4096:
                        raise Hold(f"Invalid pathname length for GUID {guid}")
                    text = archive.extractfile(member).read().decode("utf-8-sig").strip().replace("\\", "/")
                    asset = PurePosixPath(text)
                    if not text or asset.is_absolute() or ".." in asset.parts or "\x00" in text:
                        raise Hold(f"Invalid package asset path for GUID {guid}")
                    self.assets[guid] = asset
                elif field == "asset":
                    self.has_payload.add(guid)

    def _source_signature(self):
        stat = self.path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns

    @staticmethod
    def bounded_members(archive):
        # Streaming tar still has to pass over unselected member payloads.
        # Check their sizes before advancing the iterator to the next member.
        total = 0
        for member in archive:
            if member.issparse():
                raise Hold("Sparse tar members are not supported in Unity packages")
            if member.size < 0 or member.size > MAX_MEMBER_BYTES:
                raise Hold(f"Package member {member.name!r} has invalid size {member.size} "
                           f"(maximum: {MAX_MEMBER_BYTES}-byte member payload limit)")
            total += member.size
            if total > MAX_ARCHIVE_BYTES:
                raise Hold(f"Package exceeds the {MAX_ARCHIVE_BYTES}-byte archive payload limit "
                           f"at member {member.name!r}")
            yield member

    def read_assets(self, selected, text_assets, files, *, digests=None, records=None):
        # Unity archives can place the GUID payload before its pathname.
        # All passes share one text budget, including filtered dependencies.
        if records is None:
            records = {}
        text_size = sum(len(data) for fields in records.values() for data in fields.values())
        seen = set()
        with open_package(self.path) as archive:
            for member in self.bounded_members(archive):
                parts = MEMBER.fullmatch(member.name)
                if not parts:
                    continue
                guid, field = parts[1].casefold(), parts[2]
                key = guid, field
                if not member.isfile() or key in seen or self.sizes.get(key) != member.size:
                    raise Hold(f"Package member {guid}/{field} changed between archive passes")
                seen.add(key)
                if guid not in selected or field == "pathname":
                    continue
                if guid in files and field == "asset":
                    with archive.extractfile(member) as handle, files[guid].open("wb") as out:
                        shutil.copyfileobj(handle, out)
                    if digests is not None and guid in digests:
                        digests[guid] = file_hash(files[guid])
                elif field == "asset" and digests is not None and guid in digests:
                    with archive.extractfile(member) as handle:
                        digests[guid] = hashlib.file_digest(handle, "sha256").hexdigest()
                elif (field == "asset.meta" or guid in text_assets) and member.size <= MAX_TEXT_BYTES:
                    text_size += member.size
                    if text_size > MAX_BUFFERED_TEXT_BYTES:
                        raise Hold(f"Package exceeds the {MAX_BUFFERED_TEXT_BYTES}-byte buffered text limit "
                                   f"at {guid}/{field}")
                    with archive.extractfile(member) as handle:
                        records.setdefault(guid, {})[field] = handle.read()
        if seen != self.sizes.keys() or self._source_signature() != self.source:
            raise Hold("Package changed between archive passes")
        return records

    def require_text(self, records, guid, field):
        path = self.assets[guid]
        size = self.sizes.get((guid, field), 0)
        if size > MAX_TEXT_BYTES:
            raise Hold(f"{path} GUID {guid}/{field} exceeds the {MAX_TEXT_BYTES}-byte text limit ({size} bytes)")
        content = records.get(guid, {}).get(field)
        if not content:
            raise Hold(f"{path} GUID {guid} has no readable {field} payload")
        return content


class Materials:
    def __init__(self, package, relative, records, extracted, stage, index_only, preview):
        self.package = package
        self.relative = relative
        self.records = records
        self.extracted = extracted
        self.stage = stage
        self.index_only = index_only
        self.preview = preview
        self.images = {}

    def reference(self, guid, kind):
        return {"id": self.identity(guid), "guid": guid, "class": kind, "file": self.relative,
                "asset_path": str(self.package.assets.get(guid, "")), "version": "Unity editor package"}

    def identity(self, guid):
        return data_hash([self.relative, guid])[:24]

    def texture(self, guid):
        if guid in self.images:
            return self.images[guid]
        path = self.package.assets.get(guid)
        if path is None or path.suffix.casefold() not in TEXTURE_TYPES or guid not in self.package.has_payload:
            raise Hold(f"Texture GUID {guid} has no image payload in this package")
        meta = unity_yaml(self.package.require_text(self.records, guid, "asset.meta"))
        if str(meta.get("guid", "")).casefold() != guid:
            raise Hold(f"Texture metadata GUID disagrees with package GUID {guid}")
        importer = meta.get("TextureImporter", {})
        settings = importer.get("textureSettings", {})
        mipmaps = importer.get("mipmaps", {})
        bumpmap = importer.get("bumpmap", {})
        normal_type = int(importer.get("textureType", 0)) == 1
        from_height = unity_switch(bumpmap.get("convertToNormalMap", importer.get("convertToNormalMap", 0)))
        flip_green = unity_switch(bumpmap.get("flipGreenChannel", importer.get("flipGreenChannel", 0)))
        srgb = unity_switch(mipmaps.get("sRGBTexture", importer.get("sRGBTexture", 1)))
        wrap = settings.get("wrapMode", 0)
        u = int(settings.get("wrapU", wrap))
        v = int(settings.get("wrapV", wrap))
        if u != v or u not in (0, 1):
            raise Hold(f"Texture GUID {guid} uses unsupported wrap settings")
        filter_mode = int(settings.get("filterMode", 1))
        if filter_mode not in {0, 1, 2}:
            raise Hold(f"Texture GUID {guid} uses unknown filterMode={filter_mode}")
        mipmaps_enabled = unity_switch(mipmaps.get("enableMipMap", 0))
        if (filter_mode == 2 or mipmaps_enabled) and not self.preview:
            raise Hold(f"Texture GUID {guid} requires a preview for Unity mip sampling")
        result = {
            "id": self.identity(guid), "name": path.stem, "wrap": u,
            "filter": min(filter_mode, 1), "source_filter": filter_mode, "source_mipmaps": mipmaps_enabled, "color_space": int(srgb and not normal_type),
            "authored_normal": normal_type and not from_height, "flip_green": flip_green,
            "alpha_from_input": int(importer.get("alphaUsage", 1)) == 1,
        }
        if not self.index_only:
            result.update(self.image_payload(guid))
        self.images[guid] = result
        return result

    def image_payload(self, guid):
        path = self.extracted[guid]
        with Image.open(path) as image:
            size = list(image.size)
            image.verify()
        return {"size": size, "path": path.relative_to(self.stage).as_posix(), "sha256": file_hash(path)}

    def material_record(self, guid):
        path = self.package.assets[guid]
        obj = unity_yaml(self.package.require_text(self.records, guid, "asset")).get("Material")
        if not isinstance(obj, dict):
            raise Hold(f"{path} does not contain a Unity Material")
        return obj

    def material(self, guid, obj, name):
        shader_ref = obj.get("m_Shader") or {}
        shader_guid = str(shader_ref.get("guid", "")).casefold()
        shader_id = str(shader_ref.get("fileID", "0"))
        shader = f"Unity shader {shader_guid or '(unspecified)'}:{shader_id}"
        if (shader_guid, shader_id) == BUILTIN_STANDARD:
            shader = "Standard"
        elif self.package.assets.get(shader_guid, PurePosixPath()).suffix.casefold() == ".shader":
            if shader_id != MAIN_SHADER_FILE_ID:
                raise Hold(f"Shader GUID {shader_guid} FileID {shader_id} does not identify a supported main Shader")
            meta = unity_yaml(self.package.require_text(self.records, shader_guid, "asset.meta"))
            if str(meta.get("guid", "")).casefold() != shader_guid:
                raise Hold(f"Shader metadata GUID disagrees with package GUID {shader_guid}")
            code = self.package.require_text(self.records, shader_guid, "asset")
            declaration = re.search(rb'(?m)^\s*Shader\s+"([^"\r\n]+)"', code)
            if declaration:
                shader = declaration[1].decode("utf-8")
        references = {}
        edges = []

        def link(ref, property_name):
            references[ref["id"]] = ref
            edges.append({"from": self.identity(guid), "to": ref["id"], "link": property_name})

        ref = self.reference(shader_guid, "Shader") | {
            "id": data_hash([self.relative, shader_guid, shader_id, "Shader"])[:24],
            "file_id": shader_id, "name": shader,
        }
        link(ref, "m_Shader")
        props = obj.get("m_SavedProperties", {})
        textures = {}
        for key, slot in properties(props.get("m_TexEnvs")).items():
            pointer = slot.get("m_Texture") or {}
            file_id = str(pointer.get("fileID", "0"))
            reference = {"guid": str(pointer.get("guid", "")).casefold(), "file_id": file_id} if file_id != "0" else None
            textures[key] = {"reference": reference,
                             "scale": channels(slot.get("m_Scale", {}), "xy", (1, 1)),
                             "offset": channels(slot.get("m_Offset", {}), "xy", (0, 0))}
        colors = {key: channels(value, "rgba", (0, 0, 0, 1))
                  for key, value in properties(props.get("m_Colors")).items()}
        floats = {key: float(value) for key, value in properties(props.get("m_Floats")).items()}
        ints = {key: int(value) for key, value in properties(props.get("m_Ints")).items()}
        keywords = obj.get("m_ValidKeywords")
        if keywords is None:
            keywords = obj.get("m_ShaderKeywords") or []
        images = {}
        sampling = set()

        def resolve_texture(slot, usage="color"):
            pointer = textures[slot]["reference"]
            target = pointer["guid"]
            if pointer["file_id"] != MAIN_TEXTURE_FILE_ID:
                raise Hold(f"Texture slot {slot!r} GUID {target} FileID {pointer['file_id']} does not identify a supported main Texture2D")
            image = self.texture(target)
            if image["source_mipmaps"] or image["source_filter"] == 2:
                sampling.add(f"{slot}: Blender uses the base image; Unity mip sampling requires review")
            if usage == "normal" and not image["authored_normal"]:
                return None
            if usage in {"normal", "packed"}:
                image = image | {"id": image["id"] + "-packed", "alpha_mode": "CHANNEL_PACKED"}
            images[image["id"]] = image
            link(self.reference(target, "Texture2D") | {"file_id": pointer["file_id"]}, slot)
            binding = {key: value for key, value in textures[slot].items() if key != "reference"}
            return binding | {"image": image["id"], "alpha_from_input": image["alpha_from_input"],
                              "flip_green": image["flip_green"] if usage == "normal" else False}

        spec = plan_material(
            self.identity(guid), name, shader, ref["id"], textures=textures, floats=floats, ints=ints,
            colors=colors, keywords=keywords.split() if isinstance(keywords, str) else keywords,
            render_queue=int(obj.get("m_CustomRenderQueue", -1)), preview=self.preview, resolve_texture=resolve_texture,
        )
        if sampling:
            spec["approximation"] = spec["approximation"] or {"reasons": []}
            spec["approximation"]["reasons"].extend(sorted(sampling))
        return {"spec": spec, "source": self.reference(guid, "Material"),
                "images": images, "dependencies": references, "edges": edges}


def checked_source_files(directory):
    if directory is None:
        return []
    return sorted(path for path in directory.rglob("*")
                  if not path.is_symlink() and path.is_file() and path.resolve().is_relative_to(directory)
                  and (path.suffix.casefold() == ".fbx" or path.name.casefold() == "materiallist.txt"))


def _model_groups(archive, embedded, external_models, external, selected):
    model_groups = defaultdict(list)
    for guid, path in sorted(embedded):
        model_groups[path.stem.casefold()].append((guid, path, None))
    for local in external_models:
        path = PurePosixPath(local.relative_to(external).as_posix())
        model_groups[path.stem.casefold()].append((None, path, local))
    model_groups = {name: sources for name, sources in model_groups.items()
                    if any(selected(path) for _, path, _ in sources)}
    # An archive may declare a model pathname without actually shipping its
    # payload. Report that separately rather than calling a real sidecar a conflict.
    missing_models = {model for sources in model_groups.values() for model in sources
                      if model[0] and model[0] not in archive.has_payload}
    model_groups = {name: [model for model in sources if model not in missing_models]
                    for name, sources in model_groups.items()}
    candidate_guids = {guid for sources in model_groups.values() for guid, _, _ in sources if guid}
    # A single exact embedded/companion pair can be deduplicated without
    # guessing which model a short MaterialList prefab name belongs to.
    digests = {sources[0][0]: None for sources in model_groups.values()
               if len(sources) == 2 and sources[0][0] and not sources[1][0]}

    return model_groups, missing_models, candidate_guids, digests


def _material_orders(archive, records, embedded, lists, internal_lists, external):
    def checked_material_order(text, source):
        order = parse_material_list(text)
        if not order:
            raise Hold(f"MaterialList {source} contains no prefab and mesh slot declarations")
        return source, order

    external_order = internal_order = None
    if lists:
        if lists[0].stat().st_size > MAX_TEXT_BYTES:
            raise Hold(f"MaterialList {lists[0].name} exceeds the {MAX_TEXT_BYTES}-byte text limit")
        external_order = checked_material_order(lists[0].read_text(encoding="utf-8-sig"),
                                                lists[0].relative_to(external).as_posix())
    if internal_lists and (embedded or not lists):
        guid = internal_lists[0]
        internal_order = checked_material_order(archive.require_text(records, guid, "asset").decode("utf-8-sig"),
                                                str(archive.assets[guid]))
    return {
        True: internal_order or external_order or (None, {}),
        False: external_order or internal_order or (None, {}),
    }


def _asset_entry(converter, guid, path, kind, category):
    ref = converter.reference(guid, kind)
    return {"id": ref["id"], "name": path.stem, "source": ref, "category": category, "container": [str(path)]}


def _material_entries(converter, selected, material_guids=None):
    archive = converter.package
    library = defaultdict(list)
    entries = []

    for guid, path in sorted(archive.assets.items()):
        if path.suffix.casefold() != ".mat" or material_guids is not None and guid not in material_guids:
            continue
        entry = _asset_entry(converter, guid, path, "Material", "Objects")
        try:
            obj = converter.material_record(guid)
            entry["name"] = str(obj.get("m_Name") or path.stem)
            material = converter.material(guid, obj, entry["name"])
            library[entry["name"]].append(material)
            entry.update({"status": "INDEXED", "dependencies": material["dependencies"], "edges": material["edges"],
                          "material_approximations": material_approximations({guid: material["spec"]})})
        except (ValueError, KeyError, OSError, AttributeError, TypeError, yaml.YAMLError) as exc:
            # Keep failed material names in the lookup so duplicates remain ambiguous.
            reason = error_text(exc)
            library[entry["name"]].append({"error": reason})
            entry.update(status="HOLD", reasons=[reason])
        if selected(path) or selected(entry["name"]):
            entries.append(entry)

    return entries, library


def _texture_entries(converter, selected):
    archive = converter.package
    entries = []
    for guid, path in sorted(archive.assets.items()):
        if path.suffix.casefold() not in TEXTURE_TYPES or not selected(path):
            continue
        entry = _asset_entry(converter, guid, path, "Texture2D", "Textures")
        try:
            if guid not in archive.has_payload:
                raise Hold(f"Texture GUID {guid} has no image payload in this package")
            if converter.index_only:
                entry["status"] = "INDEXED"
            else:
                image = converter.images.get(guid) or converter.image_payload(guid)
                entry.update(status="FILE", staged_file=image["path"],
                             file_meta={"sha256": image["sha256"], "size": image["size"], "original_image": True})
        except (ValueError, KeyError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            entry.update(status="HOLD", reasons=[error_text(exc)])
        entries.append(entry)

    return entries


def _model_entries(converter, model_groups, missing_models, model_orders, digests, *, cache, raw, library_path, category_overrides):
    archive = converter.package
    relative = converter.relative
    staging = converter.stage
    entries = []

    def model_ref(guid, path):
        return converter.reference(guid, "FBX") if guid else {
            "id": data_hash([relative, "external", str(path)])[:24], "class": "FBX", "file": relative,
            "asset_path": str(path), "version": "External SourceFiles",
        }

    def material_assignments(guid, path):
        _, order = model_orders[bool(guid)]
        return {mesh: slots for (prefab, mesh), slots in order.items() if prefab == path.stem}

    def alias_assignments_agree(guid, path, external_path):
        packaged = material_assignments(guid, path)
        companion = material_assignments(None, external_path)
        if packaged == companion:
            return True
        # Called only after verifying the two payloads match. A case-renamed
        # companion is another location for the same FBX, not a second prefab
        # in their one shared list. Keep the embedded model's exact declarations;
        # do not use this rule across separate lists or explicit alias entries.
        return (model_orders[True] is model_orders[False]
                and path.stem != external_path.stem
                and bool(packaged) and not companion)

    models, rejected, aliases = sorted(missing_models), {}, {}
    for name, sources in model_groups.items():
        if len(sources) <= 1:
            models.extend(sources)
            continue
        locations = ", ".join(f"{'package' if guid else 'SourceFiles'}:{path}" for guid, path, _ in sources)
        reason = f"Normalized prefab name {name!r} matches multiple FBX files in this pack: {locations}"
        guid, path, _ = sources[0]
        if guid in digests:
            _, external_path, external_local = sources[1]
            digest = digests[guid]
            try:
                if external_local.stat().st_size > MAX_MEMBER_BYTES:
                    raise Hold(f"External FBX exceeds the {MAX_MEMBER_BYTES}-byte comparison limit")
                external_digest = file_hash(external_local)
            except (OSError, ValueError) as exc:
                reason += f"; could not compare payloads: {error_text(exc)}"
            else:
                if digest is None:
                    reason += "; could not verify the embedded FBX payload"
                elif digest != external_digest:
                    reason += "; embedded and companion FBX have different bytes"
                elif not alias_assignments_agree(guid, path, external_path):
                    reason += "; exact bytes but different MaterialList assignments"
                else:
                    models.append(sources[0])
                    aliases[guid] = model_ref(None, external_path) | {"sha256": external_digest}
                    continue
        rejected[name] = reason
        models.extend(sources)

    for guid, path, local in models:
        ref = model_ref(guid, path)
        category, basis = classify_asset(path.stem, str(path), override=category_overrides.get(ref["id"]))
        entry = {"id": ref["id"], "name": path.stem, "source": ref, "category": category,
                 "category_basis": basis, "container": [str(path)]}
        if guid in aliases:
            ref["sha256"] = digests[guid]
            entry["source_aliases"] = [aliases[guid]]
        if guid:
            local = converter.extracted.get(guid)
        assignments = material_assignments(guid, path)
        if assignments:
            entry["material_list"] = {"source": model_orders[bool(guid)][0], "slots": assignments}
        if guid and guid not in archive.has_payload:
            entry.update(status="HOLD", reasons=["FBX GUID has no model payload"])
        elif reason := rejected.get(path.stem.casefold()):
            entry.update(status="HOLD", reasons=[reason])
        elif converter.index_only:
            entry["status"] = "INDEXED"
        elif local and local.is_file():
            if not guid:
                copy = raw / (ref["id"] + ".fbx")
                shutil.copyfile(local, copy)
                local = copy
            spec = cache / (ref["id"] + ".json")
            ref["sha256"] = file_hash(local)
            flags = {"adapter": "unitypackage-fbx", "explicit_slots": bool(assignments)}
            dump(spec, {"asset": entry, "fbx": local.relative_to(staging).as_posix(),
                        "materials": library_path.relative_to(staging).as_posix(), "features": flags})
            entry.update(status="BUILD", spec=spec.relative_to(staging).as_posix(), features=flags,
                         preview_reasons=["FBX import with Unity editor material mapping"])
        else:
            entry.update(status="HOLD", reasons=["FBX file could not be loaded"])
        entries.append(entry)
    return entries


def _fbx_material_names(path):
    """Read only names in the Objects table of a binary FBX. Unknown layouts fall back."""
    with path.open("rb") as stream:
        size = path.stat().st_size
        if stream.read(23) != b"Kaydara FBX Binary  \x00\x1a\x00":
            raise ValueError("Unknown FBX header")
        version, = struct.unpack("<I", stream.read(4))
        if not 7100 <= version <= 7800:
            raise ValueError("Unknown FBX version")
        header = struct.Struct("<QQQB" if version >= 7500 else "<IIIB")
        names = set()
        found = False

        def nodes(limit):
            for _ in range(MAX_TAR_HEADERS):
                start = stream.tell()
                if start == limit:
                    return
                end, count, length, name_size = header.unpack(stream.read(header.size))
                if end == count == length == name_size == 0:
                    return
                name = stream.read(name_size)
                if not start < stream.tell() <= stream.tell() + length <= end <= limit:
                    raise ValueError("Invalid FBX node bounds")
                yield name, stream.tell() + length, end, count
                stream.seek(end)
            raise ValueError("Too many FBX nodes")

        for tag, children, end, _ in nodes(size):
            if tag != b"Objects":
                continue
            if found:
                raise ValueError("Multiple FBX Objects tables")
            found = True
            stream.seek(children)
            for name, properties_end, _, count in nodes(end):
                if name != b"Material":
                    continue
                uid_type = stream.read(1)
                if count < 2 or uid_type not in {b"I", b"L"}:
                    raise ValueError("Unknown FBX material identifier")
                stream.read(8 if uid_type == b"L" else 4)
                if stream.read(1) != b"S":
                    raise ValueError("Unknown FBX material name")
                length, = struct.unpack("<I", stream.read(4))
                if length > 1024 or stream.tell() + length > properties_end:
                    raise ValueError("Invalid FBX material name length")
                label, sep, kind = stream.read(length).partition(b"\x00\x01")
                if not sep or kind != b"Material" or not label or len(label) > 63:
                    raise ValueError("Unknown FBX material name")
                label = label.decode("utf-8")
                if label in names:
                    raise ValueError("Duplicate FBX material name")
                names.add(label)
        if not found:
            raise ValueError("Missing FBX Objects table")
        return names


def _filtered_materials(converter, selected, model_groups, model_orders):
    labels = set()
    all_models = False
    for sources in model_groups.values():
        for guid, path, local in sources:
            try:
                local = converter.extracted.get(guid) if guid else local
                if local is None:
                    raise ValueError("Unavailable FBX payload")
                labels.update(_fbx_material_names(local))
            except (OSError, ValueError, struct.error):
                all_models = True
            source = model_orders[bool(guid)]
            for (prefab, _mesh), slots in source[1].items():
                if prefab == path.stem:
                    for label in slots:
                        labels.add(label)
                        if label.endswith(")") and " (" in label:
                            labels.add(label.rsplit(" (", 1)[0])
    rows = {}
    selected_names = set()
    for guid, path in converter.package.assets.items():
        if path.suffix.casefold() != ".mat":
            continue
        try:
            obj = converter.material_record(guid)
            name = str(obj.get("m_Name") or path.stem)
        except (ValueError, KeyError, OSError, AttributeError, TypeError, yaml.YAMLError):
            obj, name = {}, path.stem
        rows[guid] = (name, obj)
        if selected(path) or selected(name):
            selected_names.add(name)
    selected_names.update(labels)
    guids = {guid for guid, (name, _) in rows.items() if all_models or name in selected_names}
    textures = set()
    for guid in guids:
        try:
            for slot in properties(rows[guid][1].get("m_SavedProperties", {}).get("m_TexEnvs")).values():
                texture = (slot.get("m_Texture") or {}).get("guid")
                if texture:
                    textures.add(str(texture).casefold())
        except (ValueError, TypeError, AttributeError):
            # Normal material planning reports invalid serialized properties.
            continue
    return guids, textures


def prepare(root, staging, relative, *, external=None, only=None, index_only=False, preview=False,
            category_overrides=None):
    archive = PackArchive(root / relative)
    cache = staging / data_hash(relative)[:20]
    cache.mkdir()
    raw = cache / "source"
    raw.mkdir()
    external_files = checked_source_files(external)
    external_models = [path for path in external_files if path.suffix.casefold() == ".fbx"]
    embedded = [(guid, path) for guid, path in archive.assets.items() if path.suffix.casefold() == ".fbx"]
    lists = [path for path in external_files if path.name.casefold() == "materiallist.txt"]
    internal_lists = [guid for guid, path in archive.assets.items() if path.name.casefold() == "materiallist.txt"]
    if len(lists) > 1 or (embedded or not lists) and len(internal_lists) > 1:
        raise Hold("Multiple MaterialList.txt files. Select the SourceFiles for a single pack.")
    wanted = {
        guid for guid, path in archive.assets.items()
        if path.suffix.casefold() in SUPPORT_TYPES.keys() | TEXTURE_TYPES or guid in internal_lists
    }

    term = only.casefold() if only else None

    def selected(label):
        return not term or term in str(label).casefold()

    model_groups, missing_models, candidate_guids, digests = _model_groups(
        archive, embedded, external_models, external, selected,
    )

    extracted = {}
    if not index_only:
        for guid in wanted:
            path = archive.assets[guid]
            suffix = path.suffix.casefold()
            if (not term and suffix in TEXTURE_TYPES) or suffix == ".fbx" and guid in candidate_guids:
                extracted[guid] = raw / (guid + suffix)
    text_assets = {guid for guid in wanted if archive.assets[guid].suffix.casefold() in {".mat", ".shader"}}
    records = archive.read_assets(wanted, text_assets | set(internal_lists), extracted, digests=digests)

    model_orders = _material_orders(archive, records, embedded, lists, internal_lists, external)
    converter = Materials(archive, relative, records, extracted, staging, index_only, preview)
    material_guids = None
    if term and not index_only:
        material_guids, textures = _filtered_materials(converter, selected, model_groups, model_orders)
        needed = {guid: raw / (guid + path.suffix.casefold()) for guid, path in archive.assets.items()
                  if path.suffix.casefold() in TEXTURE_TYPES and (guid in textures or selected(path))}
        if needed:
            archive.read_assets(set(needed), set(), needed, records=records)
            extracted.update(needed)
    entries, library = _material_entries(converter, selected, material_guids)
    entries.extend(_texture_entries(converter, selected))

    library_path = cache / "materials.json"
    if not index_only:
        dump(library_path, library)

    entries.extend(_model_entries(converter, model_groups, missing_models, model_orders, digests, cache=cache,
                                  raw=raw, library_path=library_path, category_overrides=category_overrides or {}))
    if not (embedded or external_models):
        entries.append({"id": data_hash([relative,"models"])[:24], "name": "FBX models", "source": {"file": relative, "class": "FBX"},
                        "category": "Objects", "status": "HOLD", "reasons": ["Package contains no FBX. Select its SourceFiles folder."]})
    types = SUPPORT_TYPES | dict.fromkeys(TEXTURE_TYPES, "Texture2D")
    inventory = Counter(types.get(path.suffix.casefold(), "Other") for path in archive.assets.values())
    if external_models:
        inventory["ExternalFBX"] = len(external_models)
    return entries, inventory
