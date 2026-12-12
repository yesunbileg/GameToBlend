from gametoblend import pipeline
from gametoblend.common import file_hash


def test_valid_hashes_do_not_mask_partial_worker_checks(tmp_path):
    for name in ("f.blend", "f.png"):
        (tmp_path / name).write_bytes(name.encode())
    report = {"file": "f.blend", "preview": "f.png", "id": "root", "catalog": "assets",
              "checks": ["geometry"], "hashes": {"blend": file_hash(tmp_path / "f.blend"),
                                                  "preview": file_hash(tmp_path / "f.png")}}
    assert "collection_append" in pipeline.compile_result_error(tmp_path, report)
    entry = {"id": "root", "features": {"skin": True, "packed_animation": True}}
    report["checks"] = sorted(pipeline.required_checks({}, {}))
    assert "skin_weights" in pipeline.compile_result_error(tmp_path, report, entry, "assets")
    report["checks"] = sorted(pipeline.required_checks(entry, {}))
    assert pipeline.compile_result_error(tmp_path, report, entry, "assets") is None
    assert "catalog" in pipeline.compile_result_error(tmp_path, report, entry, "preview")
    assert "identity" in pipeline.compile_result_error(tmp_path, report, {"id": "other"}, "assets")
    report["provenance"] = {"status": "READY"}
    assert "provenance" in pipeline.compile_result_error(tmp_path, report, entry, "assets")


def test_feature_specific_checks_include_layer_mappings_and_fbx_owners():
    entry = {"features": {"adapter": "unitypackage-fbx"}}
    provenance = {"fbx_action_bindings": [{"clip": "test"}],
                  "material_approximations": [{"layer": {"texture_slot": "layer"}, "emission": {"channel": "rgb"}}]}
    checks = pipeline.required_checks(entry, provenance)
    assert {"surface_layer_mapping", "fbx_action_owner_bindings", "emission_mapping",
            "fbx_import_preservation", "live_material_graph", "collection_append"} <= checks
