# GDATB · Нэгтгэлийн тайлан

**185 PREVIEW, 0 READY.** 179 объект, 4 засвартай дүр, 2 хэсэгчилсэн газрын зураг.
Хоёр дахь Blender шалгалт 185/185. Тусдаа гарц бүрийн нотолгоог доор өглөө. Энэ нь бүтэн тоглоомын хуулбар, runtime симуляци,
эсвэл үйлдвэрлэлд шууд хэрэглэх READY сан биш. Дэмжигдээгүй зүйлийг нэрээр
орлуулахгүй, өнгө эсвэл хөдөлгөөн зохиохгүй. Git-д эх тоглоом, texture,
`.blend`, хэрэглэгчийн замтай лог оруулаагүй.

**Суурь.** GDATB `03a6f65f5ee817aea93f20bd7d0757f27dce3f71`, түүний parent
`5849fb8ef615dd7e264a3dfab99ebbfb8388885e`. Нэгтгэсэн кодын хэмжилт:
`24e5f0b02722fa47eaf4ad780a97a9dc66b74809`,
tree `544086e61321ab5dd874a894f7a260e80c6b7187`. Тайлан нь хэмжсэн кодын дараах
баримт. Local branch `gdatb/integration`; энэ туршилтаар `main` болон remote
өөрчлөгдөөгүй.

| Ажил | Нэгтгэсэн эх commit |
| --- | --- |
| 6 · [DOTS v1 гэрээ](dots-v1.md) | `32d90b1efedafe7f2900c0b2207a4cf875c71609` |
| 6 · [Сүлжээгүй census](static-worker.md) | `3e6bb5b5098f3f99929952d49fc9b6bda133dc1f` |
| 1 · [Texture](texture-engine.md) | `15168d5494fa4ba1a40a594c4a55f1169175f7d8` |
| 2 · [Material, UV](dots-materials.md) | `63c0e790d276a9e2115405daea6619eaf48c1e8f` |
| 3 · [Batch, cache](../examples/auto_export/MEASUREMENTS.md) | `015af8841627ca0595d0d382973d01300f9fc916` |
| 4 · [Rig, Action](rig-source.md) | `3a8a031cb50180fad7429d6509ca2103fb1c85d6` |
| 5 · [Scene, map](dots-scene-coverage.md) | `4ad315f5e3df5a09ce63204a8da05b172d2fa193` |
| 6 · [Creator Library](creator-library.md), V2 QA | `9330cd5`, `baa73a2`, `24e5f0b` |

Дүрийн нэмэлт баримт: `939d6c7021fead682c9afe20a77b8ce115e6437b` (зөвхөн заавар).

Эхний таван чиглэлийн кодыг 1 → 2 → 3 → 4 → 5 дарааллаар нэгтгэж, дараагийн
нарийвчилсан засвар бүр дээр мөн суурьтай харьцуулсан. Тусдаа worktree,
нэг удаад ганц хүнд процессын багц ашиглав. Эхний 6-р агентын гэрээ нь
бусад таван branch-ийн нийтлэг өвөг мөн.

## Эх өгөгдөл ба хамрах хүрээ

- [Source](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0)
  хувилбарын [жагсаалтад](baseline.json) заасан **77/77** файлыг хэмжээ,
  SHA-256-аар тулгасан. Build ID
  `938c808469fde00f4878eb4b2991f88e82dbda0ff7b39c8f95810a6fa1694549`.
- 50 сериалчилсан scene-ээс 48 нь renderer байрлалтай. `level0` болон
  `level1` тус бүр 0 байрлалтай. 117,268 renderer owner, 141,080 ancestor
  Transform. Mesh байхгүй 6, material байхгүй 2 холбоос илэрсэн.
