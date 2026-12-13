# GameToBlend — 2026-12-13 бүрэн аудит ба шууд засвар

- **Огноо:** 2026-12-13
- **Салбар:** `claude/happy-shannon-9e4sln`, суурь commit `5e19a1e8dba9d67916a6c8d53357bda39ca2833c`
- **Бодит оролт:** `yesunbileg/Source` `7434ed26b262e759e3f68fed759dfc77f2ca73c0`, `mognol` (74 native, 3 resource файл, 801 MB). Source репог өөрчлөөгүй. Тоглоом болон түүний скриптийг ажиллуулаагүй. Бодит эх, индекс, Blender гаралтыг Git-д оруулаагүй.
- **Commit:** `8149aaa` (засвар), `69d058e` (N1), энэ тайлан. Хэрэглэгчийн зөвшөөрлөөр `main` руу force-гүй fast-forward хийсэн.
- **Шийдвэр:** Production READY сан **NO-GO хэвээр.** [NO-GO аудитын](2026-12-13-zero-guess-no-go.md) P0 integrity бүлгээс A01, A03, A04, A05, A07, A08, A15, A16, мөн шинэ олдвор N1-ийг кодонд засаж, regression тест болон бодит эх дээр шалгав. A02, A06 суурь commit-д засагдсаныг баталгаажуулав. A09 rig, бүрэн хөрвүүлэлт, fidelity-ийн ажил нээлттэй.

## 1. Орчин

| Хэсэг | Утга |
|---|---|
| Машин | Linux x86_64, 4 CPU, 15 GiB RAM, Bubblewrap 0.9.0 (production worker тусгаарлалт ажилласан) |
| Python stack | Python 3.12.3, UnityPy 1.25.4, Pillow 13.0.0, PyYAML 6.0.3, texture2ddecoder 1.0.6, etcpak 0.9.15, astc-encoder-py 0.1.12, lz4 4.4.5, fmod_toolkit 0.1.3 |
| Blender | Албан ёсны PyPI `bpy==5.3.0` wheel (SHA-256 `5850cd39…a6c0`, build `02f0899d78e3` нь CI-ийн build hash-тай ижил) дээрх локал CLI adapter. Албан ёсны executable татах хост хаалттай байсан. Desktop эхлэл, CLI-ийн бүх сонголт, Asset Browser-ийг энэ орчинд шалгаагүй. |

Adapter-ийн анхны хувилбар `.blend`-ийг UI-гүй нээсэн тул `test_preview_uses_enabled_mesh_bounds_and_preserves_source_pivot` унасан. Blender-ийн factory тохиргоонд "Load UI" асаалттай байдагтай тааруулж засахад тэнцсэн. Энэ нь GameToBlend-ийн алдаа биш.

## 2. Засварын өмнөх суурь

- `ruff check gametoblend tests scripts`: алдаагүй. `git diff --check`: цэвэр.
- `pytest`: 980 тест, 10 дэд тест тэнцсэн, 0 унасан (adapter засварын дараа).
- Бодит `index --static-preview`: 9,507 мөр. 4,735 SOURCE_PASS (535 статик ноорог орно), 1,081 HOLD, 3,691 INDEXED. Уншилтын алдаа 0, streamed scene оношлогоо 48. 239.6 секунд, процессын модны оргил RSS **5,848 MiB**, exit 0. Энэ машин дээр exit 137 давтагдаагүй ч санах ойн ачаалал A08-ийн таамгийг баталсан.

## 3. Засвар бүрийн дүн

### A01 — Unity external лавлагааг authored identity-гаар нь таних

**Алдаа:** `UnityGraph.resolve` archive alias-ийн archive нэрийг тулгадаггүй байсан. Ижил container-т sibling байхгүй үед эх хаана ч байгаа ижил нэртэй файлыг сонгодог байв. Loose файлын `Library/unity default resources` нь Unity player-ийн `<Data>/Resources/unity default resources`-д очдог ч код түүнийг `Library/` хавтсанд хайж, бодит HOLD үүсгэдэг байв. Bundle-ийн мөн адил лавлагаа зөвхөн ижил нэрээр олдож байсан.

