"""Blender-side regression for an authored, nearly antiparallel bind frame."""

import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gametoblend.blender_worker import (
    UNITY_TO_BLEND,
    create_skin,
    tag,
    translated_bind,
    verify_skin,
)
from gametoblend.common import Hold

destination = Path(sys.argv[-1]) / "Near-Axis-Bind-Canary.blend"
bpy.ops.wm.read_factory_settings(use_empty=True)
collection = bpy.data.collections.new("Near-Axis Bind Canary")
bpy.context.scene.collection.children.link(collection)
collection.asset_mark()

# Two near-antiparallel frames captured from a deterministic synthetic sweep,
# not game matrices. Model a finger parented to an arm.
arm = Matrix((
    (-.2688271403312683, -.0006929002120159566, .9631881713867188, -.7863543033599854),
    (.0015495207626372576, -.9999987483024597, -.0002869077434297651, .0869474709033966),
    (.9631872177124023, .001415351522155106, .2688278555870056, .5254728198051453),
    (0.0, 0.0, 0.0, 1.0),
))
# Source frame whose direction is almost opposite Blender's +Y bone axis.
direction = Vector((.00012, -1., .000115)).normalized()
forward = direction.cross(Vector((1., 0., 0.))).normalized()
across = direction.cross(forward).normalized()
finger = Matrix((across, direction, forward)).transposed().to_4x4()
finger.translation = (-.613474428653717, .9809085130691528, .7353082895278931)


uids = ("root", "arm", "finger")
rest = (Matrix.Identity(4), arm, finger)
nodes = {}
for i, (uid, pose) in enumerate(zip(uids, rest, strict=True)):
    node = tag(bpy.data.objects.new(uid, None), uid, uid)
    collection.objects.link(node)
    if i:
        node.parent = nodes[uids[i - 1]]
        node.matrix_basis = rest[i - 1].inverted() @ pose
    else:
        node.matrix_basis = pose
    nodes[uid] = node

points = [(0., 0., 0.), (1., 0., 0.), (0., 1., 0.)]
mesh = bpy.data.meshes.new("Synthetic triangle")
mesh.from_pydata(points, [], [(0, 1, 2)])
obj = tag(bpy.data.objects.new("Skin", mesh), "near-axis", "Skin")
collection.objects.link(obj)
renderer = {
    "id": "near-axis",
    "skin": {
        "bones": list(uids),
        "bind": [list(map(list, UNITY_TO_BLEND @ m.inverted() @ UNITY_TO_BLEND)) for m in rest],
        "weights": [[[0, 1.]], [[1, 1.]], [[0, .25], [1, .25], [2, .5]]],
    },
}
expected_bind = {
    uid: translated_bind(bind) for uid, bind in zip(uids, renderer["skin"]["bind"], strict=True)
}
create_skin(collection, renderer, obj, nodes)

for unsupported in (
    Matrix.Diagonal((2., 1., 1., 1.)),
    Matrix.Diagonal((-1., 1., 1., 1.)),
    Matrix(((1., .15, 0., 0.), (0., 1., 0., 0.), (0., 0., 1., 0.), (0., 0., 0., 1.))),
):
    try:
        translated_bind(unsupported)
    except Hold as exc:
        assert "Scaled, sheared, or mirrored" in str(exc)
    else:
        raise AssertionError("Non-rigid source bind must still HOLD")


def verify(stage):
    nodes = {node["unity_id"]: node for node in bpy.data.collections[collection_name].objects
             if node.type == "EMPTY"}
    obj = bpy.data.objects["Skin"]
    arm_delta = Vector((.45, -.25, .2))
    finger_delta = Vector((-.1, .3, .08))
    finger_local_delta = arm.to_3x3().inverted() @ finger_delta
    movement = [Vector(), arm_delta, .75 * arm_delta + .5 * finger_delta]
    for step in (0, 1):
        if step:
            nodes["arm"].location += arm_delta
            nodes["finger"].location += finger_local_delta
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        bones = {b["unity_transform"]: b for b in obj.modifiers["Unity Skin"].object.data.bones}
        for uid in ("arm", "finger"):
            error = max(abs(a - b) for row, expected in zip(obj.modifiers["Unity Skin"].object.matrix_basis @ bones[uid].matrix_local, expected_bind[uid])
                        for a, b in zip(row, expected))
            print(f"{stage}: pose {step}, {uid} bind maximum error {error:.9g}", flush=True)
        verify_skin(obj, renderer, nodes, depsgraph)
        assert bones["arm"].parent == bones["root"] and bones["finger"].parent == bones["arm"]
        evaluated = obj.evaluated_get(depsgraph)
        for point, shift, vertex in zip(points, movement, evaluated.data.vertices, strict=True):
            assert (vertex.co - (Vector(point) + step * shift)).length < 0.00015, (
                stage, step, vertex.index, tuple(vertex.co)
            )
    # The rotated storage frame is only a representation; a modified frame,
    # a miswired source target or a changed weight must still be rejected.
    rig = obj.modifiers["Unity Skin"].object
    assert abs(rig.matrix_basis[1][1]) < 1e-6

    def rejects(reason):
        bpy.context.view_layer.update()
        try:
            verify_skin(obj, renderer, nodes, bpy.context.evaluated_depsgraph_get())
        except Hold as error:
            assert reason in str(error), str(error)
        else:
            raise AssertionError(f"{stage}: failed to reject {reason}")

    basis = rig.matrix_basis.copy()
    rig.matrix_basis = Matrix.Scale(1.1, 4) @ basis
    rejects("Skin bind coordinate frame changed")
    rig.matrix_basis = basis
    constraint = rig.pose.bones[bones["finger"].name].constraints["Unity Transform"]
    constraint.target = nodes["arm"]
    rejects("Skin does not follow the source Transform")
    constraint.target = nodes["finger"]
    group = obj.vertex_groups[bones["finger"].name]
    group.add([2], .4, "REPLACE")
    rejects("Source skin weights changed")
    group.add([2], .5, "REPLACE")
    nodes["arm"].location -= arm_delta
    nodes["finger"].location -= finger_local_delta
    bpy.context.view_layer.update()


collection_name = collection.name
verify("constructed")
bpy.ops.wm.save_as_mainfile(filepath=str(destination))
bpy.ops.wm.open_mainfile(filepath=str(destination), use_scripts=False)
verify("reopened")
bpy.ops.wm.read_factory_settings(use_empty=True)
with bpy.data.libraries.load(str(destination), link=False, assets_only=True) as (source, output):
    assert collection_name in source.collections
    output.collections = [collection_name]
bpy.context.scene.collection.children.link(output.collections[0])
verify("appended")