- Объектын **all профайл** гэдэг нь хянасан хоёр бүлэг: бүх scene-ийн
  WzDiffuse болон TrainStation-ийн тохирох хоёр texture-тэй WzCoreWar.
  Энэ нь бүх тоглоом гэсэн үг биш. 144 + 577 = 721 байрлал, 179 хувилбар,
  178 ялгаатай mesh. Дахин ашигласан 542 холбоосыг шинэ файл гэж тооцоогүй.
  Үлдсэн 116,547 байрлал энэ замаар HOLD. Өргөтгөсөн шинжилгээний 33,472
  боломжит байрлал, 1,232 хувилбар нь **зөвхөн metadata**, энэ гарц биш.
- Нэмэлт map, дүрийн тайланг импортлохгүй бол анхдагч зам зөвхөн объектын
  файлууд гаргана. Нэг байрлал дүрсний дотор дахин орсон байж болох тул
  map-уудын тоог 721 дээр нэмж нийт coverage болгохгүй.

### Нэгтгэсэн сан

Эцсийн бие даасан тооллого: **185 ялгаатай SHA-256-тай .blend**, үүнд
179 Props, 4 Characters, 2 Maps. Аль нь ч READY биш. Нийт 378 файл
209,176,721 байт; зөвхөн `.blend` 153,581,840 байт. Private cache-аас
211,577,305 байтыг нэмэлтээр хэмжсэн; хүргэх хавтаст оруулаагүй.
Дараах нь **SQLite-д шууд холбогдсон ялгаатай компонент** бүрийг
нэг удаа тоолсон дүн. Дан зураг болгон тайлсан texture эсвэл бүх actor-тай
холбогдсон байж болох clip-ийн тоотой нийлүүлэхгүй.

| Эхийн төрөл | Индекс | Компонент | Хувь | READY |
| --- | ---: | ---: | ---: | ---: |
| Mesh | 4,703 | 188 | 3.9974% | 0 |
| Material | 953 | 13 | 1.3641% | 0 |
| Texture | 674 | 11 | 1.6320% | 0 |
| Action | 2,538 | 2 | 0.0788% | 0 |
| Rig / Avatar | 555 | 0¹ | 0% | 0 |
| Shader | 383 | 0² | 0% | 0 |
| Model | 2,661 | 0 | 0% | 0 |
| Prefab | 2,655 | 0 | 0% | 0 |
| Controller | 609 | 0 | 0% | 0 |
| Audio | 465 | 0 | 0% | 0 |
| Cubemap | 21 | 0 | 0% | 0 |
| Bank | 5 | 0 | 0% | 0 |
| Built-in mesh | 13 | 0 | 0% | 0 |
| Built-in shader | 40 | 0 | 0% | 0 |
| **Нийт** | **16,275** | **214** | **1.3149%** | **0** |

¹ Avatar ID шууд SQL мөр биш; native descriptor hash-аар 4/555 нь тусдаа
нотлогдсон. ² Хоёр static shader-ийн холбоосыг хадгалсан боловч shader-ийг
бүтнээр хөрвүүлсэн гэж тооцоогүй. 13 material компонент нь actor-ын
холбоосыг багтаасан; доорх 13 metadata profile-тай адил олонлог биш.

**Өнгө:** 179 объектоос 167-д chromatic sample илэрсэн. 12-т нь
холбогдсон packed texture байгаа боловч шалгасан UV төвүүд бүгд саарал
ангилалд орсон. Тэдний яг ID нь `Reports/color.json → neutral_only`.
Бүх 72,194 UV төвийн 67,103 нь өнгөт, 241 emission утга тэгээс их.
Дээд linear RGB зөрүү 5.686e-6, emission 1.629e-6. Үүнийг дэлгэц дээрх
бүх pixel, бүх viewing angle-ийн нотолгоо гэж үзэхгүй.