**Бодит эхийн нотолгоо:** Source дахь external хэлбэрүүд: `archive:/CAB-x/CAB-x` 451, `archive:/BuildPlayer-X/BuildPlayer-X.sharedAssets` 48 (зөвхөн scene bundle-аас), bundle-ийн `Library/unity default resources` 115, `Resources/unity_builtin_extra` 32, loose файлын нэр 14. Суурь индексэд `resources.assets` → `Library/unity default resources` PathID 10209 (built-in Plane mesh) `missing_external` болж `CGameController`-ийн HOLD шалтгаан болсон.

**Засвар** (`gametoblend/unity.py`, `UnityGraph._external_options`):

- `archive:/<archive>/<member>` нь яг хоёр хэсэгтэй байна. Сонгогдох файл нь bundle-ийн `<member>` гишүүн бөгөөд мөн container-т `<archive>` нэртэй serialized гишүүн байх ёстой. Лавлаж буй bundle өөрөө тэр archive бол түүнийг сонгоно. Үгүй бол цорын ганц тохирол шаардана.
- `Library/unity default resources` болон `Resources/unity_builtin_extra` нь Unity player-ийн Data хавтасны `Resources/` дотор байна. Loose файлд өөрийн хавтас, bundle-д түүнийг агуулсан Data хавтас л тооцогдоно.
- Loose файлын энгийн нэр зөвхөн ижил хавтасны loose файлыг, bundle гишүүний энгийн нэр зөвхөн ижил container-ийн гишүүнийг сонгоно. Bundle-аас ирсэн бусад зам `unsupported_external` болно.
- Loose stream (`.resS`) зам ч зөвхөн ижил хавтасны файлыг сонгоно. Өмнө нь өөр хавтасны цорын ганц ижил нэртэй файлыг авдаг байв.
- HOLD шалтгаан болон `reference_issues` нь authored замыг бүтнээр нь бичнэ.

**Тест:** `tests/test_external_identity.py` (built-in remap, Data хавтас, ambiguity, буруу archive, loose namesake, өөрийн archive-ийн давуу эрх), `tests/test_source_graph_relative_paths.py`, `tests/test_reference_issue_evidence.py`, `tests/test_native_payload_integrity.py`, `tests/test_verified_reuse.py`.

### A03 — UnityFS header-ийн хил

**Алдаа:** сөрөг эсвэл тэг declared size, тэг эсвэл 4 GiB хүртэлх expanded metadata, дэмжигдэхгүй шахалтын төрөл preflight-аар өнгөрдөг байв.

**Засвар** (`gametoblend/unityfs_intake.py`): format version ≥ 6; declared size нь header ба metadata-г багтаана; шахалт нь NONE, LZMA, LZ4, LZ4HC; expanded metadata 24 байтаас (hash болон хоёр тоолуур) 64 MiB хүртэл; шахаагүй metadata-ийн хоёр хэмжээ тэнцүү; LZ4 нэг байтаас 255-аас олон байт гаргахгүй.

**Бодит эх:** 65 UnityFS файл бүгд хүлээн авагдсан. Бүгд format 7, flags `0x43` (LZ4HC), declared size = файлын хэмжээ, expanded metadata ≤ 153 байт, харьцаа 1.38–1.76.

**Тест:** `tests/test_unityfs_intake.py`.

### A04 — Кэшээс дахин ашиглах manifest-ийн schema

**Засвар** (`gametoblend/cache.py`, `reusable_publication`): receipt-ийн hash хэлбэр; manifest `format == 1`, `run_id` нь хавтасны нэртэй ижил; ID давтагдахгүй; `summary` нь мөрүүдтэй таарна; READY/PREVIEW мөрөнд файл, жижиг зураг, SHA-256, recipe, шаардлагатай бүх QA шалгалт; FILE мөрөнд файл, SHA-256; HOLD мөрөнд шалтгаан ба өөртэй нь ижил тайлан; BUILD зэрэг дотоод төлөв орохгүй. Дахин ашиглахдаа "earlier Blender QA, hashes rechecked; not rebuilt" гэж мэдээлнэ.

