"""Relational v2 links. Display labels are never join keys."""

from collections import defaultdict
from . import dots_v2 as v2, library_gate as gate
from .dots import require, loads

KINDS = dict(
    avatar="rig",
    clip="action",
    controller="controller",
    base_controller="controller",
    mesh="mesh",
    material="material",
    texture="texture",
    shader="shader",
)
SCOPES = {"owner", "renderer", "root", "animator"}


def install(db):
    db.executescript("""
      PRAGMA user_version=2;
      CREATE TABLE collection_links(
        collection_id TEXT NOT NULL REFERENCES collections(id), role TEXT NOT NULL,
        ordinal INTEGER NOT NULL CHECK(ordinal>=0), source_id TEXT NOT NULL,
        asset_id TEXT REFERENCES assets(id) CHECK(asset_id IS NULL OR asset_id=source_id),
        PRIMARY KEY(collection_id, role, ordinal)
      ) WITHOUT ROWID;
      CREATE INDEX by_collection_source ON collection_links(source_id);
      CREATE TABLE map_placements(
        collection_id TEXT NOT NULL REFERENCES collections(id),
        owner_id TEXT PRIMARY KEY REFERENCES placements(owner_id), renderer_id TEXT UNIQUE NOT NULL,
        instance_id TEXT NOT NULL, parent_id TEXT, variant_id TEXT NOT NULL
      ) WITHOUT ROWID;
      CREATE INDEX by_map ON map_placements(collection_id);
      CREATE TABLE prefab_roots(
        owner_id TEXT PRIMARY KEY, renderer_id TEXT UNIQUE NOT NULL,
        variant_id TEXT UNIQUE REFERENCES variants(id), witness TEXT NOT NULL,
        witness_sha256 TEXT NOT NULL, hold_reason TEXT, transform_id TEXT NOT NULL UNIQUE
      ) WITHOUT ROWID;
      CREATE VIEW artifact_receipts AS
        SELECT id,status,path,sha256,receipt,receipt_sha256 FROM variants UNION ALL
        SELECT id,status,path,sha256,receipt,receipt_sha256 FROM collections;
      CREATE VIEW source_links AS
        SELECT variant_id AS artifact,role,asset_id AS source_id FROM dependencies
        UNION ALL SELECT collection_id,role,source_id FROM collection_links
        UNION ALL SELECT collection_id,'component',asset_id FROM collection_dependencies
        UNION ALL SELECT variant_id,'owner',owner_id FROM placements WHERE variant_id IS NOT NULL
        UNION ALL SELECT variant_id,'renderer',renderer_id FROM placements WHERE variant_id IS NOT NULL
        UNION ALL SELECT variant_id,'owner',owner_id FROM prefab_roots WHERE variant_id IS NOT NULL
        UNION ALL SELECT variant_id,'renderer',renderer_id FROM prefab_roots WHERE variant_id IS NOT NULL
        UNION ALL SELECT variant_id,'transform',transform_id FROM prefab_roots WHERE variant_id IS NOT NULL
        UNION ALL SELECT collection_id,'owner',owner_id FROM map_placements
        UNION ALL SELECT collection_id,'renderer',renderer_id FROM map_placements
        UNION ALL SELECT collection_id,'transform',instance_id FROM map_placements
        UNION ALL SELECT collection_id,'parent',parent_id FROM map_placements WHERE parent_id IS NOT NULL;
    """)


def direct_ids(doc):
    if "direct_ids" in doc:
        return doc["direct_ids"]
    result = defaultdict(list)
    for rig in doc["rigs"]:
        for field in ("avatar", "controller", "root"):
            result[field].append(rig[field + "_id"])
        for field in ("clip", "renderer", "shader"):
            result[field].extend(rig[field + "_ids"])
    return result