**HOLD:** статик маршрут дээр 51,546 дэмжээгүй component,
32,751 TrainStation-аас гаднах давхар texture-ийн profile,
23,212 class 28 яг нэг байх шаардлага хангаагүй,
2,913 shader эсвэл tint дутуу, 2,399 идэвхгүй,
1,823 class 33 тоо нийцээгүй, 973 хүлээгээгүй холбоос,
889 typed asset, 23 disabled/batched, 16 class 21 ба 2 class 23
тоо нийцээгүй. Нийлбэр нь 116,547. Тусдаа 179 ажлын мөрөнд
179 PREVIEW, 0 FAILED, 0 HOLD, 0 NOT_RUN_BUDGET. Энэ хоёр
түвшний тоог нийлүүлж болохгүй.

**Баталгааны мөр:** `Reports/summary.json` SHA-256
`4f659a1a1224e492bdc64b5a3c4750ad3c2b31873f48eabbc95094b33198b942`;
`library.db` SHA-256
`7f79f87e02e06a1520c77a90c0f7523534067b66e2ea58b936c0d3bf5d742e2d`.
Хугацаа, run ID, Blender-ийн бичлэгийн metadata өөрчлөгдөх тул дахин
ажиллуулахад яг ижил файл hash шаардахгүй. Тухайн run-ийн өөрийн
бүртгэл, эх ID, QA үр дүнг тулгана.

## Юуг тусад нь нотолсон бэ?

**Texture.** 674-өөс 219 inline, 450 streamed, 5 хоосон. Decoder-ийн туршилтад
баталсан Crunch block-гүй 661, нэмсэн үед 669 (557 PNG, 112 EXR) гарсан.
8 Crunch файлын 22 mip болон DDS-ийн 346 эх payload таарсан. BC7, BC6H,
RGBAHalf нийлсэн 1,017,450,752 texel-ийг тусдаа decode-той харьцуулсан.
Энэ нь 669 texture бүгд эцсийн санд орсон гэсэн үг биш. DXT1/DXT5 дээр
зарим DDS өнгөний зөрүүтэй, RGBAHalf DDS нэг жишээнд нээгдээгүй. Иймээс
идэвхтэй материалд PNG/EXR, эх payload-ийг тусдаа хадгалах зам хэвээр.

**Material.** 953-аас хянасан 13 metadata profile (9 diffuse, 1 forward,
1 NoFog, 2 AO), 940 HOLD. 16 олон-slot renderer-ээс бүх slot нь зэрэг
батлагдсан бодит жишээ гараагүй. Хяналтын хоёр slot-той хиймэл жишээг
бодит тоглоомын экспортод тооцоогүй. AO-ийн гурван хүнд mesh-ийг UV
нарийвчлалын зөрүүнээс болж нэмээгүй. Шалгуурыг сулруулаагүй.
NoFog болон AO нь тусдаа `static-slots` зам; ердийн batch-д автоматаар орохгүй.

**Map.** Fixed LOD 0, хянасан 179 packet-тай хоёр хэсэгчилсэн зураглал.
TrainStation 372/1,762 байрлал (1,379 HOLD, 11 оролдсонгүй), 117 mesh,
630 pivot, 2 packed image. FiveAvenue 238/6,456 (6,086 HOLD, 132 оролдсонгүй),
38 mesh, 39 variant, 355 pivot, 3 packed image. Нэг mesh-ийн хоёр material
override-ийг OBJECT slot-оор ялгасан. Нэг файлд харгалзах дээд world-position
зөрүү 5.900e-6 ба 1.015e-5. Гэрэл, script, runtime LOD, бүрэн тоглоомын
түвшний баталгаа биш.

**Дүр ба хөдөлгөөн.** Дөрвөн actor-ын эх descriptor-ийг canonical JSON
SHA-256-аар rig receipt-тэй тус тус тулгасан. 555-аас 4 ялгаатай Avatar,
2,538-аас 2 ялгаатай эх take ашигласан. Нэг take-ийг өөр өөр дүр дээр
хэрэглэснийг шинэ clip гэж давхар тоолоогүй. Avatar нь descriptor-ийн hash-аар
холбогдсон тул SQLite-ийн шууд mesh, material, texture, take жагсаалтад тусдаа
rig ID болон харагдахгүй. 86 bind, 20,230 skin record, 14 morph.
Шинээр нээх болон тусад нь Append хийхэд **тус бүр** 283 хугацааны цэг,
77,498 scalar, 1,613,579 оройн байрлал. Хамгийн их world алдаа 6.936e-6.