**Тест:** `tests/test_publication_reuse_schema.py` (22 эвдрэлийн хэлбэр, 5 receipt-ийн хэлбэр).

### A05 — Эх өөрчлөгдвөл нийтлэхгүй

**Алдаа:** `run()` эцсийн хавтсаа нийтэлсний дараа эхийг шалгаж, зөвхөн кэшийг хориглодог байв.

**Засвар** (`gametoblend/pipeline.py`, `gametoblend/cache.py`): хөрвүүлэлтийн эхэнд ангилагдсан бүх оролтын байт ба discovery-г, `--source-files` өгсөн бол companion хавтасны бүх файл болон холбоосыг хэшлэнэ. Эцсийн хавтас үүсэхээс өмнө эх, SourceFiles, converter revision-ийг дахин тулгана. Өөрчлөгдсөн бол юу ч нийтлэхгүйгээр алдаа өгнө. Нийтэлсэн `asset_index.json` нь portable `source_content_sha256`-г хадгална.

**Тест:** `tests/test_publication_source_gate.py` (ижил хэмжээ ба mtime-тай байт солих, шинэ оролт нэмэх, SourceFiles өөрчлөх).

### A07 — Receipt-ийн гарал үүсэл

`scripts/verify_static_previews.py` нь run хавтас өмнө байсан эсэхээр `publication: fresh|reused`-г бичнэ. `scripts/merge_static_preview_receipts.py` нь `publication_modes`-ийг нэгтгэж, `--require-fresh` болон `--expected-revision` сонголттой. Source-тэй холбогдсон индексийн revision-оос өөр receipt-ийг татгалзана.

### A08 — Санах ой

**Хэмжилт:** суурь индексэд extract worker 5.8 GiB хүрсэн. `UnityGraph.get` задалсан бүх объектыг worker дуустал хадгалдаг; хоёр дахь давталт нэрийг нь авахын тулд бүх Mesh, Texture2D, AnimationClip, AudioClip, Font-ийг бүтнээр задалдаг.

**Засвар:** ачаалал ихтэй payload ангиудыг (`UNRETAINED_CLASSES`) `graph.objects`-д хадгалахгүй. Тэдгээрийг декодлогчийн өөрийн кэш (mesh, зураг) хадгална. Бүрэн задлалт, нэрийн шалгалт хэвээр.

**Дүн:** бодит эх дээр ижил машинд дараалан хэмжихэд процессын модны оргил RSS 5,831 → 4,819 MiB (−1,012 MiB, −17%), хугацаа 261.6 → 271.8 секунд (+3.9%). Профайлаар бүх `parse_as_object` нийт 14.9 секунд, давтан задлалт ойролцоогоор 7 секунд (Mesh 4.8, AnimationClip 2.2) зарцуулсан нь хугацааны өсөлтийг тайлбарлана. Индексийн агуулга өөрчлөгдөөгүй (4.2).

**Тест:** `tests/test_graph_memory.py`.

### A02, A06 — Суурь commit-д засагдсан

Суурь `5e19a1e` нь NO-GO аудитын дараах commit бөгөөд эдгээрийг аль хэдийн засжээ. Кодыг уншиж, тестийг дахин ажиллуулж баталгаажуулав.

- **A02:** `scripts/verify_static_previews.py` `selection()` нь давхардсан index ID, хос бус эсвэл буруу холбоостой ноорог, дутуу хосыг dictionary үүсгэх үед татгалзана (`tests/test_preview_audit.py::test_selection_rejects_duplicate_index_ids_before_sharding`).
- **A06:** бүрэн индекс `index_schema`, `index_options`, `source_content_sha256`, revision, toolchain-ийг нэг record-д хадгална. Receipt нь тэдгээрийг амьд эхтэй тулгана (`tests/test_index_source_binding.py`). A05-ийн засвар нийтэлсэн `asset_index.json`-д мөн ижил digest-ийг бичнэ.

### N1 — Индексийн байт hash seed-ээс хамаардаг байсан (шинэ олдвор)

