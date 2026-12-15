# GDATB · DOTS-ийн зургаан агентын даалгавар

> **Хоёрдугаар ээлжийн ажлыг [DOTS V2 төлөвлөгөөний Agent 6](DOTS_TASKS_V2.md#agent-6)-аас эхлүүлнэ.**
> Доорх нь эхний ээлжийн даалгавар. [Нэгтгэлийн тайлан](dots-integration.md)-д үр дүнг нь бүртгэсэн.

**Зорилго.** Контент бүтээгч эх хавтсаа сонгоход GDATB өгөгдлийг уншиж, ангилж,
Blender-д засварлах боломжтой `.blend` файлууд үүсгэнэ. Хэрэглэгч Blender Asset Browser-оос
хэрэгтэй зүйлээ сонгож, шинэ төсөлдөө Append хийнэ. Тоглоом тоглох, дэлгэцийн бичлэг хийх,
Unity Editor эсвэл Godot ажиллуулах шаардлагагүй.

**Эхлээд [Agent 6](#agent-6)-д өөрийнх нь блокийг өг.** Дараа нь 1–5-ын блокийг
тус бүрд нь хуулж өгнө. Блок бүр энэ баримтаас нийтлэг дүрэм, шалгалтаа унших заавартай.
6-р агент эхэндээ интерфейсийг тохирч, төгсгөлд нь бүх өөрчлөлтийг нэгтгэнэ.

| Хуулах даалгавар | Хариуцах ажил | Тусдаа branch |
|---|---|---|
| [Agent 1](#agent-1) | Texture тайлах, хадгалах формат | `gdatb/01-textures` |
| [Agent 2](#agent-2) | Material, shader, UV, Blender node | `gdatb/02-materials` |
| [Agent 3](#agent-3) | Автомат экспорт, cache, хурд, үргэлжлүүлэлт | `gdatb/03-performance` |
| [Agent 4](#agent-4) | Skeleton, skin, morph, Action | `gdatb/04-animation` |
| [Agent 5](#agent-5) | Scene, hierarchy, map, dependency | `gdatb/05-scenes` |
| [Agent 6](#agent-6) | Нийтлэг интерфейс, Creator Library, QA, нэгтгэл | `gdatb/integration` |

## Эхлэх хувилбар

- Репо [yesunbileg/GameToBlend](https://github.com/yesunbileg/GameToBlend/tree/GDATB),
  branch `GDATB`. Энэ файлыг агуулсан commit-оос эхэл. Кодын суурь нь
  [ab35067](https://github.com/yesunbileg/GameToBlend/commit/ab350673494b10228fa35073f5800acc7fb87254)
  болон [5849fb8](https://github.com/yesunbileg/GameToBlend/commit/5849fb8ef615dd7e264a3dfab99ebbfb8388885e).
- Зөвшөөрөгдсөн [Source хувилбар](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0)
  `7434ed26b262e759e3f68fed759dfc77f2ca73c0`. `SOURCE_ROOT` нь `mognol/`-ийн эцэг хавтас.
  [Эхийн жагсаалт](baseline.json)-тай зам, хэмжээ, SHA-256-ийг тулга. Эхийг зөвхөн унш.
- Үндсэн орчин Linux, Rust, Python 3.11+, Blender 5.3.1. Blender-ийн өөр хувилбарыг
  тусад нь туршиж үр дүнг хувилбараар нь гарга. Одоогийн [CLI ба Local HTTP API](../README.md)
  хэвээр ажиллах ёстой. Ердийн экспорт офлайн ажиллана.

### Харьцуулах суурь хэмжилт

Доорх нь `5849fb8` хүртэлх туршилтын үр дүн. Шинэ ажлын тайландаа дахин хэмж.

| Хүрээ | Баталгаажсан зүйл | Үлдсэн ажил |
|---|---|---|
| Каталог | 77 шалгасан эх файл, 16,275 asset, 4,703 mesh, 2,655 prefab | Asset бүрийн экспортын үр дүнг тусад нь тоол |
| Texture | 674-өөс 549 PNG, 160 DDS. 48 BC7 хоёуланд орсон | 8 Crunch, 5 хоосон эх, Blender-д нээгдээгүй 2 RGBAHalf DDS |
| DDS | Blender-д BC7 48/48, BC6H 110/110 нээгдсэн | HDR утга, sampling, хадгалалт, хурдыг батал |
| Material | 953 material, 383 shader. WzDiffuse болон WzCoreWar-ийн нэг тодорхой хослол дэмжигдсэн | Бусад хувилбар ба олон slot |
| Автомат экспорт | WzDiffuse-ийн 144 байрлал, 32 ялгаатай хувилбар, 112 давталт. 32/32 PREVIEW, 4 worker, 54.001 сек | Энэ багцад READY 0. Хоёр texture-тэй зам одоогоор дан экспортод ажилладаг |
| TrainStation | 1,762 байрлалаас хоёр texture-тэй 577 нэр дэвшигч, 147 ялгаатай mesh | 8 байрлалын 7 mesh дээр Blender шалгалт давсан. 2,548 UV төвөөс 50-д гэрэлтэлт илэрсэн |
| Дүр ба хөдөлгөөн | 555 rig, 2,538 AnimationClip бүртгэгдсэн. Хоёр mesh-ийн bind ба жинг Rust-аар тулгасан | Ерөнхий rig, morph, Action экспорт |
| Scene | 50 scene, 117,268 renderer owner ба transform chain | Бүтэн зураглал, байрлалын баталгаа |
| Тест | Rust 261 ердийн + 4 бодит эхийн PASS. Python 167 PASS, 9 SKIP, 1 ERROR | Worm-ийн хуучин v43 багцад `reviewed_worm` хэрэгтэй. SKIP бүрийн шалтгааныг хадгал |

## Хамтын ажиллагаа

1. Agent 6 `origin/GDATB`-ийн бүтэн SHA-г тэмдэглэж `gdatb/integration` үүсгэнэ.
   Нийтлэг өгөгдлийн бүтэц, жишээ оролт, гаралт, хувилбарын нийцлийн тестийг эхний
   commit-д бэлдэж SHA-г бусад агентуудад өгнө. `5849fb8` нь уг commit-ийн өвөг байна.
2. Агент бүр тусдаа worktree эсвэл тусгаарласан clone ашиглана. 1–5 нь нийтлэг
   commit-оос өөрийн branch-ийг үүсгэнэ. Хүлээх зуур суурь кодоо шалгаж, хиймэл жишээ бэлдэж болно.
   Зэрэг ажиллахдаа нэг output, Blender процесс, бичих эрхтэй cache-ийг хуваалцахгүй.
3. Агентуудын өөрчлөлтийг 6-р агент **1 → 2 → 3 → 4 → 5** дарааллаар нэгтгэж, алхам бүрд
   regression test ажиллуулна. Нийтлэг CLI, schema, workspace dependency, `Cargo.lock`,
   catalog migration-ийг Agent 6 зохицуулна. Бусад агент өөрийн модуль, тестийг хариуцна.
4. Бүх ажил `gdatb/integration` дээр шалгагдсаны дараа баталгаажсан өөрчлөлтийг
   `GDATB` руу нэгтгэнэ. `main`-ийг өөрчлөхгүй, force-push хийхгүй.

### Нийтлэг дүрэм ба интерфейс

- Эхийн ID-д `game_id`, `build_id`, `source_sha256`, serialized member, тэмдэгтэй `path_id`
  ашиглана. JSON-д 64 битийн PathID-г аравтын мөрөөр дамжуул. Тогтвортой ID, эх заалт,
  owner, renderer, slot-оор холбо. Нэр ижил байгаагаар өгөгдөл орлуулахгүй.
- Agent 1 нь texture ID, эх payload hash, хэмжээ, mip, encoding, color space, alpha,
  мөрийн чиглэл, output hash өгнө. Agent 2 нь slot, shader hash, property, texture ID,
  UV set ба transform, sampler, channel, node холболтыг нотолно.
- Agent 3-ын job бүр build, owner, renderer, dependency ба recipe хувилбар, үр дүнгийн
  hash-тай байна. Agent 4 ordered joint ба clip холбоос, Agent 5 parent ба instance
  холбоос өгнө. Agent 6 эдгээрийг унших хувилбартай manifest, receipt, status тогтооно.
- Одоогийн `gdatb.static.v1`, `gdatb.static.emission.v1`, хуучин PNG packet болон
  шалгалтын баримтуудыг уншсаар байна. Шинэ форматад файлын нэр, төрөл, hash-ийг
  manifest-аас авч, зөвшөөрөгдөөгүй зам, давхар key, дутуу payload, буруу build-ийг татгалз.
- Бусад төслөөс батлагдсан санаа, тест, шаардлагатай алгоритмыг сонгож хэрэглэ.
  Лиценз, хамаарал, гүйцэтгэл, хадгалалтын өртгийг шалга. Хуучин төслийг бүхлээр нь
  оруулахгүй. UnityPy-г бие даасан харьцуулалт болон одоогийн тусгаарласан туршилтад ашиглаж болно.
- Эх файл, тоглоомын asset, `.blend`, cache, хувийн замтай лог, нууц мэдээллийг Git-д
  оруулахгүй. Туршилтын гаралтыг Source болон репогоос гадна шинэ хувийн хавтаст хадгал.

## Agent 1

**Native Texture Engine** · [BC7 баталгаажуулалт](static-and-runtime.md#bc7-texture-verification)

```text
Та yesunbileg/GameToBlend төслийн DOTS Agent 1. GDATB дээрх docs/DOTS_TASKS.md-ийн
нийтлэг дүрэм, шалгалт, хүлээлгэн өгөх хэсгийг унш. Agent 6-ийн нийтлэг commit-оос
gdatb/01-textures branch дээр ажилла. Rust texture decoder, DDS, mip, формат сонголт,
convert-preview болон package-textures командыг хариуц. Blender node-ийг Agent 2 хариуцна.

1. 674 Texture2D-ийг эх ID-аар бүртгэ. Inline болон streamed payload, offset, хэмжээ,
   бүрэн mip chain, захын 4×4 блок, reserved mode, дутуу эсвэл илүү байтыг шалга.
2. BC7, BC1/DXT1, BC3/DXT5-д эх шахалтыг хадгалсан DDS замыг турш. RGB24, RGBA32,
   Alpha8, BC4, BC5-ийн сувгийн утгыг хэвээр хадгал. BC6H HDR-ийг float утгаар шалга.
   RGB болон alpha-г огтлохгүйгээр RGBAHalf-ийг half-float EXR болгож шалга.
3. Unity Crunch 28/29 хэлбэрийн тус бүр дөрвөн эхийг шалга. Дэмжигдсэн тохиолдолд
   эх блок руу тайлж, дараагийн decoder-т дамжуул. Хоосон таван эхийн stream ба
   reference-ийг мөрд. Байхгүй өгөгдлийг нөхөж зохиохгүй.
4. Auto горимд зөв шалгагдсан, хэмжилтээр хурдан DDS замыг сонго. Тохирохгүй үед
   SDR-д lossless PNG, HDR-д EXR хэрэглэ. Эх эвдэрсэн бол HOLD. DDS нээж чадсан
   гэдгээр GPU дээр шахсан хэвээр ашиглагдсан гэж дүгнэхгүй.
5. Blender 5.3.1-д шууд уншсан 48 BC7 DDS-ийн 47 нь PNG-ээс босоо чиглэлээр зөрсөн.
   Мөрийг урвуулж харьцуулахад 74,109,184 RGBA пиксел бүгд таарсан. Эхийн мөрийн
   чиглэлийг metadata-д бич. Засварыг Agent 2-той тохирч нэг л газар хий.
6. 48 BC7-ийн бүх пиксел, 110 BC6H-ийн HDR, 2 RGBAHalf-ийн EXR-ийг бие даасан
   тайлагчтай тулга. 160 DDS-ийн эх payload хэвээр байгааг шалга. Өмнөх ба шинэ
   замын хугацаа, RAM, файлын хэмжээ, формат тус бүрийн HOLD шалтгааныг тайлагна.

Agent 2, 3, 6-д хувилбартай texture descriptor, жишээ, тест, commit SHA өг.
```

## Agent 2

**Material & Shader Engine** · [Текстур, гэрэлтэлттэй жишээ](static-and-runtime.md#two-packed-textures-on-a-single-object)

```text
Та yesunbileg/GameToBlend төслийн DOTS Agent 2. GDATB дээрх docs/DOTS_TASKS.md-ийн
нийтлэг дүрэм, шалгалт, хүлээлгэн өгөх хэсгийг унш. Agent 6-ийн нийтлэг commit-оос
gdatb/02-materials branch дээр ажилла. Material binding, static packet-ийн slot,
Blender material node, proof болон CPU sampling-ийг хариуц.

1. 953 material-ийг shader-ийн raw hash, keyword, pass, render queue, slot, property,
   texture reference-ээр ангил. Аль дүрэм аль хувилбарт тохирсныг бүртгэ.
2. WzDiffuse болон батлагдсан WzCoreWar-ийг хадгал. WzCoreWarNoFog, WzCoreWarAO,
   Standard, cutout, transparent, terrain, emission, unlit, бусад custom хувилбарыг
   дарааллаар шалга. Ижил нэртэй shader-д дүрмийг сохроор шилжүүлэхгүй.
3. Agent 1-ийн descriptor-оос файл, color space, alpha ба orientation-ийг унш.
   Эх UV-г хэвээр хадгал. Шаардлагатай DDS-д authored UV transform-ын дараа
   V = 1 - V засварыг зөвхөн нэг удаа хий. Repeat, clamp, UV зааг, сөрөг UV,
   тэг alpha-тай RGB, хэвийн болон урвуу чиглэл дээр тест бич.
4. Base Color, Normal, Metallic, Smoothness → Roughness, AO, Emission, Opacity,
   Cutout, packed channel, Detail, Vertex Color, Lightmap-ийг эхийн батлагдсан
   утгаар холбо. Олон submesh-ийн face бүр зөв material slot-д очихыг батал.
   Node-уудыг нэртэй, уншигдахуйц, засварлахад хялбар байрлуул.
5. WzCoreWar-ийн эх spelling _EmissivieTexture, _EmisColor, _EmissiveIntensity-г
   хадгал. Хоёр PNG-г сольсон, холбоос салгасан, tint, strength, UV, alpha,
   color space өөрчилсөн сөрөг тест бүр алдааг илрүүлэх ёстой.
6. Өмнөх 32 static болон TrainStation-ийн 8 байрлалыг save, reopen, Append хий.
   Эхийн UV төв болон тод emission пикселийг тусад нь шалга. Одоогийн батлагдсан
   SDR шалгалтын шугаман RGB алдаа 1e-5-аас бага байна. Бусад shader-д тохирох
   нотолгоо дутвал PREVIEW эсвэл HOLD шалтгаан өг.

Agent 3, 4, 5, 6-д дахин ашиглах material builder, дэмжлэгийн хүснэгт, хоёр
texture-тэй packet жишээ, шалгалтын баримт, commit SHA өг.
```

## Agent 3

**Automatic Export & Performance** · [Native worker](static-worker.md) · [Batch exporter](../examples/auto_export/README.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS Agent 3. GDATB дээрх docs/DOTS_TASKS.md-ийн
нийтлэг дүрэм, шалгалт, хүлээлгэн өгөх хэсгийг унш. Agent 6-ийн нийтлэг commit-оос
gdatb/03-performance branch дээр ажилла. Census, static-worker, автомат экспорт,
cache, зохицуулагч, resume, progress болон batch QA-г хариуц.

1. Нэг удаа баталгаажсан Source index-ийг олон job-д ашигла. Одоогийн WzDiffuse
   batch-ийг ажиллуулж суурь хэмжилт ав. Agent 2-ын хоёр texture-тэй замыг census,
   job, worker, receipt, бие даасан QA болон publication хүртэл бүрэн холбо.
2. TrainStation-ийн 577 байрлал, 147 өөр mesh-ийг эхний бодит багц болго. Mesh ID
   дангаараа давхардлын түлхүүр болохгүй. Material slot, texture бүр, shader,
   variant ба transform-ийн ялгааг хадгал. Ижил геометрийг дахин ашиглаж, эхийн
   байрлал бүрийг хамаарах үр дүнтэй холбо.
3. Cache түлхүүрт build, source SHA-256, asset ID, dependency hash, recipe version,
   Blender version, сонгосон encoding-ийг оруул. Cache hit бүрт гаралтын hash-ийг
   шалга. Эх солигдвол хамааралтай үр дүнг л дахин байгуул.
4. Тусдаа Blender worker-уудыг CPU, RAM, диск, хугацааны хязгаарт ажиллуул.
   Нэг зохицуулагч үр дүнг тогтмол дарааллаар нийтэлнэ. Resume хийхдээ бүрэн
   батлагдсан мөрийг шинэ run-д дахин ашигла. Тасарсан ledger дээр үргэлжлүүлж
   бичихгүй. Хуучин зөв файл болон хэрэглэгчийн засварыг дарж бичихгүй.
5. Worker crash, timeout, диск дүүрэх, cache эвдрэх, таслах, давхар эхлэх, буруу
   receipt болон дутуу мөрийн тест нэм. Нэг job-ийн алдаагаар бусад үр дүнг бүү алд.
6. 1, 3, 4 worker-ийн хурдыг ижил эх, хязгаар, QA-тай харьцуул. 32/32 PREVIEW-ийн
   өмнөх үр дүнг хадгал. Хэрэглэгчид явц, хурд, үлдсэн хугацааны тооцоо, retry,
   HOLD болон төсвөөс хойшилсон job-уудыг ялгаж харуул.

Agent 6-д нэг командаас дуудах exporter, явцын мэдээлэл, cache ба resume тест,
хуучин болон шинэ batch-ийн тусдаа тайлан, benchmark, commit SHA өг.
```

## Agent 4

**Native Rig & Animation** · [Skin](native-skin-slice.md) · [Action](native-action-boundary.md) · [Character](character-pair-pilot.md) · [Worm](../examples/worm_pilot/README.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS Agent 4. GDATB дээрх docs/DOTS_TASKS.md-ийн
нийтлэг дүрэм, шалгалт, хүлээлгэн өгөх хэсгийг унш. Agent 6-ийн нийтлэг commit-оос
gdatb/04-animation branch дээр ажилла. Native skin, skeleton, morph, clip болон
Blender rig, Action-ийг хариуц.

1. Ruby Springfield, GenericMan A, Rusty, Worm-ийн зөв owner, renderer, clip-ийг
   эх ID-аар ол. Scene дээрх дүр болон prefab-ийн төлөвийг тусад нь шалга.
2. SkinnedMeshRenderer-ийн bone PPtr-уудыг эхийн дарааллаар Transform-той тулга.
   Эцэг яс, local transform, inverse bind matrix, vertex weight-ийн анхны дараалал,
   тэг жинтэй slot-ийг хадгал. Өмнөх 51 bind болон 10,682 vertex influence record
   эхтэй таарах ёстой. Ясны нэр, hash дангаараа холбоосын баталгаа болохгүй.
3. BlendShape-ийн delta, эх жин болон Shape Key-г хөрвүүл. Ruby, GenericMan A дээр
   долоо долоон morph-ийн эх утга ба засварлах боломжийг шалга.
4. AnimationClip-ийн streamed, dense, constant curve, translation, rotation, scale,
   interpolation, цагийн утгыг тайл. Animator Controller, override, clip membership-ийг
   typed холбоосоор батал. Эхний жишээнд бүтэн 42, хагас 41 frame болон эхийн яг
   төгсгөлийн хугацааг тусад нь тулга. Батлагдсан take бүрийг тусдаа Action болго.
5. Worm-ийн хуучин v43 reviewed_worm хамаарлыг шинэ үндсэн замаас салга. Эхийн
   материал ба clip-ийн дүрмийг native замд батал. Хуучин туршилтыг алгасаж PASS
   гаргахгүй. Шинэ ба хуучин замын үр дүнг тус тусад нь тэмдэглэ.
6. Blender save, reopen, Append хийж, pose, vertex deformation, morph болон хугацааг
   эхийн бие даасан тооцоотой тулга. Root motion, loop, callback, далд LOD, дутуу
   channel-ийг таахгүй. 555 rig, 2,538 AnimationClip-ийг дэмжлэг ба шалтгаанаар ангил.

Agent 5, 6-д rig ба clip descriptor, Blender adapter, дөрвөн жишээний эхтэй
тулгасан дүн, дэмжлэгийн тайлан, commit SHA өг.
```

## Agent 5

**Scene, Map & Dependencies** · [TrainStation Block6](../examples/scene_pilot/README.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS Agent 5. GDATB дээрх docs/DOTS_TASKS.md-ийн
нийтлэг дүрэм, шалгалт, хүлээлгэн өгөх хэсгийг унш. Agent 6-ийн нийтлэг commit-оос
gdatb/05-scenes branch дээр ажилла. Source graph, scene hierarchy, placement, map
assembler болон Blender Collection-ийг хариуц.

1. 50 scene-ийн 117,268 байрлалын owner, Transform, renderer, mesh, material, prefab
   болон external reference-ийг шалга. Scene бүрд олдсон, дутуу, давхардсан,
   идэвхгүй, дэмжигдээгүй байрлалыг тусад нь тоол. Dependency cycle ба хязгааргүй
   traversal-аас хамгаал. Дутуу холбоосыг ижил нэрээр орлуулахгүй.
2. Эхлээд TrainStation Block6-ийн 4 renderer, 3 mesh, 10 Transform-ийг native замаар
   сэргээ. Эцэг объект, pivot, rotation, coordinate conversion, negative болон
   nonuniform scale, world matrix-ийг эхтэй тулга. Дараа нь нэг бүтэн хэсэг,
   TrainStation бүхэлд нь, тэгээд үлдсэн 49 scene рүү өргөжүүл.
3. Ижил mesh data-г дахин ашигла. Байрлал бүрийн identity, material override болон
   transform-ийг тусад нь хадгал. Nested prefab, LOD, disabled төлөв, static batch,
   олон submesh-ийг нотолгоотой дэмж. Agent 2-ын material болон Agent 4-ийн rig
   builder-ийг хэрэглэ. Job ба cache-ийг Agent 3-аар дамжуул.
4. Terrain, environment, foliage, lightmap, skybox, lights-ийн эхийг тус тусад нь
   шалга. Том scene-ийг хэсэгчлэн боловсруулж Collection hierarchy-д нэгтгэ.
   Environment, Buildings, Roads, Vegetation, Props, Characters, Lighting, Other
   ангиллыг эхийн parent холбоосыг алдагдуулахгүйгээр үүсгэ.
5. Шинэ scene-д Collection Append хийж, объектын тоо, world matrix, давхардал,
   material override, packed dependency болон дутуу хэсгийг бие даан шалга.
   Бүрэн бус scene-ийн тайланд хамрагдсан хэсгийг зааж PREVIEW эсвэл HOLD болго.

Agent 6-д scene assembler, placement бүрийг эхтэй нь тулгасан бүртгэл,
Block6-ийн regression test, бүх scene-ийн coverage, commit SHA өг.
```

## Agent 6

**Creator Library, QA & Integration Lead** · [Одоогийн экспортын заавар](static-and-runtime.md) · [Хянасан маршрутууд](../examples/preview_routes/README.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS Agent 6, нэгтгэл хариуцсан инженер.
GDATB дээрх docs/DOTS_TASKS.md-ийг бүрэн унш. Энэ файлыг агуулсан GDATB commit-оос
gdatb/integration үүсгэ. Нийтлэг интерфейсийг эхэлж бэлдээд 1–5-р агентын ажлыг
дараа нь нэгтгэ. main-д өөрчлөлт оруулахгүй, force-push хийхгүй.

1. Эхний commit-д texture, material, job, rig, scene, result-ийн нийтлэг гэрээ,
   жишээ оролт, гаралт ба backward compatibility тест оруул. Бүтэн SHA-г 1–5-р
   агентуудад өг. Тэд тусдаа branch дээр зэрэг ажиллана. Нийтлэг CLI, schema,
   dependency lockfile, catalog migration-ийг өөрөө хариуц.
2. python -m game_direct_api library --source SOURCE_ROOT --output LIBRARY командыг
   хэрэгжүүл. Rust binary ба Blender-ийг автоматаар ол. --binary, --blender,
   --workers, --resume сонголт дэмж. Одоогийн CLI болон Local HTTP API-г хадгал.
   Ажиллаж буй тоглоом, сүлжээ, гар ажиллагаанаас үндсэн замыг хараат болгохгүй.
3. Blender Asset Browser-д ашиглах .blend файлууд, catalog, нэр, tag, хайлт,
   ангилал ба library.db үүсгэ. Exact source ID, dependency, хувилбар, output hash,
   QA баримтыг хадгал. Хуучин үр дүн болон хэрэглэгчийн засварыг хамгаал.
4. Доорх READY шалгуурыг тусдаа шалгагчид хэрэгжүүл. Шинэ Blender процессоор
   scripts-off reopen, Append, засварлах боломж, эх хавтасгүй зөөврийн хэрэглээг
   турш. Хуучин PREVIEW-г шалгалтгүйгээр ахиулахгүй. runtime_verified-ийг тусад нь тавь.
5. Давтагддаг HOLD шалтгааныг бүлэглэ. AI-аар зөвхөн хөрвүүлэх дүрмийн санал гаргуул.
   Эхтэй тулгасан тест давсан дүрмийг хувилбаржуулж дахин ашигла. Үл мэдэгдэх
   texture, geometry, Action зохиох, AI-аар QA шийдвэр өөрчлүүлэхгүй.
6. 1 → 2 → 3 → 4 → 5 дарааллаар commit-уудыг нэгтгэ. Алхам бүрд regression шалга.
   Нэгтгэсэн build дээр суурь багц, сөрөг тест, бодит эх, Blender QA болон
   benchmark-ийг давт. Өмнөх боломж эвдэрсэн өөрчлөлтийг зассаны дараа цааш яв.

Эцэст нь integration SHA, агент бүрийн commit, шалгалтын дүн, бодит coverage,
үлдсэн HOLD/FAILED, дахин ажиллуулах команд, батлагдсан release-ийн зааврыг өг.
```

## Эцсийн бүтээгдэхүүн

Дараах нь **хэрэгжүүлэх интерфейс**. Суурь хувилбарын ажиллаж буй командуудыг
[одоогийн заавраас](static-and-runtime.md) харна уу.

```bash
python3 -m game_direct_api library --source "$SOURCE_ROOT" --output "$LIBRARY"
```

`LIBRARY` нь Source-оос тусдаа хавтас байна. Сангийн үндсэн ангилалд `Characters/`,
`Animations/`, `Buildings/`, `Environment/`, `Vehicles/`, `Props/`, `Materials/`, `Maps/`,
`Audio/` орно. Дутуу боловч ашиглаж болох хувилбарыг `Preview/`-д, тайланг `Reports/`-д
тусгаарлана. `library.db` нь эх ID, ангилал, хувилбар, төлөв болон шалгалтын баримтыг холбоно.
Blender-ийн catalog болон Asset Browser-д байршуулсан зүйл бүрийг шинэ төсөлд шалгана.

### Төлөвийн утга

| Төлөв | Хэзээ олгох вэ |
|---|---|
| `READY` | Тухайн төрлийн бүх шаардлагатай шалгалт тэнцсэн, засварлагдах, зөөврийн Blender asset |
| `PREVIEW` | Хэрэглэж үзэх боломжтой, хамрах хүрээ ба дутуу шинжийг тайлбарласан |
| `HOLD` | Эх, холбоос, формат эсвэл баталгаа дутуу. Шалтгаан болон эх ID-г хадгална |
| `FAILED` | Хөрвүүлэгч эсвэл шалгагчийн техникийн алдаа. Retry хийх мэдээлэлтэй |
| `NOT_RUN_BUDGET` | Цаг, RAM, диск эсвэл job-ийн хязгаараас шалтгаалан хойшилсон |

Одоогийн worker-ийн `ERROR`-ийг сангийн `FAILED` төлөвт шалтгаантай нь хөрвүүл.
`STATIC_INPUT` болон `PREVIEW_ROUTE_PLAN` нь завсрын төлөв. Эхийн файл уншсан,
simulated event үүсгэсэн, эсвэл Blender шалгалт тэнцсэнээр `runtime_verified`-ийг
идэвхжүүлэхгүй. Бодит хэрэглээг нотлох тусдаа баримтгүй үед `false` хэвээр үлдээнэ.

### READY шалгалт

- Эх болон бүх шаардлагатай dependency, owner, slot, хувилбар нь баталгаатай.
- Тухайн төрөлд хамаарах geometry, normals, UV, материал, өнгө, alpha, skin, morph,
  Action эсвэл hierarchy-ийн тест тэнцсэн. Алга болсон шаардлагатай хэсэггүй.
- Шинэ Blender процесс `--factory-startup --disable-autoexec` горимд файлыг дахин нээж,
  хоосон төсөлд Append хийж, өгөгдлийг засварлаж болохыг шалгасан.
- Зөвхөн хүргэх хэсгийг өөр байршилд хуулж, эх болон staging хавтас харагдахгүй үед
  шалгасан. Эх файлыг зөөх, устгахгүй. Texture бүр packed, шаардлагагүй external link,
  script, хувийн абсолют зам үлдээгүй.
- Эцсийн файлын SHA-256 болон receipt таарсан. Зөрүү гарвал өмнөх зөв хувилбарыг
  хадгалж, шалгалт унасан үр дүнг READY санд нийтлэхгүй.

## Шалгалт ба хүлээлгэн өгөх

Репогийн үндсээс ажиллуул. `SOURCE_ROOT` болон `BLENDER`-ийг өөрийн орчны бодит
замд тохируул. Rust-ийн хамаарлыг бэлдсэн орчинд `--offline` нэмж болно.

```bash
cargo build --release --locked -p gda-cli
cargo test --workspace --locked --all-targets
GDATB_TEST_SOURCE="$SOURCE_ROOT" cargo test --release --locked -p gda-cli \
  -- --ignored --test-threads=1

BLENDER="$BLENDER" python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s examples/auto_export -v
"$BLENDER" --background --factory-startup --disable-autoexec --threads 1 \
  --python-exit-code 91 --python tests/test_blender_material.py
```

- **Тестийн орчин.** Бодит эхийн дөрвөн Rust тестийг тусад нь ажиллуул. Batch-ийн
  бүрэн шалгалтад `GDATB_WHEEL_FIXTURE`-ийг баталгаажсан wheel-ийн файл, receipt,
  swatch бүхий хавтас руу заа. Дүрийн туршилтад [Rusty](rusty-pilot.md),
  [character pair](character-pair-pilot.md), [Worm](../examples/worm_pilot/README.md)
  болон [scene](../examples/scene_pilot/README.md)-ийн оролтыг хэрэглэ. Дээрх командууд
  дангаараа бүх нэмэлт жишээг ажиллуулахгүй. Дутуу fixture, эрх, dependency-г тус бүрд нь тайлагна.
- **Сөрөг тест.** Буруу ID, хэш, тасарсан mip, солигдсон texture, урвуу UV, буруу
  bone, дутуу parent, эвдэрсэн cache, өөр build-ийн receipt болон тасарсан бичилтэд
  хуурамч READY гарахгүйг шалга. Эхийн файлыг өөрчлөхгүйгээр хиймэл жишээ ашигла.
- **Хурд.** Ижил төхөөрөмж, Blender build, эх, QA дээр cold cache нэг удаа, warm cache
  10 удаа ажиллуул. Эхний батлагдсан файл хүртэлх хугацаа, нийт хугацаа, median, p95,
  asset/sec, peak RAM, диск, `.blend` хэмжээг харьцуул. Унших ба дахин нээх шалгалтыг
  хугацаанд оруул. Шалгалт хасаж хурд нэмэгдүүлсэн дүнг хүлээн авахгүй.
- **DDS сонголт.** Ижил формат, color space, Blender build дээр pixel ба material QA
  бүрэн тэнцэж, хугацааны медиан сайжирсан, p95 болон нөөцийн хязгаар хэвийн үед
  шууд замыг сонго. Хэмжилт хангалтгүй бол батлагдсан PNG эсвэл EXR-ийг хэрэглэ.
  Эх payload-ийг анхны хэлбэрээр нь хадгал.
- **Coverage.** Эх төрөл бүрээр бүртгэгдсэн, амжилттай хөрвүүлсэн, READY болсон тоо
  болон хувийг ижил эхийн нийт тоонд харьцуул. Давхардсан байрлал, давхардалгүй
  variant, asset болон файлын тоог тусад нь гарга. Бүртгэлээс чимээгүй алга болсон
  мөр, эхийн өөрчлөлт, буруу READY, өмнө батлагдсан боломжийн ухралтыг тэг байлгана.

**Агент бүрийн эцсийн хариу** нь branch ба commit SHA, өөрчлөгдсөн боломж,
дахин ажиллуулах команд, PASS/FAIL/ERROR/SKIP-ийн тоо ба баримт, бодит эхийн
дүн, хурд ба нөөцийн хэмжилт, үлдсэн HOLD, 6-р агентын нэгтгэх зааврыг агуулна.
Ажиллуулаагүй тестийг тэнцсэн гэж бүртгэхгүй.