- Өмнөх `rig-local-1` багцыг хэрэглэхгүй. `901e89022517…` SHA-тай Ruby
  дээр гурван хэсгийн 458 гурвалжинд `_StandaloneColor` алгассан,
  Cycles-ийн ар талын хяналт 10/10 дээр бүтэлгүйтсэн. Өөр ижил нэртэй
  файлын тухай энэхүү SHA-гаар дүгнээгүй.
- `rig-local-2` Ruby `634aa12783d8…`: тэр гурван хэсгийн дээд алдаа
  0.36892542-оос 1.457e-7 буюу түүнээс бага болсон. Бүх 10 surface-ийн
  ар тал тунгалаг. Тусдаа Cycles CPU шалгалт 11,980 үндсэн ба 4,356
  emission цэгийг хамарсан. Worm-ийн зургаан UV1 цэгт raster ба яг
  геометрийн төвийн зөрүү 2.9031e-5 хүрсэн; хэмжсэн UV-аар 3.797e-7,
  тусдаа тогтмол UV хяналт тэнцсэн. Энийг бүх raster яг таарсан гэж үзэхгүй.
  Бодит гэрэлтүүлэг, Animator transition, callback, бүтэн controller биш.

## Шалгалт

Linux x86-64, Rust 1.100.1, Python 3.12, Blender 5.3.1 `6dba84d904e6`.
Native release executable SHA-256
`bfcbf7674699d48a4d73391e295f2029d814afa21cf2315f7563b5bb01a34671`.
Өмнөх 5.3.0 хязгаарлагдмал шалгалтын тоог 5.3.1-ийн дүнтэй хольсонгүй.

| Шалгалт | PASS | FAIL | ERROR | SKIP / ignored |
| --- | ---: | ---: | ---: | ---: |
| Rust, суурь 03a6f65 | 259 | 2 | 0 | 4 |
| Rust, нэгтгэсэн workspace | 295 | 2 | 0 | 8 |
| Дээрх 8 ignored тестийг release build дээр эхтэй нь тусад нь ажиллуулсан | 8 | 0 | 0 | 0 |
| Python үндсэн тест, бодит Block6-тай | 146 | 0 | 0 | 0 |
| Python auto_export | 78 | 0 | 0 | 0 |
| Blender material шалгалтын бүлэг | 3 | 0 | 0 | 0 |
| Нийтэлсний дараа шинэ процессоор Blender шалгасан файл | 185 | 0 | 0 | 0 |

Эдгээр нь өөр өөр нэгж тул мөрүүдийг нэмээд нийт тест гэж тоолохгүй.
Суурь ба нэгтгэсэн кодын ижил хоёр алдаа: `capture_directory_is_private`,
`unattended_and_file_only`, `crates/gda-runtime/tests/runtime.rs:84,118`.
Уг crate өөрчлөгдөөгүй. Орчны `strace` нь тусдаа энгийн хяналт дээр ч
`PTRACE_TRACEME: Operation not permitted` өгсөн. Иймээс **бүх Rust тест ногоон биш**.
Хязгаарлалтыг алгасаагүй. Анхны 1–5 нэгтгэлийн дараах PASS/FAIL/ignored:
277/2/5 → 283/2/6 → 283/2/6 → 291/2/8 → 294/2/8. Нэмэлт засваруудыг
дараалан шалгаж, эцсийн дүн 295/2/8 болсон.

