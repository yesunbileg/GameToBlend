"""Selection must reduce staging without losing competing package identities."""
from io import BytesIO
import tarfile

import pytest

from gametoblend.common import Hold, read
from gametoblend.unitypackage import PackArchive, prepare
from tests.test_unitypackage import BASE, GLOW, MODEL, ORDER, SLOTS, make_fbx, material, pack, png


UNUSED = "4" * 32
OTHER = "5" * 32


def filtered(tmp_path, only, *, external=None, **options):
    stage = tmp_path / "stage"
    stage.mkdir()
    archive = pack(tmp_path / "panel.unitypackage", **options)
    entries, inventory = prepare(tmp_path, stage, archive.name, only=only, preview=True, external=external)
    library = read(next(stage.rglob("materials.json")))
    images = {path.stem for path in stage.rglob("*.png")}
    return entries, inventory, library, images


@pytest.mark.parametrize("query,expected_materials,expected_images", [
    ("Lit Panel", {"Lit Panel"}, {BASE, GLOW}),
    ("PanelSurface.mat", {"Lit Panel"}, {BASE, GLOW}),
    ("Glow.png", set(), {GLOW}),
    ("Casing", {"Casing"}, set()),
    ("Absent", set(), set()),
])
def test_filtered_package_stages_only_required_payloads(tmp_path, query, expected_materials, expected_images):
    extras = {f"{i + 50:032x}": (f"Assets/Unused/{i}.png", png((i, 10, 20, 255))) for i in range(25)}
    _, inventory, library, images = filtered(tmp_path, query, assets=extras)
    assert inventory["Texture2D"] == 27
    assert set(library) == expected_materials
    assert images == expected_images
    assert all("spec" in row for rows in library.values() for row in rows)


def test_selected_path_preserves_duplicate_material_and_error(tmp_path):
    assets = {OTHER: ("Assets/Another.mat", material("Lit Panel", {"_Base_Texture": UNUSED}, {}, {}))}
    entries, _, library, images = filtered(tmp_path, "PanelSurface.mat", assets=assets)
    assert len([row for row in entries if row["name"] == "Lit Panel"]) == 1
    assert set(library) == {"Lit Panel"}
    assert len(library["Lit Panel"]) == 2
    failed, = [item for item in library["Lit Panel"] if "error" in item]
    assert UNUSED in failed["error"]
    assert images == {BASE, GLOW}


@pytest.mark.parametrize("external", [False, True])
@pytest.mark.parametrize("with_list", [False, True])
def test_model_filter_keeps_exact_fbx_and_material_list_candidates(tmp_path, external, with_list):
    fbx = make_fbx(tmp_path / "SourceFiles", ("Casing", "Lit Panel"))
    assets = {
        OTHER: ("Assets/Outside.mat", material("Other", {"_Base_Texture": UNUSED}, {}, {})),
        UNUSED: ("Assets/Unused.png", png((180, 10, 0, 255))),
    }
    if with_list:
        assets[SLOTS] = ("Assets/MaterialList.txt", ORDER.encode())
        assets["6" * 32] = ("Assets/Confusable.mat", material("Lit Panel (Panel Atlas)", {}, {}, {}))
    entries, _, library, images = filtered(
        tmp_path, "TrialScanner", assets=assets, include_list=with_list,
        model=None if external else fbx, external=fbx.parent if external else None,
    )
    model, = entries
    assert model["status"] == "BUILD"
    assert images == {BASE, GLOW}
    expected = {"Lit Panel", "Casing"}
    if with_list:
        expected.add("Lit Panel (Panel Atlas)")
        assert model["material_list"]["slots"]["ScannerSurface"] == [
            "Lit Panel (Panel Atlas)", "Casing (Uses custom shader)",
        ]
    assert set(library) == expected


def test_filtered_model_does_not_suppress_cross_source_collision(tmp_path):
    companions = tmp_path / "SourceFiles"
    companions.mkdir()
    (companions / "trialscanner.FBX").write_bytes(b"different")
    entries, *_ = filtered(tmp_path, "Nested/TrialScanner", external=companions,
                           assets={MODEL: ("Assets/Nested/TrialScanner.fbx", b"original")})
    assert len(entries) == 2
    assert all(row["status"] == "HOLD" and "different bytes" in row["reasons"][0] for row in entries)


@pytest.mark.parametrize("change", ["gone", "duplicate", "same-size-path"])
def test_filtered_pass_checks_all_members(tmp_path, change):
    path = pack(tmp_path / "asset.unitypackage")
    index = PackArchive(path)
    temp = BytesIO()
    with tarfile.open(path) as source, tarfile.open(fileobj=temp, mode="w:gz") as out:
        for member in source:
            if member.name == f"{GLOW}/pathname":
                if change == "gone":
                    continue
                if change == "same-size-path":
                    out.addfile(member, BytesIO(b"Assets/Fixture/Blue.png"))
                    continue
                out.addfile(member, source.extractfile(member))
            out.addfile(member, source.extractfile(member))
    path.write_bytes(temp.getvalue())
    with pytest.raises(Hold, match="changed between archive passes"):
        index.read_assets({BASE}, set(), {})


def test_unknown_package_filter_is_held(tmp_path):
    entries, _, library, _ = filtered(tmp_path, "PanelSurface.mat", importers={
        BASE: "TextureImporter:\n  textureSettings:\n    filterMode: 99\n",
    })
    material, = [row for row in entries if row["source"]["class"] == "Material"]
    assert material["status"] == "HOLD"
    assert "filterMode=99" in material["reasons"][0] == library["Lit Panel"][0]["error"]


def test_package_trilinear_uses_disclosed_base_level_preview(tmp_path):
    _, _, library, _ = filtered(tmp_path, "PanelSurface.mat", importers={
        BASE: "TextureImporter:\n  textureSettings:\n    filterMode: 2\n  mipmaps:\n    enableMipMap: 1\n",
    })
    material, = library["Lit Panel"]
    image = material["images"][material["spec"]["base"]["image"]]
    assert image["filter"] == 1 and image["source_filter"] == 2
    assert any("mip sampling requires review" in reason for reason in material["spec"]["approximation"]["reasons"])
