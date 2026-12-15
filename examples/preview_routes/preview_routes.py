"""Exact offline preview routing only; this module never executes a stage."""
from dataclasses import dataclass
import errno
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import re
import stat

REVISION="7434ed26b262e759e3f68fed759dfc77f2ca73c0"
PFX="mognol/StreamingAssets/Standalone/Bundles/"
HEX64=re.compile(r"[0-9a-f]{64}")
PID=re.compile(r"-?(?:0|[1-9][0-9]{0,18})")
REQUEST_FIELDS=frozenset(("source_revision","bundle","member","path_id","kind",
                          "owner_payload_sha256","output_scope"))
BUNDLE_HASHES={
    "base":"77a9289c3490000ae01ba021c74b5794588313956ece3207c8357bba4287dbbb",
    "basecityofsun":"d9a34e9faf13cd0437a2cc15ed2059811471d776758268144c3163413ce554cf",
    "basespringfield":"845f9c24cec418baaf1bfd71782285a9edefaa69d1cb1c3575d045fcc2500dec",
    "aldaengine":"d5e0fe2374d0a1f0af018e82d8129021488df7b31419cccdd5086f3d6938a9d2",
    "springfield":"3b96e90072266f182c0fe4b362c81fec5d5f02091272939afe6686b8a98f7dc2",
    "nonsceneenemiescityofsun":"af2d65c7e875ca7c3beac3522cf3b614ac30993169b0dc49d0621f961a4b8bc8",
    "cityofsuntrainstation":"993ab77253b2deedd1cd3f2ec69fdc00e059dd8a911de6d03eaa2db88604c142",
    "cityofsuntrainstation.manifest":"c427050a1bcfa6475759485aec4dc3c8e89a1fc2b1072ba98d0befa392cb8d08",
    "Bundles.manifest":"945ab4623b523a2c3c79a6b0cfa9f5105b3577254cb107970bf8df63783588d2",
}

def source(*names):
    return tuple((PFX+n,BUNDLE_HASHES[n]) for n in names)

def load_locks():
    path=Path(__file__).with_name("reviewed_recipes.json")
    if path.is_symlink() or not path.is_file() or path.stat().st_size>32<<10:
        raise ValueError("missing exact reviewed recipe lock")
    data=path.read_bytes()
    if sha256(data).hexdigest()!=LOCKED_RECIPE_SHA:
        raise ValueError("wrong reviewed recipe lock")
    return json.loads(data)

@dataclass(frozen=True,slots=True)
class Route:
    name:str
    bundle:str
    member:str
    path_id:str
    kind:str
    raw_sha256:str
    artifact:str
    preview_kind:str
    source_pins:tuple[tuple[str,str],...]
    recipe_pins:tuple[tuple[str,str],...]
    phases:tuple[tuple[str,...],...]

    @property
    def selector(self):
        return dict(source_revision=REVISION,bundle=self.bundle,member=self.member,path_id=self.path_id,
                    kind=self.kind,owner_payload_sha256=self.raw_sha256)