- 8 тусдаа тест нь BC7, texture-ийн эх муж ба DDS, scene сонголт, slot-ын
  жишээ, бүх Avatar/clip-ийн бүртгэл, дөрвөн rig + хоёр take, backend ID,
  skin дараалал ба гарал үүслийг хамарсан.
- Blender 5.3.1 дээр үндсэн material round trip, буруу dual-map хяналт,
  typed slots гэсэн гурван багц тэнцсэн. Граф, өнгө, hash, байхгүй tint,
  material binding, илүү эрхтэй статус, буруу build, засварласан сан, symlink
  шалгалтыг оруулсан. Хуучин хоёр test fixture-д color space ба хэмжээ
  дутсан байсныг зассан; production шалгуурыг тэдгээрт тааруулж сулруулаагүй.
- SQLite integrity, foreign key, ялгаатай variant, байршил, dependency,
  receipt, файлын SHA-256 болон хуулбарын 378 файлыг тулгасан. Нийтэлсэн
  санг дахин шалгахад 185/185: scripts-off reopen, тусдаа Append, local
  засварлах боломж ба asset metadata шалгалт. Хайлтын `Packed --limit 10`
  нь 10 мөр буцаасан. Энэ нь интерактив GUI туршсан гэсэн үг биш.
- 03a6f65 суурьтай, remote-гүй тусдаа Git checkout-д өгсөн patch-ийг
  туршиж **104 файлын өөрчлөлт**, +18,062/−409 мөр, дээрх 24e5f0b-ийн
  tree яг таарсан. Ижил commit-ийн bundle-ийг импортлоод `git fsck --strict`
  тэнцсэн. Сэргээсэн кодоор хувийн хуулбарын `library-check` нь 185/185
  файл тэнцсэн (дахин hash тулгасан, гурав дахь Blender run биш).
- 5.3.1 дээр socket ашиглах эрхтэй холбоотой анхааруулга бүртгэгдсэн ч
  offline шалгалтууд бүх хүлээсэн PASS тэмдэгтэй, exit 0 гарсан.
  Энэ нь Local HTTP API эсвэл live game ажиллуулсан гэсэн үг биш.
- [Өмнөх Block6 жишээ](../examples/scene_pilot/README.md)-г мөн
  тусад нь дахин ажиллуулсан: scope 7/7, pinned Source, хуучин
  `50e40ab6…` шалгагдсан package, Blender 5.3.1. Шинээр нээх,
  Append, Cycles CPU өнгө ба ар талын шалгалт тэнцсэн. Хоёр замд
  4 renderer, 3 mesh, 10 Transform, 2,305 vertex, 1,276 triangle,
  5,346 UV утга, world-space зөрүү 2.687e-6-аас бага.
  Энэ нь дахин тоолсон нэмэлт map файл биш.

## Хурд ба нөөц

Нэгтгэсэн `all` run: нэг native индекс, 3 Blender worker, 179 шинэ объектын
ажил, 537 амжилттай Blender child. Worker багц 357.900 секунд, санд шалгасан
эхний файл 386.056 секунд, нийтлэл 523.323 секунд. 179/523.323 = 0.342 шинэ
объект/сек. Хэмжсэн worker RSS-ийн оргил 4,215,201,792 байт. 2 map, 4
дүрийг өмнө нь үүсгээд, энд шалгаж импортолсон. Эхнээс нь эдгээр 6-г дахин
хийх хугацаа болон нийтэлсний дараах хоёр дахь 185 файлын аудит энэ
523.323 секундэд ороогүй.

### Ижил хэмжээтэй 11 туршилт

Хоёрдогч хэмжилтэд 1 worker, нэг variant, үлдсэн 178 нь NOT_RUN_BUDGET.
Туршилт бүрт 77 эхийн шалгалт, нийт бүртгэл, нэг файлын баталгаа,
дахин нээх, Append, нийтэлсний дараах хоёр дахь шалгалт орсон.
Эхний удаа өмнөх cache байхгүй. Төхөөрөмжийн файл унших OS cache-ийг
хүчээр цэвэрлээгүй. Дараагийн арван удаа нэг нэг cache hit гарсан ч
шалгалтыг алгасаагүй. Хүнд ажлын ээлж хүлээсэн хугацааг оруулаагүй.