def collection(db, cid, doc, *, write):
    expected = []
    for role, keys in direct_ids(doc).items():
        require(role in KINDS or role in SCOPES, "unknown collection link")
        for i, key in enumerate(keys):
            key = gate.hex_id(key)
            asset = None
            if role in KINDS:
                require(
                    db.execute("SELECT kind FROM assets WHERE id=?", (key,)).fetchone() == (KINDS[role],),
                    "wrong direct dependency role",
                )
                asset = key
            expected.append((cid, role, i, key, asset))
    placements = []
    for item in doc.get("placements", ()):
        placements.append(
            (
                cid,
                item["owner_id"],
                item["renderer_id"],
                item["instance_id"],
                item["parent_id"],
                item["variant_id"],
            )
        )
    for name, items, n in (("collection_links", expected, 5), ("map_placements", placements, 6)):
        if write:
            db.executemany(f"INSERT INTO {name} VALUES (" + ",".join("?" * n) + ")", items)
        else:
            saved = list(db.execute(f"SELECT * FROM {name} WHERE collection_id=?", (cid,)))
            require(sorted(saved) == sorted(items), "changed " + name)


def add_roots(db, roots, outputs, known):
    from .library_catalog import validate_placement, insert_variant

    variants, receipts, cases = {}, {}, {}
    for row, case, receipt, exchange in outputs:
        vid = gate.hex_id(row["variant_id"])
        owner = row["owner_id"]
        require(
            vid not in variants
            and owner in roots
            and owner not in cases
            and row.get("source_scope") == case.get("source_scope") == "prefab"
            and row["instances"] == 1
            and row["status"] == "PREVIEW",
            "unexpected prefab result",
        )
        insert_variant(db, vid, row)
        gate.check_source(case, owner, known)
        validate_placement(db, case, row, known)
        for role, key, _, _ in case["dependencies"]:
            db.execute("INSERT INTO dependencies VALUES (?,?,?)", (vid, role, key))
        variants[vid], receipts[vid], cases[owner] = row, receipt, vid
    for owner, root in roots.items():
        vid = cases.get(owner)
        require((vid is None) == (root["texture_id"] is None), "missing textured prefab")
        db.execute(
            "INSERT INTO prefab_roots VALUES (?,?,?,?,?,?,?)",
            (
                owner,
                root["renderer_id"],
                vid,
                gate.encode(root).decode(),
                root["witness_sha256"],
                None if vid else "authored null _MainTex",
                gate.hex_id(root["root"]["instance_id"]),
            ),
        )
    return variants, receipts


def verify_roots(db):
    from .scene_hierarchy import verify_static_hierarchy

    published, held = 0, 0
    for owner, renderer, vid, serialized, sha, reason, transform in db.execute(
        "SELECT * FROM prefab_roots"
    ):
        root = loads(serialized)
        require(
            root["source_scope"] == "prefab"
            and root["witness_sha256"] == sha
            and root["root"]["instance_id"] == transform
            and root["build_id"] == gate.BUILD
            and root["game_id"] == gate.GAME
            and not db.execute("SELECT 1 FROM placements WHERE owner_id=?", (owner,)).fetchone(),
            "wrong prefab witness",
        )
        verify_static_hierarchy(
            root,
            owner_id=owner,
            renderer_id=renderer,
            mesh_id=root["mesh_id"],
            material_ids=root["material_ids"],
        )
        if vid is None:
            require(
                reason == "authored null _MainTex"
                and root["texture_id"] is None
                and reason in root["blockers"],
                "unsupported prefab has no null proof",
            )
            held += 1
        else:
            require(
                reason is None
                and root["texture_id"]
                and db.execute("SELECT owner_id,renderer_id FROM variants WHERE id=?", (vid,)).fetchone()
                == (owner, renderer),
                "missing prefab result",
            )
            published += 1
    require((published, held) == (1, 10), "unsupported or incomplete prefab coverage")
    return dict(candidates=published, held=held, isolated=published + held)


