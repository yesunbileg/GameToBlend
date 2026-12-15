# GDATB · Тоглолтын ажиглалт ба Direct Asset API · Implementation Plan

> **For agentic workers** · Хэрэгжүүлэх үед `superpowers:executing-plans` эсвэл `superpowers:subagent-driven-development` зааврыг ашиглан ажлыг дарааллаар гүйцэтгэнэ. Дууссан алхмыг `[x]` гэж тэмдэглэнэ.

**Goal** · Тоглох үед үйлдэл бүртэй холбоотой нөөцийг ажиглаж, ямар өгөгдөл ачаалж, яг юуг ашигласныг баримтаар тогтооно. Хэрэглэгч дараа нь тоглоомын алхмуудыг давталгүйгээр батлагдсан asset-аа сонгон авч, хүсвэл Blender-ийн сандаа оруулна.

**Architecture** · Зөвшөөрөлтэй тоглолтын event болон файлын ажиглалтыг Rust каталог, эхийн хэш, Unity-ийн хамаарлын графтай холбоно. Дахин авах үед локал эх, кэш, зөвшөөрөгдсөн шууд asset API гэсэн дарааллаар шалгана. GameToBlend-ийн материал болон Blender шалгалтыг экспортын шатанд ашиглана.

**Tech Stack** · Rust 1.100.0, Cargo.lock, rusqlite, Blender 5.3.1 (`6dba84d904e6`). Өмнөх орчны Blender 5.3.0-ийг тусдаа үр дүнгээр харьцуулна. UnityPy 1.25.4 нь зөвхөн хөндлөнгийн шалгалтад ашиглагдана.

**Spec** · [Эх загвар](../specs/2026-12-15-game-direct-api-design.md) · [Rust руу шилжих шийдвэр](2026-12-15-rust-first-amendment.md) · [F00–F19 үндсэн төлөвлөгөө](2026-12-15-rust-finish-plan.md) · [Wave 3–4 тайлан](2026-12-15-rust-wave3-wave4-report.md). Хэрэглэгчийн тодруулгаар тоглолтын ажиглалт ба дахин ашиглах боломжийг эхэлж, Blender-ийн экспортыг дараа нь батална.

## Global Constraints