| Үзүүлэлт | Cold | Warm × 10 |
| --- | ---: | ---: |
| Эхний батлагдсан файл, сек | 107.313 | 40.677 median |
| Нийт, сек | 110.624 | 44.749 median |
| P95 нийт, сек | — | 50.565 |
| Файл/сек | 0.00904 | 0.02164 |
| Хэмжсэн worker RSS дээд, байт | 3,278,667,776 | 3,243,044,864 |
| Сан + тухайн batch дээд, байт | 118,106,789 | 118,106,401 |
| .blend, байт | 154,914 | 154,914 |

Warm хугацаа дарааллаараа: 43.288, 44.531, 44.967, 44.144, 44.006, 49.414, 49.967, 50.565, 47.432, 43.698 сек.
P95 нь nearest-rank буюу 10 сорьцын хувьд хамгийн их утга. Warm файл/сек
нь 10 файлыг нийлбэр секундэд хуваасан тоо. Диск нь логик файл хэмжээ,
файлын системийн block эсвэл байнгын түүхийн хэмжилт биш.
Ижил хүрээний SHA-256: `986626b189856743d4609c4641e0f9dc3906a9cc11ccf3ed34060cef46ca2ab9`.

Энэ нь **179 объектын warm хурд биш**. Өөр хэмжилт болох 4 бэлэн packet-ийн
[33 туршилтад](../examples/auto_export/MEASUREMENTS.md) 1/3/4 worker-ийн warm
median 8.550/3.129/3.030 сек, p95 8.940/3.411/3.951 сек. Дөрөв нь
median-аар арай түргэн ч p95 муудсан тул үндсэн тоо 3 хэвээр.

Давтахдаа `PRIVATE_SCRATCH` нь репо болон эхээс тусдаа хувийн хоосон хавтас байна.

```bash
python3 -B -m examples.creator_library.benchmark --source "$SOURCE_ROOT" \
  --binary "$CLI" --blender "$BLENDER" --scratch "$PRIVATE_SCRATCH" --workers 1 --jobs 1
```

## Дахин ажиллуулах

Source-д бичихгүй. Linux дээр Git-ийн энэ checkout-оос эхэлнэ. Blender 5.3.1,
Rust, Python 3.11+, Linux `prlimit`, `zstd` шаардлагатай. Дүрийн бие даасан
шалгалтад UnityPy 1.25.4, Pillow хэрэглэсэн. `SOURCE_ROOT` нь `mognol/`-ийн
эцэг хавтас; `LIBRARY` нь Source-оос тусдаа **шинэ** зам байна.

```bash
set -eu
umask 077
export BLENDER SOURCE_ROOT
cargo build --release --locked --offline -p gda-cli
CLI="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
export GDATB_TEST_SOURCE="$SOURCE_ROOT" GDATB_SCENE_BINARY="$CLI"
cargo test --workspace --locked --offline --all-targets --no-fail-fast -- --test-threads=1
cargo test --release --locked --offline -p gda-cli -- --ignored --test-threads=1
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s examples/auto_export -v
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 \
  --python-exit-code 91 --python tests/test_blender_material.py
```

Репогийн үндсэн dependency-г анх татах шаардлагатай бол Cargo-ийн
`--offline`-ийг зөвхөн тэр алхамд авна. Wheel fixture-т
`GDATB_WHEEL_FIXTURE`-ийг жинхэнэ receipt, swatch болон `.blend` бүхий
хавтас руу заана. Байхгүй fixture, executable, эрхээр алгассан тестийг
PASS гэж үзэхгүй. Дээрх эхний cargo тест унасан бол оношоо тусад нь шалгаж,
дараагийн командуудаа бие даан ажиллуул.