def variant(db, doc):
    """Re-derive the visual key, owner/renderer, role order and all dependency bytes."""
    row = doc["inputs"]["worker"]
    vid = gate.hex_id(row["variant_id"])
    for field in (
        "variant_id",
        "owner_id",
        "renderer_id",
        "source_sha256",
        "game_id",
        "build_id",
        "slot",
        "recipe_version",
        "instances",
        "dependency_sha256",
        "ordinal",
    ):
        require(
            type(doc[field]) is type(row[field]) and doc[field] == row[field], "wrong receipt " + field
        )
    result = db.execute(
        """SELECT owner_id,renderer_id,source_sha256,slot,dependency_sha256,recipe,
                      worker_sha256,reason,category FROM variants WHERE id=?""",
        (vid,),
    ).fetchone()
    require(
        result
        == (
            row["owner_id"],
            row["renderer_id"],
            row["source_sha256"],
            0,
            row["dependency_sha256"],
            row["recipe_version"],
            row["sha256"],
            doc["reason"],
            "Props",
        ),
        "wrong indexed worker or reason",
    )
    links = {
        role: (identity, source, sha, member, path, kind)
        for role, identity, source, sha, member, path, kind in db.execute(
            """SELECT d.role,a.id,a.source_sha256,a.sha256,a.member,a.path_id,a.kind
                        FROM dependencies d JOIN assets a ON a.id=d.asset_id
                        WHERE d.variant_id=?""",
            (vid,),
        )
    }
    fields = ["mesh_id", "material_id", "shader_id", "texture_id"]
    fields.extend(k for k in ("emission_texture_id", "ao_texture_id") if k in row)
    require(
        set(links) == set(fields) and links["shader_id"][2] == row["shader_sha256"],
        "unaccounted static dependency",
    )
    deps = []
    for field in fields:
        key, source, sha, member, path, kind = links[field]
        require(
            row[field] == key and kind == ("texture" if field.endswith("texture_id") else field[:-3]),
            "wrong slot dependency",
        )
        deps.append([field, key, source, sha])
    require(
        type(row["slot"]) is int
        and row["slot"] == 0
        and v2.digest(["gdatb-slot-v1", 0, deps]) == row["dependency_sha256"]
        and v2.digest(["gdatb-static-object-local-v2", gate.BUILD, row["dependency_sha256"]]) == vid,
        "wrong slot or visual digest",
    )
    is_prefab = row.get("source_scope") == "prefab"
    if is_prefab:
        p = db.execute(
            "SELECT witness,variant_id FROM prefab_roots WHERE owner_id=?", (row["owner_id"],)
        ).fetchone()
        require(
            p
            and p[1] == vid
            and row["instances"] == 1
            and p[0] == gate.encode(doc["inputs"]["scope"]["hierarchy"]).decode(),
            "foreign prefab",
        )
    else:
        p = db.execute(
            """SELECT renderer_id,source_sha256,variant_id,scene,path_id,transform
                       FROM placements WHERE owner_id=?""",
            (row["owner_id"],),
        ).fetchone()
        require(
            p
            and p[:3] == (row["renderer_id"], row["source_sha256"], vid)
            and db.execute("SELECT count(*) FROM placements WHERE variant_id=?", (vid,)).fetchone()
            == (row["instances"],),
            "wrong representative or placement count",
        )
    if row["status"] != "PREVIEW":
        return
    job = doc["inputs"]["exchange"]["job"]
    if not is_prefab:
        require(
            (job["owner"]["member"], job["owner"]["path_id"], gate.encode(job["transform"]).decode())
            == p[3:],
            "wrong owner or transform",
        )
    for field, dep in zip(fields, job["dependencies"], strict=True):
        key, source, sha, member, path, _ = links[field]
        require(
            (
                dep["role"],
                dep["id"],
                dep["sha256"],
                dep["source"]["source_sha256"],
                dep["source"]["member"],
                dep["source"]["path_id"],
            )
            == (field[:-3], key, sha, source, member, path),
            "direct dependency order or content mismatch",
        )