- Суурь нь [GameToBlend/GDATB `3b21503`](https://github.com/yesunbileg/GameToBlend/tree/3b21503599a1ba0c2ea18e39e6383e18faae30db). [`main@a53316b`](https://github.com/yesunbileg/GameToBlend/tree/a53316b31d16132ebc9bb2ecb59dccbeeda7ec83) болон `GDATB` нийтлэг Git өвөггүй. `origin/cloud/creator-library-20261212@5e19a1e` аль хэдийн `main`-д орсон.
- Одоогийн `GameToBlend` ажлын модны `e168cbe` нь cloud салбараас 4 дотоод commit-оор түрүүлж, 1 commit-оор хоцорсон. `406984e`-ийн локал гажилтын туршилт, `57d70ba`-ийн sprite шалгалт зөвхөн энэ ажлын модонд бий. Эдгээрийг алсын `main`-д байгаа мэт ашиглахгүй.
- Зөвхөн унших эх. Тоглоомын байт, хувийн тайлан, нууц мэдээллийг Git-д оруулахгүй. Далд Python fallback, нэрээр таасан холбоос, зохиомол texture, UV, өнгө, хөдөлгөөн хориглоно. Эх `GameToBlend` болон `main`-ийг хэвээр үлдээнэ.
- Түлхүүр `(game_id, build_id, source_sha256, serialized_file, signed path_id)`. Нэг asset бүрт нэг `.blend`. `READY` нь бүх шаардлагатай шалгалт давсан, `PREVIEW` нь хязгаарлалтаа заасан тусдаа файл, `HOLD` нь нотолгоо дутсан, `FAILED` нь процесс эсвэл бүрэн бүтэн байдлын алдаа.
- Ажиглалт, сүлжээний хандалтыг хэрэглэгч тусад нь идэвхжүүлнэ. Зөвшөөрөлтэй runtime, баримтжуулсан API, хөгжүүлэгчийн гаргасан event-ээр хязгаарлана. Офлайн индекс, хөрвүүлэлт бие даан ажиллах ёстой.

## Review Focus

| Эвдрэх нөхцөл | Хүлээх хариу | Ажил |
| --- | --- | --- |
| Нээгдсэн ч ашиглаагүй файл эсвэл кэшээс хэрэглэсэн объект | Нээлт, ачаалалт, хэрэглээ тусдаа үлдэнэ | R1 |
| Нэг агшинд олон объект ачаалсан, шинэ build дээр ID давхардсан | Нотолгоогүй холбоос батлагдахгүй | R2 |
| Тоглоом хаалттай, контент дутуу эсвэл хэш зөрсөн | Локал хувилбарыг тулгана. Дутуу холбоос HOLD, зөрсөн байтыг хадгалахгүй | R3 |
| Толгой нь эвдэрсэн extension-гүй bundle, тасарсан эсвэл давхардсан эх | Дутуу багцыг амжилттай гэж тайлагнахгүй | 1 |
| RAW хавтас дутсан, өөр эхийн хэш тавьсан | Дараагийн шат эхлэхээс өмнө зогсоно | 2 |
| Ижил PathID, өөр container эсвэл нормал өөрчлөгдсөн | Reopen шалгалт унана | 3 |
| Нэр ижил FBX ба prefab, тохироогүй компонентын төрөл | Зөвхөн батлагдсан холбоосыг ашиглана | 4–5 |
| Хөрвүүлэх явцад эх өөрчлөгдөх эсвэл хуучин гаралт засагдах | Нийтлэлт зогсоно эсвэл тухайн сонголтыг дахин байгуулна | 6 |

---

## Эхний демо · Нэг удаа тоглоод дараа нь шууд олох

Тоглогч цэцэрлэгт ороход мод харагдаж, орчны дуу сонсогдоно. Хажуугийн талбайн модыг тоглоом урьдчилан ачаалж болно. GDATB яг аль модыг дэлгэцэд харуулсан, ямар материал хэрэглэсэн, аль дуу тоглосон, юуг зөвхөн урьдчилан ачаалсныг ялгаж харуулна. Энэ нь турших жишээ.

1. Бүтээгч ажиглалт эхлүүлж, зөвшөөрөлтэй орчинд тухайн үйлдлийг нэг удаа хийнэ.
2. Хугацааны шугам дээр үйлдэл, файл, хүсэлт, Unity объект, бодит хэрэглээг тусдаа баримтаар харна. Нэг агшинд гарсан үйл явдал дангаараа шалтгааныг батлахгүй.
3. Бүтээгч модыг сонгоход GDATB эхийн ID болон материал, texture, хөдөлгөөний баталгаатай холбоосыг хадгална. Хамаарлаар олсон зураг бүрийг тоглох үед харагдсан гэж тэмдэглэхгүй.
4. Тоглоомыг хаасны дараа уг сонголтыг дахин дуудна. Өмнөх build-тэй таарсан локал эх эсвэл баталгаажсан кэшийг түрүүлж ашиглана. Дутуу үед зөвхөн зөвшөөрөлтэй, батлагдсан asset-ийн хаягаар авна. Дараа нь файлыг номын санд хадгалж эсвэл Blender рүү гаргаж болно.

**Дахин ашиглах зүйл** · Build, үйлдэл, батлагдсан asset ID, хамаарал, контентын хэш болон эх баримтын ID. Дараа нь тоглоомын UI үйлдэл, дансны хүсэлт, сессийн нууц мэдээллийг давтах шаардлагагүй. Шинэ build дээр хуучин холбоосыг дахин батална.

## Одоогийн боломж · GDATB 3b21503

| Хэсэг | Ажиллаж буй хүрээ | Дутуу нотолгоо |
| --- | --- | --- |
| `game_direct_api/runtime/capture.py` | Зөвшөөрсөн процессын файл нээсэн үйлдлийг Python ба strace-аар бүртгэнэ | Тухайн файл доторх аль объектыг ашигласныг тогтоохгүй |
| `crates/gda-runtime/src/trace.rs` | Өгөгдсөн логийг Rust-аар уншиж `path`, `opened`, `raw` буцаана | Тоглолтын үйлдэл, engine event, кэшээс хэрэглэсэн объектын холбоо алга |
| `crates/gda-cdn/src/policy.rs` | Rust CLI-ийн `validate-url` хаягийн хэлбэр, зөвшөөрөгдсөн host шалгана | Rust-аар бодит asset авсан нотолгоо алга |
| `game_direct_api/cdn/client.py` | Python хувилбарт ил өгсөн URL, host, SHA-256-тай `fetch` бий | Тоглолтоос олдсон asset-ийг тоглоом хаасны дараа шууд авсан баталгаа алга |

**Давтсан туршилт** · Өөрийн жижиг процессоор нэг файл нээгээд уншилгүй хааж, өөр файлыг уншин санах ойд дахин ашиглаж, байхгүй файл нээж үзэв. Python capture болон Rust trace хоёулаа хоёр амжилттай, нэг амжилтгүй нээлт бүртгэсэн. Хоёр амжилттай нээлтээс аль файлыг хэрэглэснийг ялгах баримт гараагүй. `gda-runtime`-ийн 3, `gda-cdn`-ийн 13 тест тэнцсэн. Эдгээр тестэд жинхэнэ тоглоом болон шууд CDN ашиглаагүй.

## Үндсэн ажлын дараалал · F13 → F11 → F12

R1–R3 нь төлөвлөсөн ажил. Rust модуль бүрийг `lib.rs` эсвэл `main.rs`-д зарлана. `gda-core` доторх `AssetKey`-г дахин ашиглана. `Evidence`, `GameManifest`, `ApprovedAsset`-ийн нийтлэг өгөгдлийг `crates/gda-core/src/lib.rs`-д тодорхойлно. Тухайн ажлын crate-ийн `Cargo.toml`-д хамаарлыг зарлаж `Cargo.lock`-ийг шинэчилсний дараа `--locked` тест ажиллуулна.

### R1 · Тоглолтын үйл явдлыг баримтаар ялгах

**Файл** · `crates/gda-runtime/src/{lib,trace,capture,events}.rs`, `crates/gda-runtime/tests/runtime.rs`, `crates/gda-cli/src/main.rs`, `runtime_fixture/`.

- [ ] `prefetch_is_not_use`, `failed_open_is_not_load`, `cached_use_without_open`, `partial_trace_is_incomplete` тестүүдийг бич. Урьдчилан нээсэн файлыг ашигласан гэж тоолохгүй. Кэшээс дахин хэрэглэснийг Unity-ийн баталгаатай event-ээр тоолно.
- [ ] `cargo test --offline --locked -p gda-runtime --test runtime` ажиллуулж эхний алдааг баримтжуул.
- [ ] `capture(spec: &CaptureSpec) -> Result<ObservationReport>`-д үйлдлийн тэмдэглэгээ, session/build, event ID, дараалал, хугацаа, баримтын эх сурвалжийг хадгал. Файл нээх, хүсэлт илгээх, ачаалах, объект үүсгэх, дүрслэх, дуу тоглуулахыг тусад нь бүртгэ. Хөдөлгүүрийн event-ийг зөвхөн хөгжүүлэгчийн зөвшөөрсөн интерфейс эсвэл өөрийн туршилтын Unity build-ээс авна.
- [ ] Дахин тестлээд зөвхөн файл ажиглах боломжтой орчинд `FILE_OPENED`-оос цааш баталгаагүй үлдсэнийг харуул. Бүтэн лог, нууц параметр, хувийн замуудыг каталогт хуулж болохгүй.
- [ ] Commit `Record scoped gameplay events with distinct evidence types`.

### R2 · Үйлдлээс эх asset хүртэл зөв холбоо тогтоох

**Файл** · `crates/gda-runtime/src/correlate.rs`, `crates/gda-catalog/src/lib.rs`, `crates/gda-cli/src/{main,native_graph}.rs`, `crates/gda-runtime/tests/correlation.rs`. Эх, RAW баталгааны 1–2-р ажил болон 4-р ажлын typed graph-тай нэгтгэнэ.

- [ ] `overlap_is_not_causation`, `same_name_different_member`, `load_before_action_then_render`, `new_build_requires_recheck` тестийг эхлээд унага. Хоёр ижил нэртэй объект зэрэг ачаалагдах, өмнө нь ачаалсан мод дараа харагдах хоёр нөхцөлийг тусад нь шалга.
- [ ] `correlate(events: &[Evidence], catalog: &Catalog, manifest: &GameManifest) -> Result<CorrelationReport>`-оор батлагдсан instance, handle эсвэл хүсэлтийн ID-г бүтэн `AssetKey`-тэй холбо. Нэг утгаар шийдэх баримтгүй бол `UNRESOLVED`. `file_index` болон түр instance ID-г сесс хооронд үндсэн түлхүүр болгохгүй.
- [ ] `cargo test --offline --locked -p gda-runtime --test correlation` тэнцсэний дараа нэг үйлдлийг сонгоход баримттай объект, зөвхөн хамаарлаар олдсон asset, тодорхойгүй холбоос тусдаа гарч байгааг шалга.
- [ ] Commit `Bind observed usage to build-specific catalog identities`.

### R3 · Тоглоом хаалттай үед батлагдсан сонголтыг дахин авах

**Файл** · `crates/gda-adapter-wz2/src/locator.rs`, `crates/gda-cdn/src/{policy,client,cache}.rs`, `crates/gda-cdn/tests/client.rs`, `crates/gda-cli/src/main.rs`. Шинэ crate болон хамаарлыг тухайн workspace-ийн `Cargo.toml`, `Cargo.lock`-д бүртгэнэ.

- [ ] `local_hit_zero_requests`, `missing_locator_holds`, `wrong_build_holds`, `digest_mismatch_not_cached`, `no_secret_in_receipt` тестийг хяналттай туршилтын үйлчилгээгээр ажиллуул.
- [ ] `locator(asset: &AssetKey, manifest: &GameManifest) -> Result<ApprovedAsset>` болон `fetch(asset: &ApprovedAsset, cache: &Path, limits: &FetchLimits) -> Result<AcquisitionReport>`-ийг хэрэглэ. Эхлээд локал байт, дараа нь кэш, эцэст нь хэрэглэгчийн зөвшөөрсөн HTTPS эхийг шалга. Хаяг, build, зөвшөөрөл, хүлээж буй хэмжээ эсвэл итгэмжлэгдсэн хэш дутвал сүлжээнд хандахгүй. Өөрөө татсан файлын хэш дангаараа эхийг батлахгүй.
- [ ] `cargo test --offline --locked -p gda-cdn --test client` тэнцсэний дараа тоглоомгүй шинэ процессоос өмнөх asset ID-г дахин ав. Баталгаатай локал хувилбарт сүлжээний хүсэлт 0 байна. Нэг зөвшөөрөлтэй бодит алсын asset-ийг тусдаа шалгаж байж шууд татах боломжийг батална.
- [ ] Commit `Resolve saved asset selections without replaying gameplay`.

**Хүлээн авах шалгуур** · Нэг бодит үйлдэл → хөдөлгүүрийн хэрэглээний нотолгоо → тодорхой asset ID → тоглоом хаасны дараа ижил баталгаатай контент. Локал сэргээх, алсын эхээс авах, Blender-т ашиглах гэсэн гурван дүнг тусад нь тайлагнана. Зөвшөөрөлтэй бодит engine event эсвэл бодит asset-ийн хаяг байхгүй тохиолдолд тухайн шалгалт `BLOCKED`. Синтетик тестийн PASS-ийг бодит тоглолтод хамааруулахгүй.

## 2026-12-15-нд давтаж шалгасан офлайн хэсэг

| Шалгалт | Баримт |
| --- | --- |
| Эх өгөгдөл | [Source `7434ed2`](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0)-ийн Git blob бүрийг `docs/baseline.json`-тай тулгасан. Зам, хэмжээ, SHA-256 бүгд 319/319 таарсан. Ажлын хавтас дахь 142 файл дотор 72 Unity контейнер бүрэн байсан. |
| Бүтээх ба тест | `cargo build --release --locked --offline -p gda-cli` PASS. `cargo test --workspace --locked --offline` 182 PASS, 0 FAIL. `python3 -B -m unittest discover -s tests -v` 10 PASS. Хамаарлыг эхлээд `cargo fetch --locked`-оор бэлтгэсэн. |
| Native scan | Байгаа 142 мөрөөр тусдаа оролт үүсгэж `unity-scan` ажиллуулсан. 72 контейнер, 120 serialized file, 1,401,255 объект, 4,703 Mesh, 674 Texture2D, 953 Material, 2,538 AnimationClip, алдаа 0. Эдгээр нь эхийн тоо. |
| Дутуу эх илрүүлэх | Хоёр файлын жишээ 2 контейнер, 130 объект. Bundle-ийн эхний 8 байтыг хэмжээ өөрчлөхгүй солиход `unity-scan` 1 контейнер, 128 объект гэж, `extract-native` 1 ажлыг `RAW_EXTRACTED` гэж хоёул код 0 буцаасан. `level0`-ийг хоослоход сканнер мөн код 0. Нэг мөрийг давтахад сканнер 3 контейнер, 258 объект гэж тоолсон. |
| Графын гарал | Ижил RAW тайлангаас `level0`-ийн хавтсыг хасахад `build-graph` 130-аас 2 объекттой болж, код 0 хэвээр. `source.json`-ийн bundle хэшийг өөр 64 оронтой утгаар солиход мөн код 0. |
| Blender-ийн буруу эерэг дүн | Синтетик гурвалжин, PathID −15 дээр `preview_mesh.py`-ийн хяналтын туршилт тэнцсэн. Container, эхийн замыг тус тус сольсон, эсвэл хадгалсан нормалыг +Z-ээс +X рүү эргүүлсэн гурван туршилт ч `VERIFIED 1` болсон. |
| Өмнөх тайлангийн хамрах хүрээ | Wave 3–4 тайланд 501 PNG, 160 DDS, 13 HOLD, 959 unresolved PPtr гэж бүртгэсэн. Энэ удаа бүтэн хөрвүүлэлт, бүтэн графыг дахин ажиллуулаагүй. 959-г бүгдийг нь ижил шалтгаантай гэж засахгүй. |

### Алдааг давтах оролт

Хоёр файлын хяналтын жишээнд `mognol/level0` (16,112 байт), `mognol/StreamingAssets/Standalone/Bundles/Bundles` (2,866 байт) ашиглав. `docs/baseline.json`-оос уг хоёр замын өөрчлөгдөөгүй мөрийг сонгож, замын бүтцийг хадгалсан хувийн хуулбар үүсгэнэ. Сөрөг туршилт бүрийг тусдаа хуулбар дээр явуулна. Эвдэрсэн хувилбараас хэш шинээр бодож итгэмжлэгдсэн утгыг солихгүй. Тестэд тоглоомын файлуудыг Git-д хадгалахгүй, CI-д ижил шинжтэй синтетик жишээ ашиглана.

```bash
cargo fetch --locked
cargo test --workspace --offline --locked
cargo build --locked --offline --release -p gda-cli
python3 -B -m unittest discover -s tests -v
GDA="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
"$GDA" unity-scan "$QA/input" "$QA/two.json"
"$GDA" extract-native "$QA/input" "$QA/two.json" "$QA/raw"
"$GDA" build-graph "$QA/raw" "$QA/graph"
```

Эдгээр нь `3b21503` дээрх командууд. `QA` шинэ туршилтын хавтас байна. `input` болон `two.json`-ийг бэлтгэсний дараа ажиллуулна. 2-р ажлын дараа графт хүлээж буй RAW хэшийг нэмнэ.

## GameToBlend-ээс авах хэсэг

| Эх баримт | GDATB-д хэрэглэх хүрээ |
| --- | --- |
| `main:gametoblend/unityfs_intake.py`, `unity.py`, `tests/test_external_identity.py` | Хэмжээ, archive + member, fileID, PathID, төрөл, хоёрдмол байдлын сөрөг тест. Rust уншигч, resolver-ийг хадгална. |
| `main:gametoblend/materials.py`, `shader_passes.py`, `textures.py` | Материалын слот, UV, sampler, өнгөний орон зай, shader-ийн шалгагдсан хувилбар. Зургийн нэр хангалтгүй. |
| `main:gametoblend/blender_worker.py` | `verify_source_normals`, `verify_source_uvs`, `verify_material_bindings`, `verify_material`, `validate_append`-ийн шалгах нөхцөл. Шаардлагатай `bpy` хэсгийг жижиг адаптер болгон салгана. |
| `main:gametoblend/cache.py`, `pipeline.py`, `tests/test_publication_source_gate.py`, `tests/test_publication_reuse_schema.py` | Эх дахин тулгах, төлөвт тохирсон manifest, баталгаатай дахин ашиглалт. SQLite доторх GDATB-ийн түлхүүрийг ашиглана. |
| `main:gametoblend/animation.py`, `tests/test_native_action_channels.py`, локал `406984e:gametoblend/blender_local_skin.py` | Дараагийн шатны skin, morph, Action шалгалтын жишээ. Статик нооргийн туслах rig-ийг хөдөлгөөнт READY хөрвүүлэгчид шууд оруулахгүй. |

**Орхих зүйлс** · Хуучин Tk GUI, Python CLI болон UnityPy задлагчийг давхар ажиллуулах, хуучин SQLite туршлага, 24 тэмдэгттэй ID-г үндсэн түлхүүр болгох, өмнөх READY/PREVIEW статуст шууд итгэх. Одоо байгаа файлуудыг устгах шаардлагагүй. `gametoblend` модулийг импортлохгүйгээр шинэ сан ажиллана.

## Дэмжих ажлууд · Эх, каталог ба Blender экспорт

`GDATB` дээр тусдаа ажлын салбар нээнэ. Доорх файлын замууд тус салбарын үндсээс эхэлнэ. Даалгавар бүрт эхлээд сөрөг тестийг одоогийн код дээр ажиллуулж алдааг харуулна. Дараа нь өөрчлөлтөө хийгээд яг тэр тест, хяналтын эерэг жишээг хамтад нь ажиллуулна. Алхам бүрийг тусдаа commit болгоно.

### 1 · P0 · Формат сонгохоос өмнө эхийг шалгах

**Файл** · Шинэ `crates/gda-cli/src/source_set.rs`, `crates/gda-cli/tests/source_set.rs`. Өөрчлөх `crates/gda-cli/src/{main,scan,extract_native}.rs`. `gda-catalog` доторх давхардсан зам шалгадаг дүрмийг ижил болгоно.

- [ ] `rejects_altered_magic`, `rejects_truncated_level`, `rejects_duplicate_path` тест үүсгэ. Хоёр эхийн жишээнд header-ийн эхний 8 байтыг өөрчлөх, `level0`-ийг тэглэх, нэг мөрийг давтах бүрт `unity-scan` болон `extract-native` хоёулаа амжилтгүй дуусаж, RAW амжилтын тайлан үлдээхгүй. Жинхэнэ эхэд зөвхөн унших хандана.
- [ ] `cargo test --offline --locked -p gda-cli --test source_set` ажиллуулж алдааг батал.
- [ ] `verify_inputs(root: &Path, baseline: &Value) -> Result<VerifiedInputs>`-ийг гурван CLI хэрэглэгчид холбо. Давхардсан зам, хавтсаас гарсан холбоос, солигдсон файл, хэмжээ болон SHA-256-г эхэлж шалга. Дараа нь батлагдсан байтаар формат сонго. Ажиллах урсгалд ижил файлыг давтан уншвал хэрэглэсэн байтын хэшийг дахин тулга. Баталсан оролт, алгассан төрөл, алдааг тусдаа тоол.
- [ ] Тестээ давт. Хяналтын 2 файл 130 объект өгнө. Батлагдсан бүрэн Unity хүрээ 72 контейнер, 120 serialized file, 1,401,255 объекттой хэвээр байна. Хэсэгчилсэн бүртгэл бүрэн эхийн баталгаа авахгүй.
- [ ] Commit `Validate source bytes before classifying Unity inputs`.

### 2 · P0 · RAW-аас граф болон хөрвүүлэлт хүртэлх бүрэн бүтэн байдал

**Файл** · Шинэ `crates/gda-cli/src/raw_manifest.rs`, `crates/gda-cli/tests/raw_manifest.rs`. Өөрчлөх `crates/gda-cli/src/{main,extract_native,native_graph,convert_preview}.rs`.

- [ ] `missing_source_dir`, `changed_parent_hash`, `changed_object_list`, `extra_serialized_node` тестүүдэд нэг хавтас хасах, эхийн хэшийг өөр 64 hex тэмдэгтээр солих, нэг `objects.jsonl` өөрчлөх, илүү node нэмэх нөхцөлийг тусдаа хуулбар дээр үүсгэ.
- [ ] `cargo test --offline --locked -p gda-cli --test raw_manifest` ажиллуул. Хуучин `build-graph` эхний хоёр зөрүүг хүлээн авсныг батал.
- [ ] `write_manifest(stage: &Path, inputs: &VerifiedInputs) -> Result<String>` нь эхийн зам, хэш, node, хэмжээ, ангилал, `serialized.assets`, `source.json`, object жагсаалт болон resource-ийн файлын хэшийг тогтвортой эрэмбэлж бичнэ. Дээд шатанд хадгалсан manifest SHA-256-г буцаана. Дуусаагүй гаралт staging-д үлдэнэ.
- [ ] `verify_raw(root: &Path, expected_sha256: &str) -> Result<VerifiedRaw>`-г `build-graph`, `convert-preview`, `package-textures`-ийн эхэнд ашигла. Хүлээж буй хэшийг run бүртгэлээс эсвэл `--expected-raw-sha256`-аар ав. Хуучин баримтгүй RAW-ийг шинээр баталгаажуулах хүртэл зөвхөн оношилгоонд ашигла.
- [ ] Дөрвөн сөрөг тестийг давт. Бүтэн хосын 2 serialized file, 130 объект, 71 дэмжигдсэн объект хэвээр. Файлын дараалал солигдоход manifest-ийн хэш тогтвортой байна. Хэсэгчилсэн эсвэл өөрчлөгдсөн RAW аль ч хэрэглэгчид тэнцэхгүй.
- [ ] Commit `Bind graph and converter inputs to the full raw manifest`.

### 3 · P0 · Blender-ийн худал эерэг шалгалтыг хаах

**Файл** · Өөрчлөх `adapters/blender/preview_mesh.py`. Шинэ `adapters/blender/verify_geometry.py`, `tests/test_blender_preview.py`. Лавлагаа `main:gametoblend/blender_worker.py`-ийн `verify_source_normals` ба `verify_source_uvs`.

- [ ] Нэг гурвалжин, PathID −15, UV0, +Z нормалтай OBJ үүсгэ. `test_reject_other_container`, `test_reject_other_source`, `test_reject_rotated_normal` бүрт ганц утгыг өөрчил. Сүүлийн тестэд хадгалсан мешийн нормал +X болж өөрчлөгдсөнийг дахин нээж батал.
- [ ] `python3 -m unittest discover -s tests -p 'test_blender_preview.py' -v` ажиллуул. Blender-ийн экспорт болон шалгалтыг `--background --factory-startup --disable-autoexec --python-exit-code 91` тохиргоотой хоёр өөр процессоор ажиллуул.
- [ ] `verify_geometry(obj, row, parsed_obj) -> None` нь эхийн зам, container, signed ID, эх ба OBJ-ийн хэш, vertex, face, winding, UV, loop normal, submesh-ийг тулгана. Байх ёстой атрибут дутвал зогсоно. Зөрүү бүрийг `ValueError`-оор талбар, индексийн хамт өг. Үр дүнг Python `assert`-ээс хамааралгүй болго.
- [ ] Эерэг жишээнд зөвхөн `GEOMETRY_REOPEN_PASS` гарна. Гурван сөрөг жишээнд exit code тэгээс өөр, амжилтын тайлан үүсэхгүй. Геометрийн шалгалтаар бүрэн asset-ийг READY болгохгүй.
- [ ] Commit `Check Blender preview identity and evaluated corner normals`.

### 4 · P1 · Сонгосон эхийн холбоос бүрийг нотлох

**Файл** · Өөрчлөх `crates/gda-graph/{Cargo.toml,src/lib.rs,src/closure.rs}`, `crates/gda-cli/src/{main,native_graph}.rs`. Шинэ `crates/gda-graph/src/selection.rs`, `crates/gda-graph/tests/selection.rs`. `gda-core`-ийн одоогийн `AssetKey`-г ашиглана.

- [ ] `same_id_different_member`, `wrong_target_type`, `cycle_keeps_missing_edge`, `unknown_guid_is_held`, `unparsed_required_target` тест үүсгэ. Ижил ID-тай хоёр member өөр үр дүнтэй, буруу төрөлтэй target-ийн статус HOLD, давталттай графын дутуу холбоос тайланд үлдэх ёстой.
- [ ] `cargo test --offline --locked -p gda-graph --test selection` ажиллуул. Одоогийн `target` нь class ID олдог ч тухайн холбоосын шаардах төрөлтэй тулгахгүй. `closure(root: &str, ...)` нь CLI-д холбогдоогүй.
- [ ] `resolve_selection(root: &AssetKey, index: &GraphIndex) -> Result<Selection>` хэрэгжүүл. `files.json`-ийн түр `file_index`-ийг run-ийн game/build болон эхийн байнгын түлхүүрт хөрвүүл. Transform мод, MeshFilter, renderer, материалын дугаарласан слот, Texture2D ба stream-ийн offset/size/hash-ийг жагсаа. Дэмжигдээгүй шаардлагатай edge бүрд эзэмшигч, relation, шалтгааныг хадгал. Эргэлзээтэй GUID-д ижил нэрээр орлуулалт хийхгүй.
- [ ] Тестээ давт. Corn, Pumpkin, Tomato-ийн тус бүрийн FBX ба prefab-ийг нэг нэрээр хайхад 6 өөр түлхүүр гарна. Зөвхөн prefab-д оноосон зураг FBX руу шилжихгүй. Шинэ runtime шаардалгүй `select --graph <dir> --root-key <json>` командыг README-д баримтжуул.
- [ ] Commit `Resolve typed Unity selections by stable asset identity`.

### 5 · P1 · Анхны засварлагдах файл ба материал

**Файл** · Шинэ `crates/gda-cli/src/asset_spec.rs`, `adapters/blender/build_asset.py`, `adapters/blender/verify_asset.py`, `tests/test_blender_asset.py`. Өөрчлөх `crates/gda-cli/src/main.rs`, `crates/gda-unity/src/geometry.rs`. Сонголтын Rust эх нь 4-р ажлын `Selection`.

- [ ] `test_two_submeshes_keep_slots`, `test_missing_uv_is_held`, `test_unverified_shader_retains_image`, `test_packed_image_survives_append` үүсгэ. Ижил нэртэй хоёр зурагт тусдаа хэш өг. Материалын слотыг солих, UV layer арилгах, нэг зураг салгах сөрөг хувилбарыг тус тусад нь шалга.
- [ ] `python3 -m unittest discover -s tests -p 'test_blender_asset.py' -v` ажиллуул. Хяналтын prefab-ийн нэг renderer, хоёр слот, UV0, хоёр өөр зураг бүгд шалгагдана.
- [ ] `asset_spec(selection: &Selection) -> Result<AssetSpecV1>` нь эх түлхүүр, Transform hierarchy, нэгж ба тэнхлэгийн хөрвүүлэлт, нүүрний дараалал, нормал, эхэд байгаа UV, өнгө, tangent, материалын индекс, texture hash, color space, sampler, scale/offset болон хязгаарлалтыг өгнө. Одоогийн OBJ нь геометрийн жишээнд үлдэнэ. Шаардлагатай атрибут байхгүй үед зохиомол орлуулалт хийхгүй.
- [ ] `build_asset(spec, destination) -> None` нь нэг asset collection, mesh, материал, хадгалсан зураг үүсгэнэ. `verify_asset(spec, blend_path) -> dict` нь скриптгүй шинэ процессоор файлыг нээгээд тусдаа цэвэр scene-д Collection Append хийнэ. Нүүр бүрийн материалын индекс, бодит node холбоос, UV, packed image болон hash-ийг дахин тулгана. Эх зураг байршсан хавтасгүйгээр энэ шалгалт тэнцэх ёстой.
- [ ] Corn, Pumpkin, Tomato-ийн 6 хувилбарт тестээ давт. Өмнөх GameToBlend туршилтаар 3 FBX зураггүй, 3 prefab тус бүр 2 холбогдсон зурагтай байв. Эхийн нотолгоогоор зөрүүг тайлбарлана. `SpringfieldChristmasTree`-ийн `_EmissivieTexture`-ийг зөвхөн shader pass батлагдвал холбо. Үгүй бол `retained_only`, PREVIEW. Зураг хадгалсныг холбосонд тооцохгүй.
- [ ] Commit `Build and verify editable static collections with original material bindings`.

### 6 · P1 · Хурдан давталт ба найдвартай нийтлэлт

**Файл** · Өөрчлөх `crates/gda-catalog/src/lib.rs`, `crates/gda-cli/src/main.rs`, `README.md`. Шинэ `crates/gda-cli/src/publish.rs`, `crates/gda-cli/tests/publication.rs`. Эх нь 5-р ажлын `AssetSpecV1` ба Blender-ийн гаргасан шалгалтын баримт.

- [ ] `changed_during_build`, `edited_blend_invalidates_cache`, `different_build_cannot_reuse`, `resume_after_interruption`, `warm_hit_skips_blender` тест нэм. Шинэчлэлт дундаа тасрахад өмнөх бүрэн номын сан уншигдах ёстой.
- [ ] `cargo test --offline --locked -p gda-cli --test publication` ажиллуул. Өөрчлөлтгүй давталтад задлагч болон Blender-ийн дуудагдсан тоо 0 гэж шалга.
- [ ] `publish_verified(run: &RunRecord, stage: &Path) -> Result<Receipt>`-ийг хэрэгжүүл. Каталогийн одоогийн v1 схемд шилжилтийн тесттэй job, receipt бүртгэл нэм. Түлхүүрт asset, хамаарлын хэш, эх, тохиргоо, хөрвүүлэгч, Blender build, adapter version орно. Эх болон гаралтын байтыг нийтлэхийн яг өмнө шалгаж, нэг filesystem дотор давхар бичихгүйгээр atomic rename хий. Буцааж унших бүрд manifest, QA, .blend, thumbnail-ийн хэшийг тулга.
- [ ] Тестээ давт. `output/ready`, `output/preview`, `output/hold`, `output/failed` сан тусдаа байна. Зөвхөн дууссан, батлагдсан asset-ийг алгасаж үргэлжлүүлнэ. README-ийн үндсэн жишээнд Rust CLI, сонгох түлхүүр, төлөв, тайлангийн байршлыг бичнэ.
- [ ] Commit `Publish verified Blender assets atomically and reuse intact results`.

## Хурд ба чанарыг хэмжих

**GDATB-ийн үндсэн хэмжилт** · Ажиглалт асаалттай ба унтраалттай ижил туршилтын scene-д кадрын хугацааны p95, алдагдсан event, ашигласан asset-ыг зөв таньсан хувь, андуурсан холбоос, тоглоомыг дахин нээлгүй ижил asset авах хугацаа, кэшийн үед гарсан хүсэлтийн тоог хэмжинэ. Хэмжилтэд мэдээлэл дутуу болон батлагдаагүй сонголтыг ил гаргана.

**GameToBlend-тэй ижил экспортын харьцуулалт**

1. Хуучин F18 туршилтад заасан `2b82ac7`-г түүхэн лавлагаагаар үлдээ. Бодит шийдвэрт `main@a53316b` болон хэрэгжүүлсэн GDATB-ийн бүтэн commit-ийг бүртгэ. Хуучин локал `e168cbe` кодоор хийсэн хэмжилтийг `main`-ийн шинэ дүнтэй холихгүй.
2. Нэг төхөөрөмж, нэг Blender build, нэг эх, ижил сонголт ба ижил QA. Өөр ID системийг эхийн SHA-256, serialized member, signed PathID-аар тулгасан хүснэгтээр холбоно. Эхлээд 6 ургамал, дараа нь `Nature` 104, `Animals` 19, ургамлын 6 хувилбарын өмнөх 129 эхтэй тулгана. Хамрах хүрээ зөрвөл дутуу ID-г тусад нь тайлагнана.
3. Хоосон кэштэй нэг удаа, өөрчлөлтгүй 10 удаа ээлжлэн ажиллуулна. Эхний батлагдсан файл хүртэлх хугацаа, бүх ажлын хугацаа, давталтын медиан ба p95, оргил RSS, дискний уншилт, Blender эхэлсэн тоо, бодит mapped/retained_only, READY/PREVIEW/HOLD/FAILED-ийг бүртгэ. Scan болон бүрэн хөрвүүлэлтийн хугацааг хооронд нь харьцуулахгүй.
4. Өмнөх баталгаатай эхийг алдаагүй, материал ба QA муудаагүй, хуурамч READY гараагүй нөхцөлд хугацаа багассан эсэхээр хурдыг дүгнэ. Файлын хэмжээ, цагийн тамга өөрчлөгдөж болох тул хоёр хөрвүүлэгчийн .blend SHA ижил байхыг шаардахгүй. Тус бүрийн байтыг өөрийн manifest-тай тулгана.

## Дараагийн үеийн зааг

- **F07–F08** · `crates/gda-unity/src/mesh.rs` одоо bindpose, blend shape болон хувьсах жингийн зарим массивыг алгасдаг. Тэдгээрийн эх утгыг уншиж, morph, skin, Action, хугацаа ба хүүхэд Transform-уудыг баталгаажуулсны дараа хөдөлгөөнт гаралт руу шилжинэ. ChickenCollectionItem, Goat, CS_Waitress гурвыг эхийн өөрчлөлтгүй float64 тооцоотой харьцуулна.
- **F06, F09** · 8 Crunch, 5 хоосон texture-ийн шалтгааныг бодит эхээр дахин тогтоо. DDS ачаалагдах, пиксел зөв байх, материалд зөв холбогдохыг тус тусад нь шалга. Scene, LOD, эффект, Unity дүрслэлийн лавлагаа тусдаа шалгалттай.
- **F10, F17–F19** · Аудиог тоглосон event-тэй холбох, бүрэн хамрах хүрээ болон бие даасан хяналт үндсэн төлөвлөгөөнд үлдэнэ. Автомат суралцах хэсэг зөвхөн батлагдсан аргыг эрэмбэлнэ. Тэр нь эхийн холбоос, QA болон төлөвийг өөрчлөхгүй.

**Дараагийн агент эхлэх цэг** · `GDATB@3b21503`-оос R1-ийн тестүүдийг эхэл. Нэгийг нь зөвхөн урьдчилан нээж, нөгөөг нь бодитоор хэрэглэж, дахин санах ойгоос ашигласан жишээг ялгаж харуул. Дараа нь R2-ын хамаарлыг тулгахаас өмнө 1, 2, 4-р ажлыг, R3-ын дараа Blender рүү гаргахдаа 3, 5, 6-р ажлыг гүйцэтгэ.