Энгийн хэрэглээ, текстээр хайх болон нөөцлөх заавар:
[Creator Library](creator-library.md). Статик объектууд л хэрэгтэй үед:

```bash
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" --output "$LIBRARY"
python3 -B -m game_direct_api library-check "$LIBRARY" --blender "$BLENDER"
python3 -B -m game_direct_api library-search "$LIBRARY" Packed --limit 10
```

Хэмжсэн өргөтгөсөн хувилбарт хоёр scene projection, дөрвөн actor-ын
тайланг урьдчилан шалгаж өгсөн. Нэмэлт оролтоо бэлтгэхдээ
[rig-source](rig-source.md), [scene-export](dots-scenes.md), [native
packet protocol](static-worker.md)-ийг дагана. `PACKETS` нь шалгасан
179 native `STATIC_INPUT` packet-ийн дэд хавтаснуудтай, бүх `.blend`-ийн
хавтас биш. Жишээг өөрийн баталгаатай бүрэн `all` сангаас, зөвхөн
SQLite-ийн owner, renderer, mesh, material болон shader холбоосоор
дахин үүсгэнэ. Өмнөх workshop-ийн private cache заавал хэрэггүй.
Доорх хэсгийг шинээр сэргээсэн код дээр ажиллуулж 179/179 native
packet-ийг дахин шалгасан. TrainStation-ийн 117/117, FiveAvenue-ийн
39/39 manifest SHA өмнөх хоёр map-ийн баримттай яг ижил байв.
Тухайн эх, toolchain-ийн хүрээнд хэмжсэн, бусад build-д хамаарахгүй.

```bash
WORK=$(mktemp -d)
PACKETS="$WORK/packets"
python3 -B - "$LIBRARY" "$CLI" "$SOURCE_ROOT" "$PACKETS" <<'PYTHON'
from pathlib import Path
import sqlite3, sys
from game_direct_api import library, library_gate as gate, scene_export, scenes
from game_direct_api.dots import require

root, cli, source, packets = [Path(v).resolve() for v in sys.argv[1:]]
require(not packets.exists() and not packets.is_relative_to(source)
        and not packets.is_relative_to(root) and not packets.is_relative_to(gate.ROOT),
        "select new private packet directory")
library.audit(root)
before = gate.verify_source(source)
db = sqlite3.connect((root / "library.db").as_uri() + "?immutable=1&mode=ro", uri=True)
jobs = {}
for vid, owner, renderer in db.execute(
        "SELECT id,owner_id,renderer_id FROM variants WHERE status='PREVIEW' ORDER BY id"):
    deps = dict(db.execute("SELECT role,asset_id FROM dependencies WHERE variant_id=?", (vid,)))
    sha, = db.execute("SELECT sha256 FROM assets WHERE id=? AND kind='shader'",
                      (deps["shader_id"],)).fetchone()
    row = dict(owner_id=owner, renderer_id=renderer, build_id=gate.BUILD,
               mesh_id=deps["mesh_id"], material_ids=[deps["material_id"]], shader_sha256=[sha])
    key = scenes.variant(row)
    require(key not in jobs, "ambiguous scene packet")
    jobs[key] = row
db.close()
require(len(jobs) == 179, "this walkthrough expects the full reviewed cohort")
found = {}
held = scene_export.complete(cli, source, packets, jobs, found, gate.BUILD, 0, 179)
require(not held and set(found) == set(jobs), "partial packet set")
require(found == scene_export.shared_packets([packets], jobs, gate.BUILD), "packet proof changed")
require(gate.verify_source(source) == before, "input changed")
print(len(found), "verified source packets")
PYTHON
```

Хоёр map, дөрвөн дүрийн тайланг үндсэн объектын сангийн хамт **шинэ**
газарт холбоно. Дүрийг шинэ scene-д Append хийвэл 30 fps тохируул.
Collection нь timeline-ийн fps-г дагуулж өөрчлөхгүй.