**Алдаа:** `indexing._annotate_entries` нь `diagnostic_counts`-ийг set-ээс бөглөдөг тул түлхүүрийн дараалал Python процесс бүрийн string hash seed-ийг дагадаг байв. Суурь кодыг бодит эх дээр хоёр удаа ажиллуулахад агуулга ижил ч файлын байт (`material_mapping` түлхүүрийн байрлал) өөр гарсан. Receipt нь индекс файлын SHA-256-тай холбогддог тул ижил эхээс давтан гаргасан индекс өөр digest авдаг байв.

**Засвар** (`gametoblend/indexing.py`, `69d058e`): `diagnostic_counts`-ийг кодоор эрэмбэлнэ.

**Тест:** `tests/test_index_determinism.py`: 6 өөр `PYTHONHASHSEED`-д ижил байт гарна. Засваргүй код 6 өөр гаралт өгч унасан.

### A15, A16 — CI болон хамаарлын түгжээ

- CI `claude/**` салбарын push дээр ажиллана.
- `Pillow==13.0.0` болгон тогтоов. `requirements.lock` нь шалгасан 20 багцыг яг хувилбар, SHA-256-тайгаар түгжинэ. CI болон `bin/setup` зөвхөн `--require-hashes`-ээр суулгана. Pip болон uv-ээр шинэ орчинд суулгахад шалгасан багцтай яг ижил гарсан.

## 4. Засварын дараах шалгалт

### 4.1 Тест ба CI

- `ruff check gametoblend tests scripts`: алдаагүй. `git diff --check`: цэвэр.
- Локал `pytest -q -ra`: **1052 тест, 10 дэд тест тэнцсэн, 0 унасан** (793 секунд). Суурьтай харьцуулахад 72 тест нэмэгдсэн.
- GitHub Actions `GameToBlend tests` run `49145125106` (`8149aaa`, `claude/happy-shannon-9e4sln` push): **success**. Албан ёсны Blender суулгалт, `requirements.lock`-оос `--require-hashes` суулгалт, ruff, production worker тусгаарлалт, бүх regression болон Blender round-trip тест тэнцсэн. Энэ нь A15-ийн бие даасан CI нотолгоо.
- Хэрэглэгчийн зөвшөөрлөөр `main`-ийг `5e19a1e` → `8149aaa` болгож force-гүй fast-forward хийсэн.

### 4.2 Бодит эх дээрх дахин индекс

`./bin/gametoblend index <mognol> --static-preview`. Хугацаа, санах ойг ижил машин дээр өөр ачаалалгүй үед дараалан хэмжив.

| | Суурь `5e19a1e` | Засвар `8149aaa` |
|---|---|---|
| Exit | 0 | 0 |
| Мөр | 9,507 | 9,507, ID-ууд ижил |
| SOURCE_PASS / HOLD / INDEXED | 4,735 / 1,081 / 3,691 | ижил |
| Уншилтын алдаа / streamed scene оношлогоо | 0 / 48 | 0 / 48 |
| `reference_issues` | `null_pointer` 19, `missing_external` 1 | `null_pointer` 19 |
| Хугацаа | 261.6 сек | 271.8 сек |
| Процессын модны оргил RSS | 5,831 MiB | 4,819 MiB |

