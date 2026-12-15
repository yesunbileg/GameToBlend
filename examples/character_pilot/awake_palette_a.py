"""Opt-in GenericMan_A authored Awake RGB preview. No other owner/variant."""
import hashlib
from math import floor, isfinite
from pathlib import Path
import struct

PFX = "mognol/StreamingAssets/Standalone/Bundles/"
CITY = "CAB-6c8ca290717211f4e29460929bba8cb9"
BASE = "CAB-402b8a2afe05cda8cb99607455efc87b"
SPRING = "CAB-203946be00d5f24b28079829844d81ec"
ENGINE = "CAB-7045c99615e466a3a6cd2ede34fcf05f"
ROOT = "4fdfba7cfb69a1bd742db0964b60467cc46d801b315c18e9b81ce00aed01545d"
ROOT_PID = -750620414108137809
SETTER_PID = 155308465621496193
SETTER_SHA = "bf24d7658ff8544bff89f9dd8a315be0ed379ef51908527df8a0bf87d67d5a6f"
SCRIPT_PID = -7974183486623359916
SCRIPT_SHA = "3eab5b0310e33105d2f9ece884d37a827dccf42c4b9cd6285b9d06c15313052b"
DLL_SHA = "b08666fd79eb8b95b773f6a012236affba1e46b3ac609d923a3910401f2a5012"
PALETTE_SHA = "86e0ebf00ea72384b7bdad414a86d74f3043175d62d84a9a24e6eafab3011951"
MATERIAL = "35f148a9a3ec8cb107f7957d"
MATERIAL_PID = -2243208199434059662
MATERIAL_SHA = "f3cfd00182df77cc5b76f2cfd38d1c451f59bc14c8aa8c406b8279ff9d662b0c"
SHADER_PID = 1065146316199788256
SHADER_SHA = "cff963c666121db2432acf4fd5bb9b534680dfcfd4c867e746232b2ae9601e59"
TEXTURE = "086708ba0a8e750242b85f5c"
TEXTURE_PID = 3796775997050207575
TEXTURE_SHA = "a2260645a7a2a0f008c1452c38edc5eba61491d6490a8fd56362cf4680e5a5ec"
PNG_SHA = "a8e86afa11b9a169385e1e6df70feea28aad31fd2a281ed33a8914fd919b5fcb"
STREAM_SHA = "22f9e5aa9bb3300c458a35648862f30b256fb071e62c610fd6af55c6136e20cb"
ATTRIBUTE = "UnityAwakePaletteRGB"
WRAP = 0.8999999761581421
TINT = [1.0, 1.0, 1.0, 0.0]
SOURCE = {
    CITY: ("basecityofsun", "d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf"),
    BASE: ("base", "77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb"),
    ENGINE: ("aldaengine", "d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2"),
    SPRING: ("basespringfield", "845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec"),
}
MESHES = {
    "44dc0a368526252e63962501": (
        BASE, 3547654836310425599, 3315, 1960,
        "589e78bccfb334481ef80da33f4fcb2f44b189c8a20c11a1cd3d2a02bca8d38f",
        "bc9db5d1931182cc72c298e4ad2102857ef8b5905024a1f28886837500bee927",
        "6e119a4c611477f00cab80ceb48a7ba86714d0907d1cce170ed9546902d3af04"),
    "a1a17903e87314fa19169fae": (
        SPRING, -398905764407072385, 324, 120,
        "c76af794795ff9f88b69e3f0535b22d882859d5dd4d222c79294114eac523355",
        "ff0fa02216692fbad771f52f40c5e306df35490c7e01bf8e96bac21b63d23f68",
        "12b72660b7d5240d492675b1fb0682638cf63cbcfaf2a80e343191c26166b007"),
}
BINDINGS = {
    6078151150677369583: ("SkinnedMeshRenderer", ROOT_PID, "44dc0a368526252e63962501",
                          "641b6eca77c4e32c9511cd300c7bbdef1613668f5121742f0dbccda02eeb03f3"),
    7093301148379970586: ("MeshRenderer", -7573653061664761334, "a1a17903e87314fa19169fae",
                          "ffac97316b3cfb43d0fb4e877bf531611dbe12ae067f5186d6e1e31013e2f67c"),
}