def make_routes(locks):
    def recipes(family):
        return tuple(sorted(locks[family].items()))
    BL=("BLENDER","-b","--factory-startup","--disable-autoexec","-t","1","--python-exit-code","1","--python")
    def characters(name,bundle,member,pid,raw,artifact,pins,qa_name,qa_target):
        p="character_pilot/"
        return Route(name,PFX+bundle,member,pid,"GameObject",raw,artifact,"SOURCE_RIG_ACTION_PREVIEW_ONLY",
            pins, recipes("character"),
            (("PYTHON","-B","REPO/examples/"+p+"source_stage.py",name,"SOURCE","LEGACY50","STAGE"),
             (*BL,"REPO/examples/"+p+"write_blend.py","--",name,"STAGE","LEGACY50"),
             ("PYTHON","-B","REPO/examples/"+p+"qa_"+qa_name+"_source.py","SOURCE","REPO/docs/baseline.json","NATIVE_QA"),
             (*BL,"REPO/examples/"+p+"qa_"+qa_name+".py","--","NATIVE_QA","STAGE/spec.json","ARTIFACT","--lod","0"),
             (*BL,"REPO/examples/"+p+"verify_character_playback.py","--","STAGE/action-oracle.json","ARTIFACT","ACTION_RECEIPT"),
             ("PYTHON","-B","REPO/examples/"+p+"source_review.py","SOURCE","GEOMETRY_QA"),
             (*BL,"REPO/examples/"+p+"verify_next_materials.py","--",qa_target,"GEOMETRY_QA","STAGE/spec.json","ARTIFACT","--legacy","LEGACY50"),
             ("PYTHON","-B","REPO/examples/"+p+"qa_privacy.py","ARTIFACT")))
    ruby=characters("ruby-springfield","springfield","BuildPlayer-Springfield","2401",
        "1f10558eb57ee84c6d43191f4f8902018adea623d9af5630cb4a475ff96a3add","Ruby-Springfield-Source-Walk.blend",
        source("base","basecityofsun","basespringfield","aldaengine","springfield"),"ruby","Ruby_RIG@Springfield")
    guy=characters("genericman-a","basecityofsun","CAB-6c8ca290717211f4e29460929bba8cb9","-750620414108137809",
        "4fdfba7cfb69a1bd742db0964b60467cc46d801b315c18e9b81ce00aed01545d","GenericMan-A-Source-Walk.blend",
        source("base","basecityofsun","basespringfield","aldaengine","springfield"),"generic","GenericMan_A_RIG")
    w="worm_pilot/"
    worm=Route("worm-city",PFX+"nonsceneenemiescityofsun","CAB-6e775b8e51749402fec05c7c80d7493b",
        "-8860596164607388248","GameObject","71178db688709229a54c44c3bf42f5b0ab3cb57b29b24ea29fa02804edd1daeb",
        "Worm-CityOfSun-Source-Walk.blend","SOURCE_RIG_ACTION_PREVIEW_ONLY",
        source("base","basecityofsun","basespringfield","aldaengine","nonsceneenemiescityofsun"),recipes("worm"),
        (("PYTHON","-B","REPO/examples/"+w+"worm_stage.py","SOURCE","LEGACY43","STAGE"),
         (*BL,"REPO/examples/"+w+"write_worm.py","--","STAGE","LEGACY43"),
         (*BL,"REPO/examples/"+w+"verify_worm.py","--","STAGE","LEGACY43","ARTIFACT","QA_RECEIPT"),
         ("PYTHON","-B","REPO/examples/"+w+"qa_privacy.py","ARTIFACT")))
    m="scene_pilot/"
    poles=Route("trainstation-powerpoles",PFX+"cityofsuntrainstation","BuildPlayer-TrainStation","4866","Transform",
        "a1533552a5ecd6b1cd35068a6afdfb3fb7b909df3ed43c7c25d509ebd2976e66","TrainStation-Block6-Power-Poles.blend",
        "AUTHORED_STATIC_SUBTREE_PREVIEW_ONLY",
        source("base","basespringfield","aldaengine","cityofsuntrainstation","cityofsuntrainstation.manifest","Bundles.manifest"),
        recipes("map"),
        (("PYTHON","-B","REPO/examples/"+m+"source_map.py","--source","SOURCE","--legacy","LEGACY50","STAGE"),
         (*BL,"REPO/examples/"+m+"blender_map.py","--","make","STAGE","ARTIFACT","THUMBNAIL","--legacy","LEGACY50",
          "--character-witness","REPO/examples/character_pilot"),
         (*BL,"REPO/examples/"+m+"blender_map.py","--","verify","STAGE","RELOCATED_ARTIFACT","QA_RECEIPT","--legacy","LEGACY50",
          "--character-witness","REPO/examples/character_pilot"),
         ("PYTHON","-B","REPO/examples/character_pilot/qa_privacy.py","ARTIFACT")))
    return ruby,guy,worm,poles

# The recorded digests are exact reviewed code, not a trust claim about
# arbitrary caller-supplied recipes. Separately, each producer pins its worker.
LOCKED_RECIPE_SHA="ac3343b139cc47ce739c49fb4edeaeb515431d34406a96a05963fc4650815d55"
ROUTES=make_routes(load_locks())

