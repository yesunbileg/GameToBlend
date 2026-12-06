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
finger = Matrix((
    (.6074758172035217, -.0012606317177414894, -.7943371534347534, -.613474428653717),
    (.0005927590536884964, -.9999977350234985, .002040337072685361, .9809085130691528),
    (-.7943379282951355, -.001710306154564023, -.6074736714363098, .7353082895278931),
    (0.0, 0.0, 0.0, 1.0),
))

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

try:
    translated_bind(Matrix.Diagonal((2., 1., 1., 1.)))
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
            error = max(abs(a - b) for row, expected in zip(bones[uid].matrix_local, expected_bind[uid])
                        for a, b in zip(row, expected))
            print(f"{stage}: pose {step}, {uid} bind maximum error {error:.9g}", flush=True)
        verify_skin(obj, renderer, nodes, depsgraph)
        assert bones["arm"].parent == bones["root"] and bones["finger"].parent == bones["arm"]
        evaluated = obj.evaluated_get(depsgraph)
        for point, shift, vertex in zip(points, movement, evaluated.data.vertices, strict=True):
            assert (vertex.co - (Vector(point) + step * shift)).length < 0.00015, (
                stage, step, vertex.index, tuple(vertex.co)
            )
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
