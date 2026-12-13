from pathlib import Path

from scripts import audit_streamed_scenes as audit


PREFIX = "mognol/StreamingAssets/Standalone/Bundles/"
SCENE = "BuildPlayer-sample"
BUILTIN = "Library/unity default resources"
GUID = "00000000000000000e00000000000000"
ZERO_GUID = "0" * 32


def cab(char):
    return "CAB-" + char * 32


def address(member):
    return f"archive:/{member}/{member}"


def setup_inputs(tmp_path, manifests):
    decoded = {}
    for name, (dependencies, members) in manifests.items():
        path = tmp_path / (PREFIX + name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        rows = [f"- C:/Build/Standalone/Bundles/{dep}" for dep in dependencies]
        body = "Dependencies:\n" + "\n".join(rows) if rows else "Dependencies: []"
        path.with_name(name + ".manifest").write_text("CRC: 0\n" + body + "\n")
        decoded[path] = members
    return decoded


def scene(*declarations):
    return [
        {"chain": [SCENE], "declarations": [
            {"path": d[0], "guid": d[1]} if isinstance(d, tuple) else {"path": d, "guid": ZERO_GUID}
            for d in declarations
        ]},
        {"chain": [cab("f")], "declarations": []},
    ]


def test_exact_owner_scopes_without_promoting_unlisted_or_suffix_match(tmp_path):
    decoded = setup_inputs(tmp_path, {
        "scene-a": (["direct"], []), "scene-b": (["other"], []),
        "direct": (["deep"], [(cab("a"),)]), "deep": (["direct"], [(cab("b"),)]),
        "other": ([], [(cab("c"),)]),
    })
    builtin = tmp_path / "mognol/Resources/unity default resources"
    builtin.parent.mkdir()
    builtin.write_bytes(b"resource")
    decoded[builtin] = [()]
    result = audit.audit_dependency_owners(tmp_path, {
        PREFIX + "scene-a": scene(
            f"archive:/{SCENE}/{cab('f')}", address(cab("a")), address(cab("b")),
            address(cab("c")), f"archive:/Wrong/{cab('a')}", (BUILTIN, GUID),
            (BUILTIN, "0" * 32),
        ),
        PREFIX + "scene-b": scene(),
    }, read_members=lambda stream, _: decoded[Path(stream.name)])
    assert result["counts"] == {
        "same_bundle_exact": 1, "direct_manifest": 1, "transitive_manifest": 1,
        "physically_present_not_manifest_reachable": 1, "no_exact_owner": 1,
        "builtin_exact_guid": 1, "builtin_unverified": 1,
    }
    assert result["external_dependency_closure"] == "not_verified"
    assert result["ordinary_export_admission"] == "blocked"
    rows = result["bundles"][PREFIX + "scene-a"]
    assert [r["file_id"] for r in rows] == list(range(1, 8))
    assert rows[2]["owner"] == PREFIX + "deep"
    assert rows[3]["owner"] == PREFIX + "other"
    assert "owner" not in rows[4]
    assert result["input_sha256"][PREFIX+"direct.manifest"]


def test_competing_exact_cab_is_ambiguous_and_traversal_manifest_is_invalid(tmp_path):
    decoded = setup_inputs(tmp_path, {
        "scene": (["a", "b"], []), "a": ([], [(cab("a"),)]), "b": ([], [(cab("a"),)]),
    })
    result = audit.audit_dependency_owners(tmp_path, {
        PREFIX + "scene": scene(address(cab("a"))),
    }, read_members=lambda stream, _: decoded[Path(stream.name)])
    row, = result["bundles"][PREFIX+"scene"]
    assert row["classification"] == "ambiguous_exact_owner"
    assert row["candidates"] == [PREFIX+"a", PREFIX+"b"]
    assert "owner" not in row

    (tmp_path / (PREFIX + "a.manifest")).write_text("Dependencies:\n- C:/Build/../outside\n")
    invalid = audit.audit_dependency_owners(tmp_path, {
        PREFIX + "scene": scene(address(cab("a"))),
    }, read_members=lambda stream, _: decoded[Path(stream.name)])
    assert invalid["manifest_issues"][PREFIX+"a"] == "invalid_dependency_path"
    assert invalid["external_dependency_closure"] == "not_verified"


def test_builtin_scope_works_when_source_root_is_the_data_folder(tmp_path):
    decoded = setup_inputs(tmp_path, {"scene": ([], [])})
    data = tmp_path / "mognol"
    builtin = data / "Resources/unity default resources"
    builtin.parent.mkdir()
    builtin.write_bytes(b"resource")
    decoded[builtin] = [()]
    source = (PREFIX + "scene").removeprefix("mognol/")
    result = audit.audit_dependency_owners(data, {source: scene((BUILTIN, GUID))},
                                           read_members=lambda stream, _: decoded[Path(stream.name)])
    assert result["counts"] == {"builtin_exact_guid": 1}

def test_nonzero_archive_guid_is_not_evidence_of_exact_ownership(tmp_path):
    decoded = setup_inputs(tmp_path, {"scene": (["a"], []), "a": ([], [(cab("a"),)])})
    result = audit.audit_dependency_owners(tmp_path, {
        PREFIX+"scene": scene((address(cab("a")), "1"*32),
                             (f"archive:/{SCENE}/{cab('f')}", "2"*32)),
    }, read_members=lambda stream, _: decoded[Path(stream.name)])
    assert result["counts"] == {"archive_guid_unverified": 2}
    assert all("owner" not in r for r in result["bundles"][PREFIX+"scene"])


def test_changed_owner_snapshot_and_truncated_auxiliary_are_not_evidence(tmp_path):
    decoded = setup_inputs(tmp_path, {
        "scene": (["a", "b"], []), "a": ([], [(cab("a"),)]), "b": ([], []),
    })

    def unstable(stream, name):
        path = Path(stream.name)
        if name == "b":
            raise EOFError("truncated bundle")
        path.write_bytes(b"changed")
        return decoded[path]

    result = audit.audit_dependency_owners(tmp_path, {
        PREFIX+"scene": scene(address(cab("a"))),
    }, read_members=unstable)
    assert result["counts"] == {"no_exact_owner": 1}
    assert result["owner_issues"] == {PREFIX+"a": "unstable_snapshot", PREFIX+"b": "EOFError"}
    assert PREFIX+"a" not in result["input_sha256"]