```bash
python3 -B examples/rig_source/run.py --source "$SOURCE_ROOT" --cli "$CLI" \
  --blender "$BLENDER" --out "$WORK/characters"
"$CLI" rig-source "$SOURCE_ROOT" all > "$WORK/rig.json"
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 --python-exit-code 91 \
  --python examples/rig_source/check_color.py -- "$WORK/rig.json" \
  "$(sha256sum "$WORK/rig.json" | cut -d' ' -f1)" "$WORK/characters" all
for member in TrainStation FiveAvenue; do
  python3 -B -m game_direct_api.scene_export --source "$SOURCE_ROOT" \
    --binary "$CLI" --blender "$BLENDER" --member "BuildPlayer-$member" \
    --lod-level 0 --packet-root "$PACKETS" --shared-only --output "$WORK/$member"
done
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" \
  --output "$WORK/Library" --binary "$CLI" --blender "$BLENDER" --workers 3 \
  --scene-report "$WORK/TrainStation/report.json" \
  --scene-report "$WORK/FiveAvenue/report.json" \
  --rig-report "$WORK/characters/rig-receipts.json"
python3 -B -m game_direct_api library-check "$WORK/Library" --blender "$BLENDER"
```

## Үлдсэн шалгуур

1. Эхний хоёр runtime тестийг tracer зөвшөөрсөн тусдаа орчинд ажиллуулах.
   Хориглосон орчинд хуучин үр дүнг шинэ тест болгон орлуулахгүй.
2. Зөөврийн хуулбар болон шинэ Append тэнцсэн ч OS түвшинд Source ба
   staging хавтсыг нууцалсан гэж нотлоогүй. `source_and_staging_hidden=false`.
   Хөгжүүлэлтийн сангаа өөрчлөхийн оронд шинэ төсөлд Append хийнэ.
3. Бүтэн shader/lighting, controller, callback, LOD, runtime state-ийг
   сохроор дүгнэхгүй. `runtime_verified=false`. Аль ч дүрмийн
   `READY` шалгуур бүтнээр батлагдаагүй.
4. Бүх шалгуур ногоон болсон үед хянасан integration commit-ийн суурь нь
   тухайн үеийн GDATB-ийн өвөгтэй зөрөөгүй эсэхийг эхлээд шалгана.
   Зөвхөн GDATB-д батлагдсан кодыг түүх алдагдуулахгүйгээр шилжүүлнэ.
   `main`, force-push эсвэл тоглоомын файлын түгээлт энэ тайланд орохгүй.

## Дараагийн туршилтын дараалал

1. Хүрээг тэлэхээс өмнө дээрх 12 саарал сорьцыг эхийн материалтай
   харьцуулна. Саарал гэдгээр нь орлуулах texture эсвэл өнгө сонгохгүй.
2. Хоёр дахь material recipe-г олон scene дээр бодит төсөвтэй
   `--profile expanded --max-jobs N`-ээр шинэ тусдаа санд шалгана.
   Өмнөх 179-ийн gate, унших, Append, CPU өнгөний шалгалтыг хадгална.
3. Renderer дээрх баталгаатай ижил mesh-ийн өөр material, UV1-ийн
   нарийвчлал болон олон slot-ыг тус тусад нь шалгана. Metadata-ийн
   боломжит тоог ажилласан экспорттой нэгтгэхгүй.
4. Хянасан release хийх эрх, бүрэн gate гарсан үед л тухайн үеийн
   remote GDATB commit-ийг яг авсан эсэх, ажлын мод цэвэр эсэх,
   integration HEAD нь remote commit-ийн үргэлжлэл мөн эсэхийг
   `git merge-base --is-ancestor <remote-GDATB> HEAD`-аар шалгана.
   Зөрсөн бол зогсоож, дахин нэгтгэн шалгана. Энэ гүйцэтгэлд
   remote шинэчлээгүй.
