//! Finite offline skin proof profiles; this does not assemble a Blender rig.
use super::{verified, CAP};
use crate::extract_native::validate_player_layout;
use anyhow::{bail, ensure, Context, Result};
use gda_core::sha256_bytes;
use gda_unity::{raw, serialized, skin, unityfs};
use serde_json::{json, Value};
use std::{collections::BTreeSet, path::Path};

const PLAYER: &str = "2019.4.26f1";

struct Profile {
    bundle: &'static str,
    bundle_size: u64,
    bundle_sha: &'static str,
    member: &'static str,
    path_id: i64,
    mesh_size: usize,
    mesh_sha: &'static str,
}

fn profile(name: &str) -> Result<Profile> {
    Ok(match name {
        "ruby-springfield" => Profile {
            bundle: "mognol/StreamingAssets/Standalone/Bundles/basespringfield",
            bundle_size: 26_057_679,
            bundle_sha: "845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec",
            member: "CAB-203946be00d5f24b28079829844d81ec",
            path_id: 405341088720657556,
            mesh_size: 722_260,
            mesh_sha: "0cd9aae9184f0662c6f0cba443de93262deaca758b35cdcc4ab0240c891dbead",
        },
        "genericman-a" => Profile {
            bundle: "mognol/StreamingAssets/Standalone/Bundles/base",
            bundle_size: 64_061_143,
            bundle_sha: "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
            member: "CAB-402b8a2afe05cda8cb99607455efc87b",
            path_id: 3547654836310425599,
            mesh_size: 296_624,
            mesh_sha: "589e78bccfb334481ef80da33f4fcb2f44b189c8a20c11a1cd3d2a02bca8d38f",
        },
        _ => bail!("unsupported skin-source profile"),
    })
}

pub(crate) fn inspect(source: &Path, name: &str, bits: bool) -> Result<Value> {
    let p = profile(name)?;
    let root = source.canonicalize().context("resolve skin-source root")?;
    let data =
        verified(&root, p.bundle, p.bundle_size, p.bundle_sha).context("skin-source bundle")?;
    let archive = unityfs::parse(&data, CAP)?;
    let mut nodes = archive.nodes.iter().filter(|n| n.path == p.member);
    let node = nodes
        .next()
        .context("missing skin-source serialized member")?;
    ensure!(
        nodes.next().is_none(),
        "duplicate skin-source serialized member"
    );
    let member = raw::slice(&archive.data, node.offset, node.size)?;
    validate_player_layout(member)?;

    let objects = serialized::objects(member)?;
    let mut matching = objects.iter().filter(|o| o.path_id == p.path_id);
    let obj = matching.next().context("missing skin-source Mesh PathID")?;
    ensure!(
        matching.next().is_none() && obj.class_id == 43 && obj.size == p.mesh_size,
        "skin-source PathID is not a unique exact-size Mesh"
    );
    let mesh = raw::slice(member, obj.offset, obj.size)?;
    let digest = sha256_bytes(mesh);
    ensure!(digest == p.mesh_sha, "skin-source object digest differs");
    let decoded = skin::decode_inline(mesh, PLAYER)?;
    let used: BTreeSet<_> = decoded
        .vertices
        .iter()
        .flat_map(|v| v.weights.iter().zip(v.joint_indices))
        .filter_map(|(&weight, i)| (weight > 0.0).then_some(i))
        .collect();
    let raw = if bits {
        let inverse_binds_bits: Vec<_> = decoded
            .inverse_binds
            .iter()
            .map(|m| m.map(|row| row.map(f32::to_bits)))
            .collect();
        let vertices: Vec<_> = decoded
            .vertices
            .iter()
            .map(|v| {
                json!({
                    "weights_bits": v.weights.map(f32::to_bits),
                    "joint_indices": v.joint_indices
                })
            })
            .collect();
        Some(json!({
            "inverse_binds_bits": inverse_binds_bits,
            "vertices": vertices,
            "bone_name_hashes": decoded.bone_name_hashes,
            "root_bone_name_hash": decoded.root_bone_name_hash
        }))
    } else {
        None
    };
    let mut report = json!({
        "schema": "gdatb.skin-source.v1",
        "profile": name,
        "source": {
            "path": p.bundle,
            "sha256": p.bundle_sha,
            "member": p.member,
            "path_id": p.path_id.to_string(),
            "class": 43,
            "object_sha256": digest
        },
        "vertex_count": decoded.vertices.len(),
        "bind_count": decoded.inverse_binds.len(),
        "weighted_joint_count": used.len(),
        "inverse_binds_sha256": sha256_bytes(decoded.inverse_bind_bytes),
        "weights_sha256": sha256_bytes(decoded.weight_stream_bytes),
        "scope": "SERIALIZED_MESH_WEIGHTS_AND_BINDS_ONLY",
        "ready": false,
        "runtime_verified": false
    });
    if let Some(raw) = raw {
        report["raw"] = raw;
    }
    Ok(report)
}
