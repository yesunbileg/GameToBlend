mod backend;
mod placement_roster;
mod scan;
use anyhow::{bail, ensure, Context, Result};
use gda_catalog::Catalog;
use gda_core::{inspect_bank, sha256_file};
use serde_json::{json, Value};
use std::{
    env,
    fs::{self, File},
    io::BufReader,
    path::Path,
};
fn read_json(p: &str) -> Result<Value> {
    Ok(serde_json::from_reader(BufReader::new(File::open(p)?))?)
}
fn run() -> Result<()> {
    let a: Vec<String> = env::args().skip(1).collect();
    match a.first().map(String::as_str) {
        Some("simulate") if (2..=3).contains(&a.len()) => {
            let report = backend::offline::simulate(Path::new(&a[1]), a.get(2).map(Path::new))?;
            println!("{report}");
        }
        Some("inspect-events") if (5..=6).contains(&a.len()) => {
            let report = backend::offline::inspect_events(
                Path::new(&a[1]), &a[2], &a[3], &a[4], a.get(5).map(Path::new),
            )?;
            println!("{report}");
        }
        Some("compare-materials") if a.len() == 2 => {
            println!("{}", backend::offline::compare_materials(Path::new(&a[1]))?);
        }
        Some("texture-census") if a.len() == 3 => {
            backend::texture_v2::run(Path::new(&a[1]), Path::new(&a[2]))?;
        }
        Some("static-worker") if a.len() == 3 || (a.len() == 4 && a[3] == "--census") => {
            backend::static_worker::run(Path::new(&a[1]), Path::new(&a[2]), a.len() == 4)?;
        }
        Some("static-slots") if a.len() == 5 => {
            let packet = backend::static_packet::export_slots(Path::new(&a[1]), &a[2], &a[3], Path::new(&a[4]))?;
            println!("{packet}");
        }
        Some("static-packet") if a.len() == 5 => {
            let packet = backend::static_packet::export(Path::new(&a[1]), &a[2], &a[3], Path::new(&a[4]))?;
            println!("{packet}");
        }
        Some("rig-source") if a.len() == 3 => {
            println!("{}", backend::rig_source::inspect(Path::new(&a[1]), &a[2])?);
        }
        Some("placement-roster") if a.len() == 3 => {
            let report = placement_roster::build(Path::new(&a[1]), Path::new(&a[2]))?;
            println!("{report}");
        }
        Some("material-source") if a.len() == 4 => {
            let slots = backend::offline::material_source(Path::new(&a[1]), &a[2], &a[3])?;
            println!("{slots}");
        }
        Some("scene-proof") if a.len() == 2 => backend::scene::static_proof(Path::new(&a[1]))?,
        Some("prefab-proof") if a.len() == 2 => println!("{}", backend::scene::prefab_proof(Path::new(&a[1]))?),
        Some("prefab-static" | "prefab-slots") if a.len() == 5 => {
            let packet = backend::static_packet::export_prefab(Path::new(&a[1]), &a[2], &a[3], Path::new(&a[4]), a[0] == "prefab-slots")?;
            println!("{packet}");
        }
        Some("scene-census") if (2..=3).contains(&a.len()) || (a.len() == 4 && a[3] == "--uv1") => {
            let uv = a.last().is_some_and(|s| s == "--uv1");
            let member = a.get(2).map(String::as_str).filter(|v| *v != "--uv1");
            backend::scene::census(Path::new(&a[1]), member, uv)?;
        }
        Some("scene-lightmap") if a.len() == 6 => {
            let atlas = backend::scene::lightmap(Path::new(&a[1]), &a[2], a[3].parse()?, &a[4], Path::new(&a[5]))?;
            println!("{atlas}");
        }
        Some("skin-source")
            if a.len() == 3 || (a.len() == 4 && a[3] == "--bits") =>
        {
            println!("{}", backend::skin_source::inspect(
                Path::new(&a[1]), &a[2], a.len() == 4,
            )?);
        }
        Some("backend") if (2..=3).contains(&a.len()) => {
            let port = a.get(2).map(|s| s.parse()).transpose()?.unwrap_or(0);
            backend::serve(Path::new(&a[1]), port)?;
        }
        Some("capture") if a.len() >= 7 && a[5] == "--" => {
            use gda_runtime::capture::{capture, CaptureSpec};
            let spec = CaptureSpec {
                game: &a[1],
                build: &a[2],
                root: Path::new(&a[3]),
                timeout: std::time::Duration::from_secs(a[4].parse()?),
                command: a[6..].iter().map(Into::into).collect(),
            };
            println!("{}", serde_json::to_string(&capture(&spec)?)?);
        }
        Some("unity-scan") if a.len()==3=>{
            let report=scan::scan(Path::new(&a[1]),&read_json(&a[2])?)?;
            println!("{}",serde_json::to_string_pretty(&report)?);
            ensure!(report["errors"].as_array().context("errors")?.is_empty(),"source scan incomplete");
        }
        Some("trace") if a.len()==2=>{
            let events=gda_runtime::trace::parse(&fs::read_to_string(&a[1])?);
            println!("{}",serde_json::to_string_pretty(&events.iter().map(|e|json!({"path":e.path,"opened":e.opened,"raw":e.raw})).collect::<Vec<_>>())?);
        }
        Some("wav") if a.len()==2=>{
            let r=gda_audio::wav::inspect(&fs::read(&a[1])?)?;
            println!("{}",json!({"channels":r.channels,"rate":r.rate,"bits":r.bits,"frames":r.frames}));
        }
        Some("validate-url") if a.len()>=3=>{
            let url=gda_cdn::policy::validate(&a[1],&a[2..])?;
            println!("{}",json!({"host":url.host_str(),"policy":"syntax only; no DNS or network request"}));
        }
        Some("extract-native") if a.len()==4=>{
            let r=extract_native::extract(Path::new(&a[1]),&read_json(&a[2])?,Path::new(&a[3]))?;
            println!("{}",serde_json::to_string_pretty(&r)?);
        }
        Some("verify-wav") if a.len()==3=>{
            let n=gda_audio::verify_wav::verify(Path::new(&a[2]),&read_json(&a[1])?)?;
            println!("{}",json!({"files_verified":n}));
        }
        Some("convert-preview") if a.len()==4=>{
            println!("{}",serde_json::to_string_pretty(&convert_preview::convert_with_blocks(Path::new(&a[1]),Path::new(&a[2]),Some(Path::new(&a[3])))?)?);
        }
        Some("convert-preview") if a.len()==3=>{
            println!("{}",serde_json::to_string_pretty(&convert_preview::convert(Path::new(&a[1]),Path::new(&a[2]))?)?);
        }
        Some("decode-audio") if a.len()==5=>{
            println!("{}",serde_json::to_string_pretty(&decode_audio::decode(Path::new(&a[1]),Path::new(&a[2]),Path::new(&a[3]),&a[4])?)?);
        }
        Some("package-textures") if a.len()==4=>{println!("{}",serde_json::to_string_pretty(&convert_preview::package_textures(Path::new(&a[1]),Path::new(&a[2]),Path::new(&a[3]))?)?);}
        Some("build-graph") if a.len()==3=>{
            println!("{}",serde_json::to_string_pretty(&native_graph::build(Path::new(&a[1]),Path::new(&a[2]))?)?);
        }
        Some("bank") if a.len()==2=>{
            let r=inspect_bank(&fs::read(&a[1])?)?;
            println!("{}",serde_json::to_string_pretty(&r)?);
        }
        Some("verify-audio") if a.len() == 3 => {
            let manifest=read_json(&a[1])?;
            println!("{}",serde_json::to_string_pretty(&gda_core::verify_audio_manifest(Path::new(&a[2]),&manifest)?)?);
        }
        Some("hash") if a.len()==2=>println!("{}",sha256_file(Path::new(&a[1]))?),
        Some("baseline") if a.len()==3=>{
            let m=read_json(&a[1])?;
            let root=Path::new(&a[2]).canonicalize()?;
            let mut n=0;
            for f in m["files"].as_array().context("missing files")?{
                let p=f["path"].as_str().context("missing path")?;
                let full=root.join(p).canonicalize()?;
                ensure!(full.starts_with(&root),"path escape");
                ensure!(full.metadata()?.len()==f["size"].as_u64().context("size")?,"size mismatch: {p}");
                ensure!(sha256_file(&full)?==f["sha256"].as_str().context("digest")?,"hash mismatch: {p}");
                n+=1;
            }
            println!("{}",json!({"files_verified":n,"failed":0}));
        }
        Some("import-inventory") if a.len()==7=>{
            let baseline=read_json(&a[1])?;
            let mut c=Catalog::open(Path::new(&a[3]))?;
            let n=c.import_inventory(&baseline,BufReader::new(File::open(&a[2])?),&a[4],&a[5],&a[6])?;
            println!("{}",json!({"rows_imported":n,"unique_asset_keys":c.count()?,"types":c.summary()?}));
        }
        Some("catalog") if a.len()==2=>{
            let c=Catalog::open(Path::new(&a[1]))?;
            println!("{}",json!({"unique_asset_keys":c.count()?,"types":c.summary()?}));
        }
        Some("--help")|Some("-h")|None=>println!("game-direct-api (native Rust)\n  unity-scan SOURCE_ROOT BASELINE\n  backend SOURCE_ROOT [PORT]\n  simulate PLAN_JSON [SOURCE_ROOT]\n  inspect-events LOG SESSION GAME BUILD [SOURCE_ROOT]\n  material-source SOURCE_ROOT OWNER_ID RENDERER_ID\n  static-packet SOURCE_ROOT OWNER_ID RENDERER_ID NEW_DIR\n  static-slots SOURCE_ROOT OWNER_ID RENDERER_ID NEW_DIR\n  scene-proof SOURCE_ROOT < OWNER_IDS\n  prefab-proof SOURCE_ROOT\n  prefab-static SOURCE_ROOT OWNER_ID RENDERER_ID NEW_DIR\n  prefab-slots SOURCE_ROOT OWNER_ID RENDERER_ID NEW_DIR\n  scene-census SOURCE_ROOT [MEMBER] [--uv1]\n  scene-lightmap SOURCE_ROOT MEMBER SLOT TEXTURE_ID NEW_EXR\n  placement-roster JOBS_JSONL PLACEMENTS_JSONL\n  skin-source SOURCE_ROOT PROFILE [--bits]\n  compare-materials SNAPSHOT_JSON\n  capture GAME BUILD ROOT SECONDS -- PROGRAM [ARGS...]\n  trace LOG\n  wav FILE\n  validate-url URL HOST...\n  extract-native SOURCE_ROOT BASELINE OUTPUT\n  verify-wav MANIFEST ROOT\n  convert-preview RAW_ROOT OUTPUT [CRUNCH_BLOCKS]\n  decode-audio RAW_ROOT OUTPUT DECODER DECODER_SHA256\n  package-textures RAW_ROOT CONVERTED OUTPUT\n  build-graph RAW_ROOT OUTPUT\n  bank FILE\n  hash FILE\n  verify-audio MANIFEST ROOT\n  baseline MANIFEST SOURCE_ROOT\n  import-inventory BASELINE JSONL DB GAME BUILD SOURCE_PREFIX\n  catalog DB"),
        _=>bail!("invalid command; use --help"),
    }
    Ok(())
}
fn main() {
    if let Err(e) = run() {
        eprintln!("error: {e:#}");
        std::process::exit(2);
    }
}

mod recover_audio;

mod extract_native;

mod convert_preview;

mod decode_audio;

mod native_graph;