- Суурийн эхний хэмжилт 239.6 секунд байсан. Ижил кодыг дахин ажиллуулахад 261.6 секунд гарсан тул хугацааг зөвхөн ижил нөхцөлийн хос хэмжилтээр харьцуулав.
- Агуулгаараа өөрчлөгдсөн цорын ганц мөр нь `CGameController` (`0735bba31b679d9ea436befd`). Түүний `GraphicPreloadController/GraphicPreloadCamera/Plane` MeshRenderer одоо `Resources/unity default resources` PathID 10209 буюу Unity-ийн built-in Plane mesh (200 гурвалжин), WzUnlitBlack материал болон түүний shader-тай холбогдсон. "Missing or ambiguous external Unity file Library/unity default resources" шалтгаан алга болсон. CanvasRenderer зэрэг бусад шалтгаанаар HOLD хэвээр.
- Бусад 9,506 мөрийн хамаарал, холбоос, төлөв, шалтгаан ижил. Шинэ хатуу шийдвэрлэлт bundle-ийн built-in болон `archive:/` лавлагааг өмнөхтэй ижил объект руу шийдсэн. Ижил нэрээр нөхөгдөж байсан зөв холбоос алдагдаагүй.
- Засварын кодыг хоёр удаа ажиллуулахад индексийн файл байтаараа ижил гарсан.
- N1-ийн дараах эцсийн код (`69d058e`): exit 0, 9,507 мөр, агуулга `8149aaa`-тай ижил. Байтын ялгаа нь зөвхөн эрэмбэлэгдсэн `diagnostic_counts` ба `revision`. Оргил RSS 4,873 MiB. Тестийн суитэй зэрэг ажилласан тул хугацааг харьцуулаагүй.
- Зөвхөн graph ачаалахад (extract хийхээс өмнө) RSS 3,266 MiB, 265,475 объект, 79 секунд. Serialized объектын нийт хэмжээ 423 MB: Mesh 241, AnimationClip 95, Shader 22, MonoBehaviour 16 MB. Үлдсэн санах ойн дийлэнх нь UnityPy бүх файлыг нэг дор ачаалснаас үүдэлтэй.

### 4.3 Бодит хөрвүүлэлт ба дахин ашиглалт

`./bin/gametoblend run <mognol> --asset-id 981068b323dc3c643d30b0b7` (`Door_A`, Objects), эцсийн код, Blender 5.3.0 adapter:

- 1-р ажиллуулалт: 83 секунд, **READY 1**, 14 QA шалгалт тэнцсэн. Нийтэлсэн `asset_index.json`-ийн `source_content_sha256` (`2bf4122a…aff7`) нь бодит эхийн индексийн digest-тэй ижил (A05).
- Ижил командыг дахин ажиллуулахад 2 секунд: "Reused verified library … (earlier Blender QA, hashes rechecked; not rebuilt)". A04-ийн хатуу schema шалгалт бодит publication-ийг хүлээн авсан.
- Гаралтыг Git-д оруулаагүй.

## 5. Нээлттэй үлдсэн ажил

- **A09:** ChickenCollectionItem `632a81f10c7bb07e44361a64`, Goat `b594b19a096029a64df348a6`, CS_Waitress `4b11cbe619fe80ebc6fef435` ноорогт 1-р кадрын skin шалгалт унасаар. `verify_skin`-ийн хүлээгдэх утгыг `mathutils` (float32)-аар тооцдог. Босгыг сулруулахгүйгээр эх float64 LBS лавлагаа, Blender-ийн бодит evaluated mesh, дахин нээх ба Append-ийг хамт шалгах ёстой. Энэ ээлжинд хөндөөгүй.
- **A10:** 48 scene bundle-ийг ердийн экспортоос хассан хэвээр.
- **A11–A14, A17:** idle timeout, PREVIEW/READY-ийн тусдаа сан, desktop GUI, сургалтын эрэмбэ, shader/runtime fidelity нээлттэй.
- Бүх SOURCE_PASS эхийг Blender-ээр хөрвүүлж ID бүрийн үр дүн гаргаагүй. 535 нооргийг шинэ revision дээр дахин баталгаажуулаагүй.
- A08: бүх файл UnityPy-д нэг дор ачаалагдсан хэвээр; зөвхөн graph 3.2 GiB эзэлнэ (4.2). Дараагийн алхам нь bundle бүрийг шаардлагатай үед ачаалах lazy graph болон дахин эхлүүлэх боломжтой индекс. Exit 137-ийн бодит шалтгаан (cgroup limit, signal) өөр машин дээр нотлогдоогүй.

## 6. Давтах командууд

```bash
./bin/setup
export GAMETOBLEND_BLENDER=/path/to/blender   # 5.3.0
./bin/gametoblend tools
.venv/bin/ruff check gametoblend tests scripts
.venv/bin/python -m pytest -q -ra
./bin/gametoblend index "$SRC" --static-preview > "$QA/source.json"
```