def require(ok, label):
    if not ok:
        raise ValueError("GenericMan_A palette: " + label)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _hash_file(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _pallet(p):
    require(len(p) == 16 and all(len(v) == 4 and v[3] == 1
            and all(isfinite(c) and 0 <= c <= 1 for c in v) for v in p), "invalid authored palette")


def palette_points(uv2, faces, colors):
    """Exact if a triangle's three corners remain in one open UV2 bin."""
    _pallet(colors)
    require(bool(uv2) and all(len(pair) == 2 and all(isfinite(c) and 0 <= c < 1 for c in pair)
                             for pair in uv2), "source UV2 domain outside the reviewed 4x4 atlas")
    bins = [floor(4*u)*4 + floor(4*v) for u,v in uv2]
    cells = []
    for f in faces:
        require(len(f) == 3 and len(set(f)) == 3 and min(f) >= 0 and max(f) < len(uv2),
                "source triangle indices")
        b = {bins[i] for i in f}
        require(len(b) == 1, "face crosses the source palette boundary")
        cells.append(b.pop())
    return [colors[b][:] for b in bins], cells


def require_identity_st(textures):
    for k in ("_MainTex", "_texcoord", "_texcoord3"):
        q = textures.get(k, {})
        require(q.get("scale") == [1, 1] and q.get("offset") == [0, 0], f"unsupported {k} transform")


def _get(g, member, pid, kind, sha=None):
    serials = [f for f, where in g.sources.items() if f.name == member
               and where[0] == PFX + SOURCE[member][0]]
    require(len(serials) == 1, f"unique authored {member}")
    r = serials[0].objects.get(pid)
    require(r is not None and r.type.name == kind and
            (sha is None or _sha(r.get_raw_data()) == sha), f"exact {kind} PathID {pid}")
    return r


def _components(g, owner):
    out = [g.resolve(p.component) for p in g.get(owner).m_Component]
    require(len(out) == len(set(id(i) for i in out)), "duplicate owner components")
    return out


def _ancestry(g, r, root):
    seen=set()
    while True:
        require(id(r) not in seen and g.get(r).m_IsActive, "inactive or repeated render owner/parent")
        if r == root:
            return
        seen.add(id(r))
        trs = [q for q in _components(g, r) if q.type.name == "Transform"]
        require(len(trs) == 1, "unique Transform")
        tr, = trs
        t = g.get(tr)
        require(g.resolve(t.m_GameObject, "GameObject") == r, "bidirectional owner")
        parent = g.resolve(t.m_Father, "Transform")
        p = g.get(parent)
        require(sum(g.resolve(x, "Transform") == tr for x in p.m_Children) == 1,
                "bidirectional authored parent")
        r = g.resolve(p.m_GameObject, "GameObject")


def _verify_context(package):
    # The binder covers only a known local actor. The exact Awake program
    # routes the owner's data through Renderer.sharedMaterial.SetColorArray;
    # known code SHA is provenance for that reviewed behavior, not execution.
    state = getattr(package, "_gdatb_awake_a", None)
    if state is not None:
        return state
    g = package.graph
    for filename, expected in SOURCE.values():
        src = Path(g.root) / PFX / filename
        require(src.is_file() and not src.is_symlink() and _hash_file(src) == expected,
                f"exact Source digest {filename}")
    r = _get(g, CITY, ROOT_PID, "GameObject", ROOT)
    require(package.entry["id"] == g.identity(r) and package.cache.material_preview
            and not package.cache.index_only, "must be the opt-in GenericMan_A preview")
    s = _get(g, CITY, SETTER_PID, "MonoBehaviour", SETTER_SHA)
    source = s.parse_as_dict()
    script = _get(g, CITY, SCRIPT_PID, "MonoScript", SCRIPT_SHA)
    require(s in _components(g, r) and
            set(source) == {"m_GameObject", "m_Enabled", "m_Script", "m_Name", "data", "useAwake", "debugMode"}
            and source["m_GameObject"] == {"m_FileID":0, "m_PathID":ROOT_PID}
            and source["m_Script"] == {"m_FileID":0, "m_PathID":SCRIPT_PID}
            and source["m_Enabled"] == source["useAwake"] == source["debugMode"] == 1
            and source["m_Name"] == ""
            and (g.get(script).m_AssemblyName,g.get(script).m_Namespace,g.get(script).m_ClassName)
            == ("WalkingZombie.dll","WalkingZombie","CWzCustomColorsSetter"),
            "direct typed and enabled authored Awake palette")
    p = source["data"]
    require(isinstance(p,list) and all(isinstance(v,dict) and set(v) == set("rgba") for v in p),
            "typed source palette")
    palette = [[v[k] for k in "rgba"] for v in p]
    _pallet(palette)
    require(_sha(struct.pack("<64f", *(c for v in palette for c in v))) == PALETTE_SHA,
            "exact authored palette, no cross-actor transfer")
    material = _get(g, CITY, MATERIAL_PID, "Material", MATERIAL_SHA)
    require(g.identity(material) == MATERIAL, "exact material identity")
    for pid, (cls, owner_id, mesh_uid, sha) in BINDINGS.items():
        x = _get(g, CITY, pid, cls, sha)
        d = g.get(x)
        owner = g.resolve(d.m_GameObject, "GameObject")
        require(owner.path_id == owner_id and x in _components(g,owner),
                "exact body/hair ownership")
        _ancestry(g,owner,r)
        require(d.m_Enabled and [g.resolve(p,"Material") for p in d.m_Materials] == [material],
                "both exact renderers share one used material")
        if cls == "SkinnedMeshRenderer":
            require(owner == r and [q for q in _components(g,r) if q.type.name.endswith("Renderer")] == [x],
                    "unique Awake renderer on exact root")
            ptr = d.m_Mesh
        else:
            mf, = [q for q in _components(g,owner) if q.type.name == "MeshFilter"]
            require(g.resolve(g.get(mf).m_GameObject,"GameObject") == owner, "hair mesh owner")
            ptr = g.get(mf).m_Mesh
        mem, mesh_pid, _, _, digest, _, _ = MESHES[mesh_uid]
        require(g.resolve(ptr,"Mesh") == _get(g,mem,mesh_pid,"Mesh",digest), "exact palette mesh")
    package.link(r,"reviewed_authored_awake_palette",s)
    package.link(s,"reviewed_palette_scriptsymbol",script)
    package._gdatb_awake_a = dict(palette=palette, sha256=PALETTE_SHA, setter_path_id=str(SETTER_PID),
                                setter_sha256=SETTER_SHA, script_sha256=SCRIPT_SHA,
                                reviewed_assembly_sha256=DLL_SHA,
                                routing="Awake._CustomColorMap on owning renderer sharedMaterial",
                                scope="Isolated authored Awake preview; no later runtime writes or mask toggles")
    return package._gdatb_awake_a


def _unique(pairs,what):
    rows=list(pairs)
    result=dict(rows)
    require(len(result)==len(rows), f"duplicate {what} property")
    return result


def plan_material(package, reader):
    """Populate the exact WzCharacters slot; return False for unrelated stock materials."""
    g = package.graph
    uid = g.identity(reader)
    if uid != MATERIAL:
        return False
    authored = _verify_context(package)
    m = g.get(reader)
    require(_sha(reader.get_raw_data()) == MATERIAL_SHA and m.m_CustomRenderQueue == -1
            and not m.m_ShaderKeywords and not getattr(m,"m_ValidKeywords",None)
            and not m.disabledShaderPasses, "exact serialized material and pass state")
    if uid in package.materials:
        require(package.materials[uid].get("authored_awake_palette") == authored, "conflicting cached slot")
        return True
    src, shader_id = package.target(reader,"shader",m.m_Shader,"Shader")
    require(src == _get(g,ENGINE,SHADER_PID,"Shader",SHADER_SHA), "unknown shader bytecode")
    sp = m.m_SavedProperties
    floats = _unique(sp.m_Floats,"float")
    ints = _unique(sp.m_Ints or [],"int")
    colors = {k:[getattr(v,c) for c in "rgba"] for k,v in _unique(sp.m_Colors,"color").items()}
    texenvs = _unique(sp.m_TexEnvs,"texture")
    textures = {k:dict(reference=[v.m_Texture.m_FileID,str(v.m_Texture.m_PathID)] if v.m_Texture else None,
                       scale=[v.m_Scale.x,v.m_Scale.y],offset=[v.m_Offset.x,v.m_Offset.y])
                for k,v in texenvs.items()}
    require_identity_st(textures)
    require({k for k,v in textures.items() if v["reference"]} == {"_MainTex"} and
            all(k not in ints for k in ("_DISSOLVE","_LambertWrapHack","_OpacityMask")) and
            floats["_DISSOLVE"] == 0 and floats["_OpacityMask"] == 1
            and floats["_LambertWrapHack"] == WRAP and colors["_TintColorHack"] == TINT,
            "reviewed authored RGB-only controls")
    ar, aid = package.target(reader,"_MainTex",texenvs["_MainTex"].m_Texture,"Texture2D")
    require(aid == TEXTURE and ar == _get(g,BASE,TEXTURE_PID,"Texture2D",TEXTURE_SHA), "exact source atlas")
    tex=g.get(ar); settings=tex.m_TextureSettings
    require(tex.m_TextureFormat == 10 and tex.m_ColorSpace == 1 and tex.m_MipCount == 1 and
            (tex.m_Width,tex.m_Height,settings.m_FilterMode,settings.m_WrapU,settings.m_WrapV)
            == (1024,1024,1,0,0), "base mip sampler")
    image = package.cache.texture(ar)
    require(image["sha256"] == PNG_SHA and image["stream_info"]["sha256"] == STREAM_SHA
            and image["size"] == [1024,1024] and image["color_space"] == 1, "authored atlas PNG")
    tag = aid + "-packed"
    package.refs[uid]["name"] = m.m_Name
    package.refs[aid].update(name=tex.m_Name,source_sampler=dict(filter_mode=1,wrap_u=0,wrap_v=0,
                                                                wrap_w=0,mip_count=1,aniso=1,mip_bias=0.),
                             stream=image["stream"], stream_info=image["stream_info"])
    package.images[tag] = image | dict(id=tag,alpha_mode="CHANNEL_PACKED",
                                     planned_sampler=dict(filter_mode=1,wrap_mode=0,base_mip_only=False))
    package.materials[uid] = dict(
        id=uid,name=m.m_Name,shader="Custom/Standalone/WzCharacters",shader_id=shader_id,unlit=False,
        base=dict(image=tag,scale=[1,1],offset=[0,0]),tint=TINT[:],metallic=0.,roughness=.5,
        opacity=None,normal=None,emission=None,metallic_map=None,smoothness_map=None,
        cull="Back",vertex_color=ATTRIBUTE,retained_textures={},
        diffuse_clamp=dict(scale=WRAP,min=.1,max=3.),authored_awake_palette=authored,
        original=dict(floats=floats,ints=ints,colors=colors,texture_slots=textures,
                      keywords=[],render_queue=-1),
        approximation=dict(mapping_scope="pinned-genericman-a-shared-awake-uv2-rgb",
            reviewed_forward_pass="wzcharacters-awake-rgb-only",base_texture_slot="_MainTex",
            color_property="_TintColorHack",base_texture_alpha="not_sampled",
            cull=dict(mode="Back",scope="rendered_surface_only"),
            retained_texture_slots=[],unretained_texture_slots={},
            reasons=["Exact authored Awake palette on body and hair. Later shared material writes,",
                     "Unity lighting, transparency pass order and runtime visibility are not verified."]))
    return True


def palette_rows(package, mesh, material):
    """Verified separately authored color attribute; never overwrites UnityColor or UV2."""
    proof=_verify_context(package)
    require(material["id"] == MATERIAL and material["vertex_color"] == ATTRIBUTE and
            material["authored_awake_palette"] == proof, "explicit reviewed vertex input")
    uid=mesh["id"]
    require(uid in MESHES, "no palette borrowing onto another mesh")
    mem,pid,n,f,mesh_sha,uv_sha,face_sha=MESHES[uid]
    _get(package.graph,mem,pid,"Mesh",mesh_sha)
    uv=mesh["uvs"].get("UV2")
    faces=mesh["faces"]
    require(uv and len(uv)==len(mesh["vertices"])==n and len(faces)==f
            and mesh["submeshes"]==1 and mesh["slots"]==[0]*f, "exact used source slot and UV2")
    values,cells = palette_points(uv,faces,proof["palette"])
    require(_sha(b"".join(struct.pack("<2f",*x) for x in uv))==uv_sha
            and _sha(b"".join(struct.pack("<3I",*x) for x in faces))==face_sha,
            "raw source UV2 and ordered face proof")
    return values