def choose(selection):
    # Signed PathIDs in JSON use canonical decimal strings (never rounded by JS).
    if type(selection) is not dict or set(selection)!=REQUEST_FIELDS:
        return None
    if any(type(value) is not str for value in selection.values()):
        return None
    p=selection["path_id"]
    if not PID.fullmatch(p) or str(int(p))!=p or not -(2**63)<=int(p)<2**63:
        return None
    if (selection["output_scope"]!="authored-preview" or not HEX64.fullmatch(selection["owner_payload_sha256"])):
        return None
    subject={k:v for k,v in selection.items() if k!="output_scope"}
    hits=[r for r in ROUTES if r.selector==subject]
    if len(hits)!=1:
        return None
    return hits[0]

def validate_pins(root,pins,label):
    """Check named regular files under directory handles with no symlink following."""
    root=Path(root)
    if not root.is_absolute():
        return label+"_UNSAFE_PATH",""
    try:
        if root.resolve(strict=True)!=root:
            return label+"_UNSAFE_PATH",""
    except OSError:
        return label+"_FILE_MISSING",""
    flags=os.O_NOFOLLOW|os.O_CLOEXEC
    for rel,want in pins:
        parts=rel.split("/")
        if any(part in {"",".",".."} for part in parts) or "\\" in rel or any(":" in part for part in parts):
            return label+"_UNSAFE_PATH",rel
        fd=None
        try:
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|flags)
            for piece in parts[:-1]:
                new=os.open(piece,os.O_RDONLY|os.O_DIRECTORY|flags,dir_fd=fd)
                os.close(fd)
                fd=new
            final=os.open(parts[-1],os.O_RDONLY|os.O_NONBLOCK|flags,dir_fd=fd)
            with os.fdopen(final,"rb") as f:
                a=os.fstat(f.fileno())
                cap=(512 if label=="SOURCE" else 8)<<20
                if not stat.S_ISREG(a.st_mode) or not 0<a.st_size<=cap:
                    return label+"_UNSAFE_PATH",rel
                actual=file_digest(f,"sha256").hexdigest()
                b=os.fstat(f.fileno())
                snapshot=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns)
                if actual!=want or snapshot(a)!=snapshot(b):
                    return label+"_HASH_MISMATCH",rel
        except FileNotFoundError:
            return label+"_FILE_MISSING",rel
        except OSError as e:
            return label+("_UNSAFE_PATH" if e.errno in (errno.ELOOP,errno.ENOTDIR) else "_IO_ERROR"),rel
        finally:
            if fd is not None: os.close(fd)
    return None,None

def plan_preview(selection,source_root,recipes_root):
    r=choose(selection)
    report=dict(schema="gdatb.reviewed-preview-plan.v1",status="HOLD",verified_output=False,
                runtime_verified=False,ready=False)
    if r is None:
        return report | {"cause":"NO_EXACT_REVIEWED_ROUTE"}
    for root,pins,label in ((source_root,r.source_pins,"SOURCE"),(recipes_root,r.recipe_pins,"RECIPE")):
        mismatch,rel=validate_pins(root,pins,label)
        if mismatch:
            return report | {"route":r.name,"cause":mismatch,"input":rel}
    return report | dict(status="PREVIEW_ROUTE_PLAN",execution="PLAN_ONLY",route=r.name,preview_scope=r.preview_kind,
                         artifact_name=r.artifact,source_pins_verified=len(r.source_pins),
                         recipe_pins_verified=len(r.recipe_pins),argv_templates=r.phases,
                         preflight=dict(relocate_artifact_for_verifier=r.name=="trainstation-powerpoles",
                            map_writer_clean_home=r.name=="trainstation-powerpoles",
                            keep_private_before_all_gates_pass=True),
                         workspace_policy=dict(max_blender_workers=1,stage_directory="new",
                            shell=False,source="read_only",verify_after_build=True,
                            requires_single_writer_lease=True,network_or_game_executable=False))
