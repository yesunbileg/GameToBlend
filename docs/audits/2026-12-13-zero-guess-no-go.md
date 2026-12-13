# GameToBlend — Zero Guess NO-GO аудит

**Огноо:** 2026-12-13 (Asia/Ulaanbaatar)  
**Хамрах хүрээ:** өмнөх Phase 1–4 аудит, GitHub source inspection, CI logs, Source manifest graph, тусгаарласан synthetic probes.  
**Шийдвэр:** **NO-GO — production library бүрэн батлагдаагүй.**  
**Горим:** Read-only audit. GitHub, Source, main болон production asset-д өөрчлөлт оруулаагүй.

**Нийтийн репод зориулсан хувилбар.** Энэ аудит `a9e2acf`-ийг шалгасан түүхэн баримт; туршилтын оролт, raw log болон нотолгооны ZIP-г энд нийтлээгүй. Дараагийн [`ebb7f20`](https://github.com/yesunbileg/GameToBlend/commit/ebb7f204e3ff259d03611b26e3210eacc8795a46)-д 48 scene-ийн лавлагааны аудит, ChickenCollectionItem-ийн тусдаа эерэг туршилт нэмэгдсэн. Тэдгээр нь ердийн scene export болон production rig-ийн төлөвийг өөрчлөөгүй.

> Энэ тайлан нь нотолгоог нэгтгэсэн баримт бичиг болохоос бүх 195 файлыг мөр бүрээр шалгасан, бүх Unity binary-г decode хийсэн эсвэл бүх Blender asset-ийг шинээр хөрвүүлсэн гэсэн баталгаа биш. Өмнөх тайлан дахь эрсдэлийг бодитоор гарсан defect-ээс тусад нь тэмдэглэв.

## Агуулга

1. [Baseline ба нотолгооны ангилал](#1-baseline)
2. [Эцсийн тоон бүртгэл](#2-inventory)
3. [Шинэ асуудлын нэгдсэн бүртгэл](#3-findings)
4. [Source, dependency, map](#4-source-map)
5. [Geometry, rig, animation](#5-rig)
6. [Material, texture, effect](#6-material)
7. [Cache, performance, creator workflow](#7-workflow)
8. [Security, publication, CI](#8-release)
9. [Түүхэн аудит ба засагдсан хэсэг](#9-history)
10. [Subsystem matrix](#10-matrix)
11. [Засварын ажлын дараалал ба acceptance](#11-plan)
12. [Давтах арга, raw evidence, хязгаарлалт](#12-evidence)

<a id="1-baseline"></a>
## 1. Baseline ба нотолгооны ангилал

| Объект | Пин / батлагдсан утга | Нотолгоо |
|---|---|---|
| GameToBlend branch | `cloud/creator-library-20261212` | [Branch](https://github.com/yesunbileg/GameToBlend/tree/cloud/creator-library-20261212) |
| Audit commit | `a9e2acf4fdddbe72082b4398a2b0b67591128605` | [Commit](https://github.com/yesunbileg/GameToBlend/commit/a9e2acf4fdddbe72082b4398a2b0b67591128605) |
| Main commit | `2b82ac7614524aff9710fc32123808a4bab1edb5` | [Commit](https://github.com/yesunbileg/GameToBlend/commit/2b82ac7614524aff9710fc32123808a4bab1edb5) |
| Branch comparison | Main-аас 4 commit ahead, 0 behind; merge base = main | [Compare](https://github.com/yesunbileg/GameToBlend/compare/2b82ac7614524aff9710fc32123808a4bab1edb5...a9e2acf4fdddbe72082b4398a2b0b67591128605) |
| Source commit | `7434ed26b262e759e3f68fed759dfc77f2ca73c0` | [Source/mognol](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0/mognol) |
| Handoff blob | `26a41b37de7b4b66d66e1218163c4f7c4159bb26` | [HANDOFF.md](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md) |
| Handoff converter revision | `49e5ed7dbe88747f21e3` | Handoff L5; энэ нь Git commit SHA биш |
| Git tree | 195 tracked files; `gametoblend/` 38, `scripts/` 6, `tests/` 135, бусад 16 | [Pinned Git tree API](https://api.github.com/repos/yesunbileg/GameToBlend/git/trees/a9e2acf4fdddbe72082b4398a2b0b67591128605?recursive=1), `truncated=false` |

**Нотолгооны шошго:**

- **CI** — GitHub Actions job/log-оос шууд шалгасан.
- **TREE** — pinned Git tree, manifest, commit metadata-аас шууд тооцсон.
- **EXACT-PROBE** — Git blob SHA-1 нь таарсан production module-ийг synthetic fixture дээр ажиллуулсан.
- **EXTRACT-PROBE** — эх функцийн логикийг тусгаарлан хуулж ажиллуулсан. Бүтэн production module/integration биш.
- **CODE** — pinned source control flow-аар батлагдсан шинж, contract gap эсвэл боломжит эрсдэл; runtime reproduction биш.
- **REPORTED** — repository-ийн өмнөх QA баримтад бичигдсэн бодит туршилт; энэ аудитын явцад тухайн raw artifact/Unity/Blender run-ийг бие даан давтаагүй.
- **NOT RUN / UNKNOWN** — баталгаа хүрэлцээгүй. PASS эсвэл FAIL гэж таахгүй.

`SOURCE_PASS` = эх өгөгдлийн тодорхой шалгалт давсан. `READY` = хөрвүүлж, шаардлагатай Blender QA давсан гэж publication бүртгэлд тэмдэглэсэн файл. `PREVIEW` = хязгаарлалттай хөрвүүлэлт. `HOLD` = шаардлага хангаагүй буюу баталгаа дутуу. `FILE`, `INDEXED` нь READY 3D asset биш. Үндсэн шаардлага: эхийн утга зохиохгүй, exact source identity ашиглах, нэг asset-д нэг `.blend`, шаардлагатай texture packed, rig/action-ийг эхтэй тулгах.

<a id="2-inventory"></a>
## 2. Эцсийн тоон бүртгэл

### 2.1 Frozen source индекс (REPORTED)

[Handoff L18–32](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L18-L32), [L91–95](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L91-L95), [L112–116](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L112-L116).

| Хэмжүүр | Тоо | Тайлбар |
|---|---:|---|
| Эх GameObject roots | 5,011 | Хөлдөөсөн index; бүх raw GameObject биш |
| SOURCE_PASS | 4,200 (83.82%) | Бүгд Blender-д хөрвүүлэгдээгүй |
| HOLD original | 811 (16.18%) | Original төлөв өөрчлөгдөөгүй |
| SOURCE_PASS, warning-гүй | 2,227 | 4,200-ын дэд бүлэг |
| SOURCE_PASS, review/limit | 1,973 | 4,200-ын дэд бүлэг |
| Тусдаа static draft ID | 535 | 811-ийн 535 original-д харгалзана |
| PREVIEW drafts | 532 | Өмнөх 8 legacy receipt-ийн нэгтгэл; fresh rebuild биш |
| HOLD drafts | 3 | Сүүлийн гурван rig дахин унасан гэж Handoff-д мэдээлсэн |
| Draft үүсээгүй original | 276 | 811 − 535 |
| Passing draft байхгүй original | 279 | 276 + 3; бүх 811 original HOLD хэвээр |
| Бүтэн сангийн READY тоо | UNKNOWN | 4,200-г READY гэж тооцохгүй |
| Шинэ full index | NOT COMPLETED | 74 native оролттой decoder exit 137 |
| 535 шинэ хөрвүүлэлт | NOT RUN | Legacy receipt дахин уншсан нь шинээр build хийсэнтэй адилгүй |

Эдгээр нь өмнөх өөр pipeline-ийн 21,634 export эсвэл 2,221 READY гэх тоотой нийлүүлэх боломжгүй. Scope, toolchain, asset identity адил болохыг батлаагүй.

### 2.2 HOLD шалтгаан

276 draft-гүй original-ийн эхний саадын ангилал ([Handoff L92](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L92)):

| Шалтгаан | Тоо |
|---|---:|
| Сэргээх mesh-гүй | 123 |
| CanvasRenderer | 84 |
| ShadowsOnly | 14 |
| Source normal-гүй давхар гурвалжин | 11 |
| VFX | 5 |
| Бусад | 39 |
| **Нийт** | **276** |

Давхцаж болох diagnostic ангилал: animation binding 411, effect fidelity 217, material mapping 171, mesh attributes 108. Эдгээрийг нэмээд unique HOLD тоо гэж тайлагнахгүй.

### 2.3 QA-ийн нотолгоо

| Хувилбар | Үр дүн | Нотолгооны төрөл |
|---|---|---|
| Main `2b82ac76`, Blender 5.3.0 | 679 passed, 8 warnings, 639.45 s | CI — бодит GitHub log |
| Main үеийн Blender 4.3.2 | 665 passed, 13 failed, 1 skipped, 537 s | REPORTED — historical audit |
| Main үеийн Blender 5.3.1 Python API | 679 passed, 0 failed, 0 skipped, 559 s | REPORTED — historical audit; desktop биш |
| Өмнөх Creator suite, Blender 5.3.1 | 848 тест + 10 subtest; нэг тестийг setup файл сэргээсний дараа тусад нь давтсан | REPORTED — Handoff L79; нэг clean full run биш |
| Сүүлийн Creator suite, Blender 5.3.0 | 886 unique tests + 10 subtests, 6 batches | REPORTED — Handoff L116; production namespace биш тусдаа QA wrapper |
| Creator commit-ийн GitHub CI | NOT RUN | Push / PR / workflow_dispatch query-д run байхгүй |
| Энэ аудитын synthetic probes | 17 fixture cases: 10 reproduced/accepted cases, 7 controls | EXACT-PROBE 12 + EXTRACT-PROBE 5; бүтэн regression биш |

**CI нотолгоо:** [Main Actions run 48888645892](https://github.com/yesunbileg/GameToBlend/actions/runs/48888645892), [job 150349072457](https://github.com/yesunbileg/GameToBlend/actions/runs/48888645892/job/150349072457). 643 мөртэй логийн гол утга:

```text
2026-12-11T22:25:00.6066686Z Blender 5.3.0
2026-12-11T22:25:13.2674609Z All checks passed!
2026-12-11T22:25:13.4926602Z Blender 5.3.0 (02f0899d78e3) / Python 3.12.3 / UnityPy 1.25.4 / Pillow 13.0.0 / PyYAML 6.0.3 / texture2ddecoder 1.0.6 / etcpak 0.9.15 / astc-encoder-py 0.1.12 / lz4 4.4.5 / fmod_toolkit 0.1.3
2026-12-11T22:25:33.3068505Z collected 679 items
2026-12-11T22:35:53.5475956Z ================= 679 passed, 8 warnings in 639.45s (0:10:39) ==================
```

886 − 679 = 207 гэсэн зөрүү бий. Гэхдээ test ID жагсаалтыг хоёр suite хооронд тулгаагүй тул 207 шинэ тест нэмэгдсэн гэж дүгнэхгүй. Main run-ийн PASS нь Creator commit-д автоматаар шилжихгүй.

<a id="3-findings"></a>
## 3. Шинэ асуудлын нэгдсэн бүртгэл

Priority нь энэ аудитын санал; хэрэглэгчийн өмнөөс release шийдвэр гаргаагүй. Нэг issue-ийн олон шинжийг тусдаа defect гэж хэт тоолоогүй.

| ID | Priority | Төлөв / нотолгоо | Асуудал ба нөлөө |
|---|---|---|---|
| A01 | P0 | EXTRACT-PROBE, REPRODUCED | Archive external lookup authored archive identity-г бүх замд тулгахгүй; буруу sibling/namesake сонгож чадсан. |
| A02 | P1 | EXTRACT-PROBE, REPRODUCED | Draft selection duplicate original ID-г dictionary-д collapse хийж хүлээж авсан. |
| A03 | P0 | EXACT-PROBE, GAP | UnityFS header preflight negative/zero declared size, zero/huge expanded metadata-г хүлээн авсан. Full decoder OOM нотлогдоогүй. |
| A04 | P0 | EXACT-PROBE, GAP | Cache validation шаардлагатай file/report/QA schema байхгүй manifest-ийг matching receipt-тэй үед зөвшөөрсөн. |
| A05 | P0 | CODE | Source integrity recheck нь library нийтэлсний дараа; cache-г хүчингүй болгох боловч өмнөх publication-ийг буцаахгүй. |
| A06 | P0 | CODE | Frozen source index болон portable source digest заавал нэг record-д холбоогүй. |
| A07 | P1 | CODE | Receipt merge-д trusted revision/toolchain pin, artifact bytes-ийн бие даасан шалгалт байхгүй; legacy receipt зөвшөөрдөг. |
| A08 | P0 | REPORTED + CODE | Бүтэн source index exit 137. Whole-graph loading/cache байна. Үндсэн шалтгаан, peak RAM UNKNOWN. |
| A09 | P0 | REPORTED | ChickenCollectionItem, Goat, CS_Waitress rig-ийн frame-1 deformation алдаа. |
| A10 | P0 | REPORTED + TREE | 48 scene admission BLOCKED; 20 external declaration manifest closure-д байхгүй. Текст manifest өөрөө бүрэн. |
| A11 | P1 | CODE | Worker hard timeout; удаан боловч идэвхтэй процессийг ч хугацаа дуусахад зогсооно. |
| A12 | P1 | CODE | PREVIEW Collection asset-marked; тусдаа catalog/path байгаа ч нэг run root-ийг library болгосон үед PREVIEW харагдах боломжтой. Product policy gap, Blender defect биш. |
| A13 | P1 | CODE + REPORTED | GUI selection нь source path string-д түшиглэнэ; digest-bound selection, cancel/resume desktop E2E батлагдаагүй. |
| A14 | P2 | CODE | Learning recipe ranking Blender build PASS/FAIL дээр; эцсийн publication/creator acceptance, performance-р эрэмбэлэхгүй. |
| A15 | P0 | CI + CODE | Creator branch push-д CI trigger байхгүй; энэ commit-ийн independent CI алга. |
| A16 | P1 | TREE + CODE | Python dependency lockfile алга, Pillow `>=10`; transitive dependency lock бүрэн биш. Main protection off гэж API мэдээлсэн. |
| A17 | P1 | REPORTED | Shader/runtime parity, animation coverage, LOD/effects, бүх source asset-ийн per-ID conversion нотолгоо дутуу. |

### A01 — Exact archive identity resolution

**Эх:** [unity.py L391–444](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L391-L444). `resolve()` нь explicit loose path-д exact matching хийдэг. Archive alias branch-д basename candidate set, sibling preference, PathID болон class check ашигладаг. `FileIdentifier`-ийн authored archive identity-г candidate бүртэй бүтнээр тулгахгүй.

**Probe-ийн дүн:** Төстэй нэртэй serialized файл буруу сонгогдох боломжийг хиймэл шалгалтаар баталсан. Бүх нэр дэвшигч байхгүй хяналтын жишээ HOLD болсон.

**Хязгаар:** mock serialized objects; жинхэнэ UnityPy archive alias-ийн семантик болон Source дахь буруу сонголтын тоог хэмжээгүй. Бодит 5,011 asset бүгд буруу гэж үзэхгүй.

**Acceptance:** authored full identity-ийн authoritative утгыг Unity format metadata-аар тогтооно; exact matching, ambiguity rejection, missing target, nested bundle, ижил PathID/type negative fixture; зөв sibling control; raw Source дээр бүх холбоосын audit. Зүгээр basename эсвэл нэрээр нөхөхгүй.

### A02 — Duplicate original ID

**Эх:** [verify_static_previews.py L22–46](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/scripts/verify_static_previews.py#L22-L46).

**Probe-ийн дүн:** Original ID-ийн давхардсан мөр татгалзагдаагүй; давхардсан draft болон эцсийн publication давхардал тусдаа шалгагддаг.

**Acceptance:** dictionary үүсгэхээс өмнө schema, unique original IDs, unique draft IDs, cross-role collision, exact one-to-one pair-ийг шалгах. Давхардсан бүх row-той fixture fail.

### A03 — UnityFS header bounds

**Эх:** [unityfs_intake.py L27–69](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unityfs_intake.py#L27-L69). Git blob `12a7a2d0defa5f46580fb948b446ea732bbf28b4`.

**Probe-ийн дүн:** Зарласан хэмжээ болон тайлагдсан metadata-ийн зарим хязгаар буруу утгаа preflight түвшинд шүүгээгүй. Файлын бодит хязгаараас давсан оролтыг хяналтын шалгалт татгалзсан.

Preflight нь header-only гэж зориуд тэмдэглэдэг. `ACCEPTED` гэдэг нь valid Unity bundle эсвэл full decoder acceptance гэсэн үг биш. Huge value бодитоор allocation хийсэн, security exploit эсвэл exit 137 үүсгэсэн гэж дүгнээгүй.

**Acceptance:** format-specific valid declared size/version/flags/range/expanded bound; memory/resource budget; valid real bundle-ийг false reject хийхгүй; decoder-level tests production isolation-д ажиллах.

### A04 — Cache schema validation

**Эх:** [cache.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/cache.py), `reusable_publication()`, blob `ecd2715d863a769c8445a7b3a3960458459df83f`.

**Probe-ийн дүн:** Cache reuse нь төлөв тус бүрд заавал байх файл, тайлан, QA-ийн бүтцийг бүрэн шалгахгүй. Байтын хэш дангаараа Blender-ийн баталгааг орлохгүй. Энэ нь хиймэл шалгалт; production-д гэмтсэн гаралт нийтлэгдсэнийг нотлоогүй.

**Acceptance:** manifest version, unique IDs, mandatory per-status schema, summary counts, required checks, trusted provenance, catalog, exact byte hashes. Fresh Blender QA-г cache бүрт давтах эсэх нь trust model-оос хамаарна; cache reuse нь rebuild биш гэдгийг тодорхой мэдээлэх.

### A05 — Source mutation ба publication order

**Эх:** [pipeline.py L704–855](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/pipeline.py#L704-L855), [cache.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/cache.py).

**Кодын дүгнэлт:** Эх өөрчлөгдсөн эсэхийг шалгах эцсийн баталгаа нийтлэлтийн дараа хийгдэх зам байна. Энэ нь cache reuse-г хориглож болох ч нийтэлсэн гаралтыг буцаахгүй. Зэрэгцээ өөрчлөлттэй production run хийгдээгүй.

**Acceptance:** immutable snapshot, content digest; initial/final discovery and bytes check; source mismatch-д fail closed, final path үүсгэхээс өмнөх gate; mutation test; no silent promotion.

### A06 / A07 — Index болон receipt provenance

**Эх:** [indexing.py L117–177](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/indexing.py#L117-L177), [verify_static_previews.py L16–113](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/scripts/verify_static_previews.py#L16-L113), [merge_static_preview_receipts.py L14–101](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/scripts/merge_static_preview_receipts.py#L14-L101), [pipeline.py L84–99](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/pipeline.py#L84-L99).

Одоогийн хамгаалалт: shard ID partition, source owner, status, counters, hash format, same revision/toolchain, optional trusted source digest, before/after source digest, PREVIEW file hashes болон original HOLD report equality. `verify()` нь actual library file-уудыг шалгана.

Үлдэгдэл:
- Full source index JSON-д portable source content digest заавал байхгүй.
- `--rebuild` optional; cache hit хийсэн audit-ийг fresh conversion гэж үзэж болохгүй.
- Merge нь receipt дотор бичсэн hash-ийг шалгана, merge хийх үед actual `.blend`/PNG/HOLD байтыг дахин нээхгүй. Ижил revision нь trusted expected current revision гэсэн үг биш.
- `revision()` package-ийн top-level `.py` + `skills.json`-ийг хэшлэдэг; tests, scripts, dependency lock, CI болон full Git tree орохгүй.
- Legacy receipt-д portable digest байхгүй. Өмнөх 530 PREVIEW ID list байхгүй.

**Acceptance:** full commit/tree pin, expected converter revision & toolchain, classified source digest ба index SHA, unique per-ID receipt, actual artifact verification, fresh/reused flag, regression baseline ID list. Legacy receipt-г түүхэн нотолгоо гэж хадгалж release gate-д шинэ evidence шаардах.

<a id="4-source-map"></a>
## 4. Source, dependency, map

### 4.1 Git tree болон manifest (TREE)

Source tree API: [recursive tree](https://api.github.com/repos/yesunbileg/Source/git/trees/7434ed26b262e759e3f68fed759dfc77f2ca73c0?recursive=1), `truncated=false`. `mognol/` дотор 293 файл, Git blob size-ийн нийлбэр 839,102,025 байт. Үүнээс өмнөх scanner-ийн ангилсан 74 native + 3 resource, 784,682,521 байт гэдэг нь өөр scope (historical [creator-library-audit.md L13](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/docs/creator-library-audit.md#L13)).

- 129 DLL, 65 manifest, 3 `.resS`, 5 `.bnk` Git tree-д байна. Audio decode/permission/availability тусад нь NOT RUN; өмнө audio skip хүссэн тул release scope-г user шийднэ.
- Хамгийн том bundle: `mognol/StreamingAssets/Standalone/Bundles/base` — 64,061,143 байт.
- [Bundles.manifest](https://github.com/yesunbileg/Source/blob/7434ed26b262e759e3f68fed759dfc77f2ca73c0/mognol/StreamingAssets/Standalone/Bundles/Bundles.manifest), Git blob `ef276510a8f7ce892122cc7222ff8983d85a6500`.

| Шалгалт | Үр дүн |
|---|---:|
| Central manifest bundle nodes | 64 |
| Declared edges | 256 |
| Missing bundle file | 0 |
| Missing per-bundle manifest | 0 |
| Declared dependency target missing | 0 |
| Graph cycle | 0 |
| Тус бүрийн manifest dependency set төвтэй таарсан | 64/64 |
| Unparsed / fetch errors (эцсийн 4 багц) | 0 |
| Dependency-гүй node | `aldaengine` |
| Хамгийн том transitive closure | `northtown`: 9 dependencies |

Төв manifest болон 64 sidecar manifest-ийн `Dependencies:` мөрүүдийг Windows authored path-ийн эцсийн bundle нэрээр харьцуулсан. Энэ нь **зөвхөн manifest dependency нэрийн тулгалт**, PPtr resolver-д basename ашиглах зөвшөөрөл биш. Эхний 64-call оролдлого tool-call limit-д хүрсэн, дараа нь 16 × 4 багц бүрэн амжилттай. Binary CRC, AssetFileHash, TypeTreeHash утгыг actual binary-тай тулгаагүй.

### 4.2 48 mixed scene bundle (REPORTED)

[Handoff L91, L114–115](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L114-L115).

| Нотолгоо | Тоо |
|---|---:|
| Scene bundle | 48 |
| Serialized members | 96 |
| Direct scene → companion PPtr ownership witness | 48 |
| Witness class | 36 Material / 10 Mesh / 2 MonoScript |
| External declaration | 559 |
| Same bundle | 48 |
| Unity built-in | 115 |
| Direct manifest | 368 |
| Transitive manifest | 8 |
| CAB exists, manifest closure-д байхгүй | 20 |
| 3 scene-д шалгасан selected-type PPtr | 8,986 таарсан |
| Ordinary export admission | 0/48 (48/48 excluded) |

[Scene audit code](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/scripts/audit_streamed_scenes.py) direct witness болон closure-ийг тусдаа авч үздэг. `external_dependency_closure: not_verified`, `ordinary_export_admission: blocked` гэж тайлагнана. Church-ийн 3 MeshCollider холбоос transitive resolution-аар шийдэгдсэн гэж Handoff мэдээлсэн.

**Дүгнэлт:** manifest файл болон declaration graph бүрэн гэдэг нь object identity, resource byte range, MonoScript runtime эсвэл map харагдац бүрэн гэдгийг нотлохгүй. 20 declaration-ийг нэрээр хүчээр холбохгүй. 48 scene-д бүх serialized members, typed PPtr, built-in allowlist, external CAB ownership, texture/mesh/audio stream, hierarchy, visibility, material slot, light/LOD болон Blender reopen/Append шалгана. Runtime gameplay-г Blender geometry conversion-той адилтгахгүй.

### 4.3 Memory / exit 137 (A08)

[unity.py L285–389](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L285-L389), [L2059–2100](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L2059-L2100). `UnityGraph` бүх native/resource names-аар env.load_file хийж, serialized/readers/resources индекс, parsed object cache үүсгэнэ. Asset ID filter дараа нь үйлчилнэ. Cached scene exclusions байгаа бол зарим ачаалал алгасагдана. Энэ control flow нь source load-ийн хэмжээг бууруулах боломжийг харуулна; RAM peak-ийг хэмжсэн баримт биш.

Exit 137 нь kill-тэй нийцнэ; OOM, host limit, external termination аль нь болохыг cgroup events, exit signal, worker log, peak RSS-гүйгээр батлахгүй. `BLENDER_BATCH_SIZE=32` нь build workload-ийг хуваадаг; graph memory bound биш. Per-bundle lazy decode, dependency closure proof, checkpoint, bounded parsed cache, error taxonomy-г regression-ийн дараа нэвтрүүлэх саналтай.

<a id="5-rig"></a>
## 5. Geometry, rig, animation

### 5.1 Үлдсэн гурван rig (A09, REPORTED)

[Handoff L64, L89, L112–113](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L112-L113), [next-agent-prompt L70–80](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/docs/next-agent-prompt.md#L70-L80).

| Asset | Draft ID | Зөрсөн орой | Эхний зөрүүтэй орой, frame 1 | Өмнөх хэмжсэн coordinate diff |
|---|---|---:|---:|---:|
| ChickenCollectionItem | `632a81f10c7bb07e44361a64` | 462/476 (97.06%) | 0 | ~0.000977 X |
| Goat | `b594b19a096029a64df348a6` | 256/1,344 (19.05%) | 6 | ~0.000184 Y |
| CS_Waitress | `4b11cbe619fe80ebc6fef435` | 1,170/6,257 (18.70%) | 58 | ~0.000179 X |

Chicken scale 0.0006; Goat эхээс хол root байрлал; Waitress том mesh-local координат, жижиг bind scale. Эхийн Transform/bind/weights-аас binary64 LBS тооцсон гэж Handoff мэдээлсэн. `rel_tol=3e-6`, `abs_tol=0.00015` хоёул хэрэглэгддэг. Дан absolute diff-ээр бүх vertex-ийн acceptance эсвэл float32-аар боломжгүй гэсэн дүгнэлт хийхгүй.

- Diagnostic-only common-parent position/scale neutralization нь Chicken, Goat-д тусалсан; Waitress-д туслаагүй.
- Нэг ястай local driver fixture ажилласан. Олон ястай mixed weights fixture-д world matrix байт ижил байсан ч ~0.00164 зөрүү гарсан гэж тайлагнасан.
- Сүүлийн бодит run: 4 SHA-pinned bundle, 3 draft + 3 original HOLD; 0 шинэ PREVIEW/READY.
- Near-opposite +Y bind axis-ийн засвар: `0f8eeeecd4a7c40cd2b69a9f` E-BanditLittlePerson, `c3eb49e80f5f23b7130502bd` E-ZombiePuker хоёр PREVIEW болсон гэж мэдээлсэн. Original HOLD хэвээр. 46 targeted tests гэж Handoff L65 мэдээлсэн.

**Код:** [blender_worker.py — bind frame](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/blender_worker.py#L73), [skin creation](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/blender_worker.py#L543), [skin verification](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/blender_worker.py#L1890). World/local matrix path, `mathutils.Matrix`, constraint conversion-г хэмжиж тусгаарлах хэрэгтэй. Нэг тодорхой root cause бүх 3 rig-д батлагдаагүй.

**Acceptance:** source world transform, bind, weights, hierarchy, pose, Action хэвээр; independent float64 LBS reference; actual evaluated mesh at rest + posed + frame 1 + motion; save/reopen/clean Append; wrong bone target/weights/matrix negative controls; tolerance сулруулахгүй, geometry зохиохгүй. Editable armature заавал.

### 5.2 Mesh & animation capability (CODE)

[Unity renderer/skin L980–1101](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L980-L1101), [controller L1201–1280](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L1201-L1280), [legacy actions L1458–1535](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L1458-L1535), [animation.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/animation.py), [blender_retime.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/blender_retime.py), [README capability limits](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/README.md).

| Feature | Батлагдсан code policy / үлдэгдэл |
|---|---|
| Mesh, pivot, hierarchy, UV, normals, vertex color, tangent | Adapter/QA байгаа; per-ID бүрэн run байхгүй |
| Repeated triangles | Static draft-д duplicate vertex, source index `UnitySourceVertex`; source normals байхгүй бол HOLD |
| Skin | Bone pointer, bind count, weight row/finite/indices шалгана; variable influences HOLD |
| Bind pose | Shear, reflection, nonuniform scale-г консерватив HOLD |
| Morph-only | Bone-гүй гэдгийг explicit evidence-аар батлах нөхцөлтэй |
| Blend shape | Deltas шалгадаг; normal/tangent delta runtime fidelity дутуу бол PREVIEW |
| Animator | Controller/override exact IDs, duplicate override rejection; optimized hierarchy HOLD |
| Legacy animation | Exact hierarchy path; unsupported curves/events/wrap HOLD; зарим quaternion PREVIEW |
| Packed animation | Scalar binding validation, dense/streamed/constant data; unbound take тусад нь тэмдэглэнэ |
| Root motion, animation events, unsupported binding | HOLD/unsupported scope; Unity runtime state machine бүрэн conversion биш |
| NLA, FPS | Retiming module байна; unedited independent Append-д нөхцөлтэй, actual desktop full E2E NOT RUN |
| Static batching/additional streams | HOLD |
| LOD | Static visibility preview; runtime switching батлагдаагүй |

Weapon (shoot/reload), character, animal, object, environment бүрийн mesh/material/rig/source Action бүрэн inventory байхгүй. Нэрээр action зохиохгүй; source controller, clip path/hash, bone owner-оор per-ID батлах.

<a id="6-material"></a>
## 6. Material, texture, effects

### 6.1 Texture payload-ийн түүхэн sweep

[Historical creator-library-audit L48–64](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/docs/creator-library-audit.md#L48-L64), [Handoff L28](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L28).

512 admitted Texture2D record: 506 nonempty decode, 6 empty (5 RGBA32 + 1 Alpha8; 0×0, 0 bytes, no stream). Өмнөх 5,011 model rows-ийн recorded dependencies-д эдгээр зургаан ID байхгүй. Энэ нь scene-excluded asset эсвэл бүх тоглоомын хэрэглээнд огт ашиглагддаггүй гэдгийг батлахгүй. Хуучин sweep: 310 archive stream path, 140 bare, 62 stream-гүй; 732 material saved tables-д duplicate property илрээгүй гэж тайлагнасан.

### 6.2 Материалын бодит жишээ (REPORTED)

[Handoff L90](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L90).

| Asset | Geometry FBX variant | Textured prefab / draft |
|---|---|---|
| Corn | READY, source зураггүй | PREVIEW, 2 source textures |
| Pumpkin | READY, source зураггүй | PREVIEW, 2 source textures |
| Tomato | READY, source зураггүй | PREVIEW, 2 source textures |
| Building Ledge | Original HOLD | `_SecondTex` packed, disconnected; UV2 байхгүй |

Долоон файл reopen + clean Collection Append давсан гэж тайлагнасан. Ургамлын prefab-д 2048² Base Color + Emission, UV0, bilinear, repeat U/V/W, 1 mip. FBX зураггүй байх нь source-ийн ялгаатай хувилбарын нотолгоо; texture байхгүй бүх asset-ийг эвдэрсэн гэж үзэхгүй. Unity camera/light/color matched render reference байхгүй тул 7/7 portability-г 7/7 visual parity гэж тооцохгүй.

### 6.3 Historical material hotspots — current defect count биш

[Creator audit L54–64](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/docs/creator-library-audit.md#L54-L64), baseline `2b82ac7`.

| Хуучин тоо | Нөлөө |
|---|---|
| 1,539 WzCoreWar review roots | Base/tint/conditional emission; pass/keywords/alpha proof дутуу |
| 275 unmapped-slot roots | 271-д дор хаяж 1 image retained гэж мэдээлсэн |
| 117 `_SecondTex` across shaders | Terrain blend, UV requirement; 108 нь WzTerrain |
| 64 `_SpecCubeTex` mismatch | Texture2D expected, Cubemap actual байсан; сүүлийн code typed retention байгаа ч reflection parity батлагдаагүй |
| 412 heuristic material fallback | Saved property mapping нь compiled shader behavior-ийн бүрэн нотолгоо биш |
| 723 HOLD, 2,308 Unsorted | Historical index; 811 current frozen HOLD-тай нийлүүлэхгүй |

Өмнөх audit-д дурдсан 1,531 plain FBX / textured prefab нь хуучин snapshot. Handoff L30-д **1,511 FBX, 1,617 mesh-set relationship** гэж шинэ хэмжилт мэдээлсэн. Ижил mesh set нь ижил material/rig/action/semantic asset гэсэн баталгаа биш.

### 6.4 Code capability

[materials.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/materials.py), [shader_passes.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/shader_passes.py), [shader_culling.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/shader_culling.py), [textures.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/textures.py), [texture_precision.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/texture_precision.py).

Base color, tint, PBR metallic/roughness, emission, normal, alpha cutout, surface layer, vertex color, culling, sampler зэрэгт дэмжигдсэн тодорхой rule байна; бүх shader-д universal parity байхгүй. RGB48, RGBA64, RGBAHalf, RGBAFloat precision path байна. **R16-ийн current full end-to-end support-ийг энэ аудит батлаагүй**; historical R16 fixture HOLD байсан. Өмнөх summary-д “R16 implemented” гэж ерөнхийлснийг release баталгаа гэж ашиглахгүй.

[effects.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/effects.py) simple constant-width/color local-space LineRenderer-ийн хязгаарлагдмал adapter; particle simulation болон TrailRenderer history шаардсан тохиолдолд HOLD. [compare_effect_reference.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/scripts/compare_effect_reference.py) comparator байгаа нь бодит Unity reference capture бүрэн гэсэн үг биш.

**Acceptance:** exact texture ID/type/stream bytes, material per-submesh, source UV/sampler/channel, authored shader pass/hash, matched Unity vs Blender reference, negative controls (wrong node, muted output, wrong UV/texture, wrong class). Source UV/color байхгүй бол зохиохгүй. Runtime parity шаардлагатай ч reference байхгүй бол PREVIEW/HOLD.

<a id="7-workflow"></a>
## 7. Cache, performance, creator workflow

### 7.1 Performance — reported measurements only

[Handoff L35–41, L93](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L35-L41), [L93](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/HANDOFF.md#L93).

| Workload | Cold | Warm | Тайлбар |
|---|---:|---:|---|
| 5,011 source roots index | 260.01 s | 5.32 s | ~48.87×; index reuse |
| 6 plant variants | 83.66 s | 0.81 s median (10 runs) | Cold extraction 72.86 s, Blender 8.50 s |
| 2 selected drafts, 77 classified inputs | 66.86 s total; first usable 65.84 s | 0.773 s median (0.737–1.118) | ~86.49× total/median; same verified library reuse |

Warm reuse нь fresh conversion speed биш. Өмнөх cold/warm хэмжилт өөр workload/орчинд хийгдсэн. 5,011 asset-ийн нийт хугацаа, throughput, peak RAM, CPU/GPU utilization, desktop responsiveness-ийг таахгүй.

`source_fingerprint` бүх classified relative file bytes болон toolchain/revision context-г хэшлэж, hash хийх үеийн inode/size/mtime/ctime өөрчлөлтийг шалгана. `unchanged_source` discovery-г дахин шалгана. Same-size/mtime texture change, new namesake, corrupt output, rebuild regression Handoff-д дурдсан. Per-asset dependency cache нь closure бүрэн батлагдах хүртэл release-д нэвтрэх ёсгүй. A04/A05 schema/source race-г эхэлж засах.

### 7.2 Creator UI (A12/A13)

[GUI discovery/selection L273–341](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/gui.py#L273-L341), [execution L389–525](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/gui.py#L389-L525), [worker L1480–1545](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/blender_worker.py#L1480-L1545).

- Stable native IDs, multiple selection, exact selected rebuild, batched row rendering, error evidence, Blender autoexec disabled open байна. Mock Tk test мэдээлэгдсэн; desktop display socket blocked.
- Source path өөрчлөгдөхөд GUI дахин хайхыг шаарддаг. Ижил path дээр source bytes солигдсон тохиолдолд GUI selection нь өөрөө digest-аар pin хийгээгүй. Production pipeline source fingerprint байгаа ч selection intent-ийн immutable binding гэж үзэхгүй.
- GUI conversion нь daemon thread-ээр эхэлдэг. Батлагдсан cancel/resume/checkpoint workflow байхгүй; GUI хаах үеийн child cleanup integration NOT RUN.
- `lib.asset_mark()` нь PREVIEW болон READY аль алинд үйлчилнэ. Preview catalog/path ялгаатай. Run root-ийг бүхэлд нь library болгосон үед PREVIEW үзэгдэх боломжтой. Энэ нь зориудын creator preview feature байж болох тул defect биш, production-only library шаардлагатай бол policy gap. Desktop Asset Browser E2E NOT RUN.

**Санал болгож буй production layout (одоогийн filesystem-ийн баталгаа биш):**

```text
library/
  READY/       # production-only Asset Library root
  PREVIEW/     # тусдаа creator review library
  HOLD/        # original evidence and diagnostics, no invented blend
  evidence/    # per-ID provenance + QA + hashes
```

Нэг asset = нэг `.blend`; packed textures; verified source Actions; category override зөвхөн exact ID-аар; existing source/production output-ийг overwrite хийхгүй.

### 7.3 Learning (A14)

[skills.json](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/skills.json), [learning.py L99–161](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/learning.py#L99-L161), [pipeline.py L335–438](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/pipeline.py#L335-L438).

Хоёр recipe: `pack-images-v1` (baseline) болон `pack-all-v1` (qualification шаарддаг). Ranking = PASS − FAIL, fingerprint/toolchain/revision context; Blender compile pass нь publication-оос өмнө бүртгэгдэнэ. Эцсийн publication болон creator review тусдаа хадгалагдана, ranking-г өөрчлөхгүй. `creator-review` нь run/asset/SHA тааруулах, accept/reject бүртгэх; PREVIEW-г READY болгохгүй. Шинэ rig/shader/animation recipe автоматаар сурч executable code үүсгэх AI систем биш. Энэ нь deterministic experience-based packing selection.

<a id="8-release"></a>
## 8. Security, publication, CI

| Шалгалт | Нотолгоо / төлөв |
|---|---|
| Worker isolation | CODE: Bubblewrap `--unshare-all`, `--clearenv`, source `--ro-bind`, staging writable, `--die-with-parent`; main CI step PASS |
| Timeout (A11) | CODE: `proc.wait(timeout=timeout)` → kill process group, return 124 on timeout. Activity-based idle timeout байхгүй. Exit 137-ийн шалтгаан тусдаа UNKNOWN |
| Blender autoexec | CODE: background `--disable-autoexec`; reopen `use_scripts=False`; GUI open disable autoexec |
| Unitypackage | CODE: max member 512 MiB, archive payload 4 GiB, buffered text 128 MiB, 200,000 headers, metadata bounds, sparse reject, GUID/duplicate validation |
| Native UnityFS bounds | EXACT-PROBE gap A03 |
| Source write safety | CODE: `validate_destinations` source/output/db overlap, DB hardlink alias guard; immutable snapshot дутуу A05 |
| Publication | CODE: verify both private copies, atomic no-replace publish pair, SHA match, rollback installed pair on exception, final library rename; full source integrity gate A05 дутуу |
| Worker QA contract | CODE: required checks, ID/catalog/provenance, hashes validated; historical partial check acceptance хуучин кодод байсан |
| Receipt integrity | CODE: A06/A07; full independent artifact attestation дутуу |
| Dependency pin | TREE/CODE: `pyproject.toml` UnityPy 1.25.4, PyYAML 6.0.3, pytest 9.0.2, Ruff 0.17.4 pin; Pillow >=10; lockfile tree-д алга |
| Tool setup | CODE: external tool archive SHA-256 pins болон .NET installer commit/digest pin; transitive installed runtime bytes independent review NOT RUN |
| CI | CI/CODE: main workflow active; Creator push trigger байхгүй |
| Branch protection | TREE/API: main `protected=false`, required status checks off; ruleset/organization policy бүрэн аудитлаагүй |

Эх код: [isolation.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/isolation.py), [pipeline.py L118–331](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/pipeline.py#L118-L331), [L649–704](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/pipeline.py#L649-L704), [unitypackage.py](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unitypackage.py), [pyproject.toml](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/pyproject.toml), [bin/setup](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/bin/setup).

### A15 — Creator branch CI trigger

[tests.yml L1–83](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/.github/workflows/tests.yml#L1-L83):

```yaml
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  workflow_dispatch:
```

Main push-д auto CI; main руу чиглэсэн PR-д CI; Creator branch-д дан push хийхэд auto CI trigger байхгүй. Manual workflow байгаа ч pinned Creator commit-д run олдоогүй. Workflow permissions `contents: read`, checkout pinned action, official Blender archive SHA, production sandbox check, Ruff, pytest. Repository query үед total workflow runs 27, artifacts 0. `pytest -ra` log байгаа боловч JUnit/artifact upload step байхгүй. CI нь generated fixtures; бүх private Source library conversion proof биш.

**Acceptance:** candidate commit CI, production Bubblewrap, exact dependencies, CI logs/JUnit, test ID manifest, toolchain fingerprint, independent artifacts hashes, release branch policy. Existing main-ийг энэ аудит өөрчлөхгүй.

<a id="9-history"></a>
## 9. Historical findings — дахин давхар нээлттэй defect гэж тооцохгүй

[Historical audit](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/docs/creator-library-audit.md) нь `2b82ac7` baseline дээрх 14 controlled variants per mode, 19 emitted files per runtime, 4.3.2 vs 5.3.1 API, source texture sweep болон material verifier tamper controls-ийг баримтжуулсан.

| Хуучин finding | Одоогийн pinned code-ийн ажиглалт | Шинэ regression |
|---|---|---|
| Explicit relative resource namesake | [unity.py L445–489](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L445-L489) exact loose path, archive stream alias/range guard байна. A01 нь **external object** lookup-ийн өөр зам. | Full UnityPy run NOT RUN |
| Duplicate native material property | [unity.py L140–148](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unity.py#L140-L148) `property_map` duplicate дээр HOLD | NOT RUN |
| RGBA32 malformed declared length | [textures.py L25–68](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/textures.py#L25-L68) fixed pixel/block formats-д exact byte layout check | NOT RUN |
| Nonempty partial worker QA list accepted | [pipeline.py L263–331](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/pipeline.py#L263-L331) required check set + artifact hash contract. [Tests](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/tests/test_publication_requirements.py) | NOT RUN |
| Unknown package filterMode | [unitypackage.py L274–312](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/gametoblend/unitypackage.py#L274-L312) unsupported filter rejection байна | NOT RUN |
| Muted image/active empty output validator gap | Historical tamper fixture-д PASS гэж мэдээлсэн; current full material verifier mutation suite бие даан ажиллуулаагүй | Current status UNKNOWN |
| R16 decoder failure | Historical fixture HOLD; current precision support full E2E батлагдаагүй | UNKNOWN |

Historical 4.3.2 failures нь OpenImageDenoise/API/engine naming зэрэг environment/version limit-тэй холбоотой гэж тэр тайлан мэдээлсэн. 5.3.1 Python API нь official desktop executable compatibility биш. Historical render RGB control: original (20,160,230), muted image (188,188,188), empty active output (0,0,0); хуучин verifier accepted. Үүнийг current pinned commit дээр дахин гарсан гэж тайлагнахгүй.

<a id="10-matrix"></a>
## 10. Subsystem coverage matrix

`IMPLEMENTED` = code path байгаа; universal support эсвэл шинэ test PASS гэсэн үг биш. `PARTIAL` = дэмжигдсэн хэсэг ба ил тод хязгаарлалт. `BLOCKED` = тухайн production acceptance-д саад. `UNKNOWN` = нотолгоо хүрэлцээгүй.

| Subsystem | Audit verdict | Evidence |
|---|---|---|
| Source discovery, format classification | PARTIAL | analyzer.py, tree; full fresh index incomplete |
| Native UnityFS intake | GAP | A03 exact probe |
| UnityPy decode | PARTIAL / full run BLOCKED | A08 |
| Unitypackage editor adapter | IMPLEMENTED / partial formats | unitypackage.py |
| Serialized external identity | GAP | A01 |
| Resource stream identity | IMPLEMENTED guards | unity.py L445–489; fresh binary test NOT RUN |
| Source GUID/FileID/PathID lineage | PARTIAL | code, no complete source closure |
| Mesh, pivot, hierarchy | PARTIAL | worker QA; not all roots |
| UV/normals/tangents/colors | PARTIAL | per-feature guards and omissions |
| Rig/armature/bind/weights | BLOCKED for 3 drafts | A09; not all rigs failed |
| Blend shapes | PARTIAL | source delta and playback limitations |
| Legacy/packed Action | PARTIAL | animation.py, unity.py |
| Action ownership/NLA/FPS | PARTIAL | exact binding, retime implemented |
| Root motion/events/runtime controller | UNSUPPORTED cases | README, unity.py |
| Material slots/PBR/custom shaders | PARTIAL | materials.py, historical counts |
| Texture decode/precision/packing | PARTIAL | 506 reported; actual all-image fidelity unknown |
| Cubemap reflection/runtime parity | UNKNOWN / incomplete | historical type gap, typed retention |
| LOD, visibility, shadows | PARTIAL | static preview, ShadowsOnly HOLD |
| Particle/trail/line effects | PARTIAL | limited line adapter; simulation/history HOLD |
| Maps/scenes | BLOCKED | A10; manifest-level PASS only |
| Audio/media/font | PARTIAL / actual scope not rerun | adapters present; user scope audio skip |
| Category/variant/owner search | IMPLEMENTED / partial | library.py, category_overrides.py |
| Asset Browser, GUI | desktop NOT RUN | A12/A13 |
| Publication/receipt | GAP | A02/A05/A06/A07 |
| Cache | GAP | A04 plus existing byte checks |
| Learning | LIMITED | A14, 2 packing recipes |
| Isolation | IMPLEMENTED; Creator standard runtime NOT RUN | main CI, QA wrapper discrepancy |
| CI / dependency lock | GAP | A15/A16 |
| Source-wide performance | UNKNOWN | selected reported metrics only |
| Production READY library | NOT ACCEPTED | no complete per-ID fresh evidence |

<a id="11-plan"></a>
## 11. Засварын ажлын дараалал ба acceptance

Энэ бол аудитын үндсэн дээр санал болгосон priority. Бодит засвар хийгдээгүй. Хийх ажлыг source integrity → decoder → fidelity → production → release гэж дараалуулах нь буруу эхтэй asset олноор дахин хөрвүүлэхээс сэргийлнэ.

### P0 — Integrity and recovery

- [ ] A01 exact archive identity. Full serialized address and source evidence; namesake/missing/ambiguous controls; full Source edge audit.
- [ ] A02 duplicate original/draft IDs. Fail-closed source index schema.
- [ ] A03 UnityFS input bounds + decoder memory budget; valid fixtures and real inputs.
- [ ] A04 strict cache manifest validation; status-specific artifacts, QA, trust provenance.
- [ ] A05/A06 immutable source snapshot and pre-publication integrity gate; source/index/commit/toolchain linked.
- [ ] A07 verified receipt merge; trusted revision, actual files, fresh/reused flag; legacy evidence separate.
- [ ] A08 exit 137 forensic evidence: actual signal, cgroup memory.events/peak RSS/limit, worker phase; bounded lazy graph and restartable index.
- [ ] A15 Creator commit independent production-sandbox CI. Keep main unchanged until authorized.

### P0 — Real asset conversion

- [ ] A09 three rig fixes: exact IDs, original transforms/weights, independent float64 LBS, all required Blender round trips, no tolerance downgrade.
- [ ] Fresh complete source index (all relevant 74 native + 3 resource as pinned classified scope), compare previous ID lists and source digest. If count changes, explain each ID rather than forcing 5,011.
- [ ] Rebuild all eligible 535 prior draft IDs with `--rebuild` against new verified index, or record exact reason when eligible set changes. Preserve 535 original HOLD evidence as applicable.
- [ ] Convert all eligible SOURCE_PASS roots (previously 4,200) and produce per-ID READY/PREVIEW/HOLD outcomes. Do not assume all become READY.
- [ ] Resolve 811 original HOLD per exact ID/reason; unsupported source can remain explicitly HOLD, never fabricate content.

### P1 — Fidelity and creator experience

- [ ] A10 48 scene full typed dependency closure; 20 unlisted CAB declaration triage; map-specific editable Blender validation.
- [ ] A17 geometry, UV, normals, tangent, skin, blend shape and all source Actions; weapon shoot/reload ownership, animal and character animation, animation timing and root motion limitations.
- [ ] WzCoreWar, terrain, emission, alpha, normal, AO, Cubemap, light/LOD, particle/trail runtime parity only where matched reference exists.
- [ ] Category inventory: character, animal, weapon, object, map/environment; stable root ID, mesh, packed textures, material/color, rig, verified Action list, status and `.blend` hash.
- [ ] A12 READY/PREVIEW separate library roots if production-only view required; actual Asset Browser desktop reopen/Append QA.
- [ ] A13 GUI selection digest, progress, cancel, resume; desktop E2E.
- [ ] A11 activity-based idle timeout with explicit hard safety budget if needed, heartbeat, process group cleanup, durable checkpoint.

### P2 — Reliability and release evidence

- [ ] A14 learning recipe qualification and publication outcomes separated; ranking policy changed only with evidence, no generated executable code.
- [ ] A16 reproducible dependencies and toolchain; lock/verify dependency bytes, CI artifact retention, branch protection policy.
- [ ] Full cold/warm, first usable artifact, peak RSS, disk and throughput benchmarks. No extrapolation from 2/6 samples.
- [ ] Complete JUnit/test IDs, source/manifest/artifact hashes, failure logs, run IDs and independent release report. Main merge/deploy only when authorized.

### Release gates (all must be explicit)

| Gate | Acceptance condition |
|---|---|
| G1 Source | Pinned snapshot bytes, exact dependency identity, no silent namesake |
| G2 Index | Complete unique IDs, no unexplained omissions, classified source digest |
| G3 Build | One asset = one `.blend`, required source mesh/material/rig/Action, packed textures, no invented source |
| G4 QA | Independent source comparisons, mandatory checks, save/reopen/Append, negative controls |
| G5 Publication | Per-status schema, trusted commit/toolchain/source, verified bytes before publish, READY-only release selection |
| G6 Regression | Candidate commit tests in production-equivalent isolation and real Source per-ID checks |
| G7 Scope | Every intended asset accounted for. Any remaining PREVIEW/HOLD explicitly listed and not described as READY |

<a id="12-evidence"></a>
## 12. Давтах арга, raw evidence, хязгаарлалт

### 12.1 Нотолгооны хамрах хүрээ

Нийт 17 хиймэл шалгалтын дүнг асуудал тус бүрд нэгтгэсэн. Raw probe оролт, гүйцэтгэх скрипт, хувийн эхийн хуулбар, нотолгооны архивыг энэ нийтийн хувилбарт оруулаагүй. Батлагдсан үр дүн, эх кодын ажиглалт, дахин ажиллуулаагүй хэсгийг тусад нь хадгалсан.

### 12.4 Production QA commands (ажиллуулаагүй, давтах заавар)

Пинтэй checkout, зөвшөөрөлтэй Source snapshot, тохирох Blender binary, Bubblewrap-тай орчинд ажиллуулна. QA output-ийг Source-оос тусад нь байлгах. Доорх command нь шинэ run эхлүүлэх заавар; тайлангийн явцад run хийгээгүй. Repo-ийн [next-agent-prompt](https://github.com/yesunbileg/GameToBlend/blob/a9e2acf4fdddbe72082b4398a2b0b67591128605/docs/next-agent-prompt.md#L82-L119)-оос exact commands/limits-ийг нягтална.

```bash
git rev-parse HEAD
./bin/setup
./bin/gametoblend tools
.venv/bin/ruff check gametoblend tests scripts
.venv/bin/python -m pytest -ra --junitxml=creator-regression.xml
```

Fresh index болон per-shard receipt-г батлагдсан source snapshot digest-тэй run хийх. `--rebuild` шаардлагатай үед заавал өгнө; trusted digest-ийг хоосон орлуулагч эсвэл таамгаар бөглөхгүй. `scripts.verify_static_previews` болон `scripts.merge_static_preview_receipts`-ийн одоогийн schema gap A02/A06/A07-ийг release acceptance-ээс өмнө засварлах.

### 12.5 Scope / blockers / final verdict

| Шалгалт | Эцсийн төлөв |
|---|---|
| Pinned repository inventory | 195 файлын tree бүрэн; бүх файлын line-by-line audit биш |
| Pinned Source tree inventory | 293 файлын tree бүрэн; binary bytes татаж decode хийгээгүй |
| Central + 64 sidecar manifests | 64/64 match; 256 declared edges; missing/cycles 0 |
| Main CI | 679/679 PASS (actual log) |
| Creator CI | NOT RUN |
| Independent synthetic cases | 17 executed; 4 finding families A01–A04 |
| Full Blender regression | NOT RUN by this auditor |
| Full real Source decode / conversion | NOT RUN by this auditor |
| 535 fresh rebuild | NOT COMPLETED according to handoff |
| 4,200 eligible roots READY | UNKNOWN |
| 48 scenes export | BLOCKED, 0/48 admitted according to handoff |
| 3 rig drafts | HOLD according to handoff |
| Git writes, merge, deploy | 0 |

**Хязгаарлалт:** Өмнөх аудитын OWN орчинд Git clone DNS, Blender/UnityPy availability саадтай гэж бүртгэсэн. UD fallback дуудлага HTTP 429 буцаасан. Эдгээрийг энэ тайлангийн үеэр шинээр full environment setup хийж засварлаагүй. Production Blender, UnityPy, Source binary, 8 legacy receipts-ийн actual files, frozen full index JSON болон өмнөх 530 ID baseline-г бие даан дахин боловсруулаагүй. CI/manifest tool results, pinned source code болон repository QA reports-ийг тус тусын нотолгооны түвшинд ашигласан. No guesses: тодорхойгүй үзүүлэлтийг UNKNOWN/NOT RUN гэж үлдээсэн.

**Шийдвэр: NO-GO.** Manifest бүрэн, main CI ногоон, code-д олон хамгаалалт байгаа нь батлагдсан. Гэхдээ Creator commit-ийн CI, source identity/provenance, cache schema, full index, гурван rig, 535 fresh rebuild, 4,200 эхийн бодит conversion, 48 scene closure болон production library completeness-ийн баталгаа хүрэлцээгүй. Эдгээрийг хаах хүртэл бүх asset READY, бүх rig PASS, бүх map converted эсвэл production release complete гэж тайлагнахгүй.