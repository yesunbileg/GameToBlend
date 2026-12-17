# GDATB · DOTS V3 — 24 fps Append, эхний READY, шалгагдсан сан

**Эхлээд [Agent 6](#agent-6)-гийн блокийг өг.** Нийтлэг commit-ийн SHA-г авсны дараа
1–5-р агент бүрд өөрийнх нь блоктой хамт дамжуул. Тэд тусдаа branch дээр зэрэг ажиллана.
Agent 6 төгсгөлд нь нэгтгэж, цэвэр орчинд дахин шалгана.

V3-ийн эхний хэрэглэгчийн шалгалт энгийн. Blender-ийн шинэ 24 fps төсөлд амьтан, хаалга
хоёрыг Append хийхэд хоёулаа эхийн хугацаагаар тоглоно. Төслийн fps, өмнөх хөдөлгөөнүүд
өөрчлөгдөхгүй. Asset Browser-д READY шүүлтүүрээр олдсон зүйл бүр өөр компьютерт ч нээгдэж,
засварлагдаж, хадгалагдана.

| Хуулах блок | Эхний үр дүн | Branch |
|---|---|---|
| [Agent 6](#agent-6) | Нийтлэг интерфейс, дараа нь сангийн шалгалт ба түгээлт | `dots-v3/integration` |
| [Agent 1](#agent-1) | WzDiffuse prefab-ийн READY шийдвэр ба эхийн нотолгоо | `dots-v3/01-ready` |
| [Agent 2](#agent-2) | 13 HOLD, материалын оноолт, 885 packed PNG-ийн давтан шалгалт | `dots-v3/02-materials` |
| [Agent 3](#agent-3) | 445 ба тусдаа хаалганы бүртгэл, хамрах хүрээ, хурд | `dots-v3/03-inventory` |
| [Agent 4](#agent-4) | Амьтад, хөдөлгөөнт эд зүйл, NLA ба Append хугацаа | `dots-v3/04-playback` |
| [Agent 5](#agent-5) | Дөрвөн map-ийн parent, LOD, гэрэл ба байрлал | `dots-v3/05-maps` |

## V2-оос өвлөх суурь

Кодын суурь [`b4dbe30`](https://github.com/yesunbileg/GameToBlend/commit/b4dbe308f1ec842b5b0d50024ba18df278e745b0).
[`87a740b`](https://github.com/yesunbileg/GameToBlend/commit/87a740b745785961bd55aa4a50ce5af3e6ce3a5f) өөрчлөлт TrainStation-ийн
хаалганы зэрэгцээ зангилаа, controller-ийн давтан заалтыг хадгалсан. `b4dbe30` нь geometry
шалгалтаар унасан шалтгааныг нарийвчилсан. Хоёр submesh-д нэг material оноосон тохиолдол
HOLD хэвээр.

**Өмнөх багийн тайлагнасан дүн.** Өмнөх багцын файл, индексийг хүлээн авч SHA-256-аар
тулгах хүртэл эдгээрийг V3-ийн шинэ хэмжилтэд оруулахгүй.

| Хэмжих нэгж | V2 тайлан | V3-д тоолох дүрэм |
|---|---|---|
| Сонгосон static объект | 449 = 436 PREVIEW + 13 HOLD | 12 эх холбоос, 1 slot зөрүүг эх ID тус бүрээр мөрдөх |
| Одоогийн PREVIEW | 381 → 445 = 436 объект + 3 амьтан + 2 хөдөлгөөнт эд зүйл + 4 хэсэгчилсэн map | Нэг asset-ийн засвар, дахин экспорт, fps хувилбарыг давхар тоолохгүй |
| TrainStation хаалга | Тусдаа 1 PREVIEW, 1 засварлах Action, 2 packed texture | Одоогийн индексэд үнэхээр шинэ болохыг нотолсны дараа л 445 дээр нэмэх |
| Өнгө | 436 объект, 4 map дотор шалгасан 885 packed PNG таарсан | Зургийн хэрэглээ, ялгаатай texture ID, файл, пикселийн нийцлийг салгаж тоолох |
| READY | 0, READY ZIP гараагүй | Бодит шалгалтаар баталсан asset бүрийг тусад нь тоолох |

**Хоёр замыг ялгаж ажиллуул.** [Offline индекс](offline-preview-index.md) нь PREVIEW
багцуудын түүхийг хадгалдаг. [Бүрэн сан](complete-library.md) нь `library --profile expanded --complete`
командаар эхээс бие даан үүсэж, шалгалтаа давсан тусдаа WzDiffuse prefab-д
READY олгох боломжтой. Индексийн `ready=0` утга бүрэн сангийн шалгалтын дүнг илэрхийлэхгүй.
`--complete`, тусгаарласан шалгалт, `--resume`, `library-check` аль хэдийн бий.

### V3 төлөвлөхөд давтан шалгасан зүйл

- `b4dbe30` дээр [эхийн сонголт](baseline.json)-ын 77/77 SHA-256 таарсан. Python-ийн
  сонгосон 58 тест (бодит эхийн `NativePrefab` орсон), `examples/static_v2`-ийн 4 тест,
  Rust-ийн geometry HOLD тест тэнцсэн.
  11 тусдаа root-оос 10-д `_MainTex` нь null. Нэг нь hierarchy шалгалт тэнцсэн.
  Материал ба эцсийн сангийн зөвшөөрлийг дараагийн шатанд шалгана.
- Blender 5.3.1 `6dba84d904e6` дээр нэг секундын энгийн 30 ба 60 fps хөдөлгөөнийг шинэ
  24 fps төсөлд Append хийхэд 1.25 ба 2.50 секунд болсон. TrainStation хаалганы
  `train-wagon-door-v2` эх clip-ийн байршлын гурван сувгийг хоосон объект дээр туршсан.
  NLA scale 1 үед 2.50 секунд. Хадгалахаас өмнө 0.4 болгож, шинэ 24 fps төсөлд Append
  хийхэд 1.00 секунд болсон. 121 хугацааны цэгт эхтэй харьцуулсан хамгийн их абсолют
  зөрүү `6.68e-7`. Энэ туршилт зөвхөн байрлалын муруйг хамарсан. Бүтэн хаалга, амьтан,
  материал, map болон 445 файлын давтан шалгалт V3-д үлдэнэ.

## Нийтлэг дүрэм

- [Эх хувилбар](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0)-ыг
  зөвхөн унш. `SOURCE_ROOT` нь `mognol/`-ийн эцэг хавтас. Шалгалтын өмнө, дараа 77 файлыг тулга.
  Эх, хуучин сан, репогоос тусдаа хувийн хавтаст гаралтаа үүсгэ. Тоглоом, Unity Editor, Godot,
  дэлгэцийн бичлэг хэрэггүй. Офлайн үр дүнд `runtime_verified=false` хэвээр байна.
- [V2 гэрээ](dots-v2.md)-ний build, member, тэмдэгтэй PathID, SHA-256, owner, renderer,
  slot ба дараалсан dependency-г хадгал. Нэрээр таах, AI-аар өнгө, текстур, motion нөхөхгүй.
  V1, V2 баримтыг хуучин утгаар нь шалга. Нотолгоо өөрчлөгдвөл хувилбарыг шинэчил.
- Agent 6 нийтлэг CLI, schema, SQLite, catalog, lockfile, нийтлэлийг хариуцна. Бусад агент
  өөрийн модуль, тестээ тусдаа worktree-д өөрчилнө. Бичих cache хуваалцахгүй. Тус бүр
  commit SHA, команд, шалгасан ID, PASS/FAIL/SKIP, хугацаа, дутуу баримтыг өгнө.
- READY зөвхөн сангийн бие даасан шалгалтаар олгогдоно. Хэрэглэж болох хэсэгчилсэн файлд
  PREVIEW, нотолгоо дутуу бол HOLD, техникийн алдаанд FAILED, нөөцөөс хойшилбол
  NOT_RUN_BUDGET өг. Шалгуур сулруулах, төсөвт багтаагүй ажлыг HOLD-д нуухгүй.

## Agent 1

[Prefab шалгалт](dots-scenes-v2.md#isolated-hierarchy-results) · [READY шийдвэр](../game_direct_api/library_admission.py)

```text
Та yesunbileg/GameToBlend-ийн DOTS V3 Agent 1. GDATB дээрх docs/DOTS_TASKS_V3.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v3/01-ready
branch үүсгэ. Эхний бодит READY-г тусдаа WzDiffuse prefab дээр батлахыг хариуц.

1. test_scene_hierarchy.NativePrefab болон prefab-proof-оор 11 root-ийг дахин шалга.
   Эхний owner_id нь 3d291e28bde3ba6db449e989603d5aba37a35b5bbcfdfa0f0673e4399898cd3e.
   Үлдсэн 10 null _MainTex-д цагаан зураг оноохгүй. Scene дэх ижил mesh-д эрх дамжуулахгүй.
2. Одоо байгаа prefab_worker → material_ready → library_admission → library-check замаар
   яв. Шат бүрийн шийдвэр, шалгасан утга ба эхний унасан шалгуурыг ID-тай гарга.
   Эхний туршилтад --complete --profile expanded --max-jobs 1 ашиглаж болно.
   Энэ хязгаар зөвхөн worker-ийн ажлын тоог багасгана.
3. Эхийн жижиг эргэлтийг хадгал. 178 орой, гурвалжны тоо ба дараалал, нэг slot, 2048² DXT1,
   UV, tint, shader pass, sampler, alpha, ар тал, шингээсэн зураг ба CPU өнгийг тулга.
   Skin, morph, motion, шаардлагатай parent эсвэл хүүхэд орхигдоогүйг батал.
4. Хөрвүүлэгч эсвэл шалгагчийн алдааг хамгийн бага дахин үүсгэх тестээр зас. Зөв эхийн
   оронд өөр owner, буруу tint, хуурамч hash, эвдэрсэн UV, дутуу зураг, сольсон receipt
   өгөхөд READY-г татгалзах ёстой. Хуучин PREVIEW-ийн нэрийг солихгүй.

Agent 6-д эхийн ID, шалгалтын баримт, баталгаажсан файлын SHA эсвэл үлдсэн яг шалтгааныг
өг. Эхний prefab тэнцээгүй бол бүх шалгуурыг хэвээр хадгалж дутууг тайлагна.
```

## Agent 2

[Geometry шалгалт](../crates/gda-cli/src/backend/static_packet.rs) · [Texture V2](texture-v2.md)

```text
Та yesunbileg/GameToBlend-ийн DOTS V3 Agent 2. GDATB дээрх docs/DOTS_TASKS_V3.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v3/02-materials
branch үүсгэ. 13 HOLD ба өмнөх өнгөний чанарыг хариуц.

1. Agent 3-аас 449 объектын эх жагсаалт ав. 13 HOLD бүрд owner, renderer, member,
   PathID, mesh, slot, material, shader, texture, дутуу заалт ба шалгасан шалтгааныг ол.
   Жагсаалт алга бол шинэ сонголт, өмнөх 449-ийн батлагдаагүй зөрүүг ялга.
2. Эх холбоос дутуу 12 дээр serialized reference, external file, prefab override,
   material property, dependency дарааллыг дахин тайл. Нэг утгатай эх олдвол хөрвүүл.
   Олон утгатай, хоосон, буруу build-ийн заалтыг тус тусад нь тайлбарла.
3. Хоёр submesh, нэг material тохиолдолд индексийн муж, winding, slot болон renderer-ийн
   эх оноолтыг шалга. Материалыг хоёр дахин хуулах, submesh устгах, slot тооны шалгалтыг
   нийтэд нь сулруулахгүй. Зөв дүрмийг эхээс нотолбол тусдаа шалгагдсан зам нэм.
   Үгүй бол submesh_material_slot_count_mismatch шалтгааныг хадгал.
4. 436 объект, 4 map-ийн өмнөх 885 PNG хэрэглээг боломжтой бүртгэлтэй нь тулга.
   Packed байт, тайлсан pixel, UV0/UV1, color space, alpha, tint, AO, emission ба
   material node холбоосыг шалга. RGB абсолют зөрүү < 1e-5 шалгуурыг хадгал.
   Ижил хэмжээтэй буруу зураг, солигдсон slot, дутуу submesh-ийг татгалзах тест нэм.

Agent 3, 5, 6-д сэргэсэн болон үлдсэн ID, нөлөөлсөн байрлал, материалын баталгааг өг.
Хаалганы 2 packed texture-г өмнөх 885-ын тоонд шууд нэмж болохгүй.
```

## Agent 3

[Offline индекс](offline-preview-index.md) · [Нэгтгэсэн сан](complete-library.md)

```text
Та yesunbileg/GameToBlend-ийн DOTS V3 Agent 3. GDATB дээрх docs/DOTS_TASKS_V3.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v3/03-inventory
branch үүсгэ. Хуучин үр дүнг давтан шалгах, бүх ажлыг тоолох, хурд, сэргээхийг хариуц.

1. Эхлээд өмнөх roster, индекс, batch, receipt, .blend болон 13 HOLD-ийн эх бүртгэлийг
   олж hash-аар тулга. Agent 2-т сонголтын ID, 4-т motion, 5-д map-ийн ID-г өг.
   Дутуу бол олдсон хэсгийг баталж үлдсэнийг эхээс дахин үүсгэ. Шинэ үр дүнг өмнөх
   файлтай тулгаагүй үед түүхэн 445-ыг баталгаажсан гэж тоолохгүй.
2. Offline индексэд 32 хүртэл мөртэй багц, baseline болон previous SHA-г хадгал.
   TrainStation хаалгыг renderer ID, clip, receipt, readback, SHA-аар тулга. Нэг шинэ
   түлхүүртэй, бүх баримт тэнцсэн үед л 446 болно. Хуучин map revision, fps хувилбар,
   alias, controller-ийн давталт нь нэмэлт asset үүсгэхгүй. Давхар оруулсан багцыг илрүүл.
3. Offline индекс болон library.db-ийг build, kind, эх ID, dependency-гаар тулгаж,
   зөвхөн нэг талд байгаа, хоёр талд таарсан, өөр хувилбартай мөрүүдийг гарга.
   --complete --profile expanded горимоор бүх дэмжигдсэн ажлыг оролд. 449-ийн сонголт
   нийт хүрээг хязгаарлахгүй. Шинэ ажлыг баталгаатай dependency, нээгдэх байрлалын
   тоогоор эрэмбэл. Бэлэн mesh, texture, packet-ийг hash таарсан үед дахин ашигла.
4. --resume-ийг тасарсан процесс, дутуу бичлэг, буруу cache, солигдсон build, өөр fps
   дээр шалга. Цэвэр болон үргэлжлүүлсэн үр дүнгийн ID, холбоос, төлөвийг тулга.
   1/3/4 worker-т ижил багцаар cold/warm хугацаа, p95, эхний файл, RAM, диск, файл/сек
   хэмж. Бүрэн сан ба дараах дахин шалгалтын хугацааг салга.

Agent 6-д эхийн тоо, оролдлого, ялгаатай asset, placement, шинээр сэргэсэн ID, хувилбар,
холбоосгүй мөр, шалгаагүй түүхэн файлын тоог тусад нь өг. Түүхий индекс READY олгохгүй.
```

## Agent 4

[Action үүсгэгч](../adapters/blender/rig_source.py) · [Rig V2](rig-source-v2.md) · [Append шалгагч](../adapters/blender/offline_preview_readback.py)

```text
Та yesunbileg/GameToBlend-ийн DOTS V3 Agent 4. GDATB дээрх docs/DOTS_TASKS_V3.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v3/04-playback
branch үүсгэ. Дүр, хөдөлгөөнт эд зүйл ба map доторх Action-ийн бодит хугацааг хариуц.

1. Эхлээд 24 fps төслийн алдааг давтах тест нэм. Хуучин шалгагч эхийн fps-ийг төслийн
   fps дээр бичдэг. V3 шалгалтад очих төслийн fps ба fps_base-ийг Append-ээс өмнө
   тогтоож, дараа нь өөрчлөгдөөгүйг батал. Эхийн fps-тэй хуучин тестийг хадгал.
2. --target-fps горимд source_fps, stop_seconds, Action, F-curve, Bezier handle, slot
   ба clip ID-г хадгал. NLA strip бүрийн scale = (fps / fps_base) / source_fps.
   Эхлэх frame-ийг хадгалж, төгсгөлийг start + stop_seconds × (fps / fps_base) гэж
   шалга. Subframe-ийг бүхэлчилж болохгүй. Дахин ажиллуулахад давхар масштаблахгүй.
   rig_portable, verify_rig, rigid_blender, scene_rig, offline_preview_readback дотор
   эх файлыг нээх болон өөр fps-тэй төсөлд Append хийх шалгалтуудыг тусгаарла.
   Эх болон зорилтот цагийн утгыг receipt-д холбож, хуучин scale=1 шалгалтыг хувилбараар ялга.
3. Тусдаа амьтан, garage slider gate, Desert болон TrainStation хаалга, map-ийн
   хөдөлгөөнд нэг дүрэм хэрэглэ. 30 ба 60 fps эхийг хамтад нь Append хий. Олон take
   солиход unkeyed TRS, morph, NLA mute, Action slot, parent болон key засварлах боломжийг хадгал.
   TrainStation-ийн sibling, controller positions [0,1], ганц Action, хоёр packed зураг
   хэвээр байна. Нэг секундын хаалга 24 fps-д frame 1-ээс 25 хүрнэ.
4. 24, 25, 30, 60, 24000/1001, 30000/1001 тус бүрд таарах санг хадгалж, шинэ төсөлд
   энгийн Append, edit, save, reopen хий. Эх секунд бүрийн шалгах цэгүүд, хагас frame,
   төгсгөлд scalar, bone, world matrix, vertex-ийг тулга. Хаалганы 121 цэгийг бүгдийг шалга.
   Нэг scale дутуу, давхар scale, буруу fps_base, солигдсон clip-ийг тестээр барь.

Agent 5, 6-д нийтлэг хугацааны функц, шинэ receipt, гүйцэтгэлийн үр дүнг өг. Стандарт
Append очих төслийн fps-ийг автоматаар танина гэж амлахгүй. Embedded script бүү нэм.
```

## Agent 5

[Scene V2](dots-scenes-v2.md) · [Map-ийн бие даасан шалгагч](../adapters/blender/offline_map_readback.py)

```text
Та yesunbileg/GameToBlend-ийн DOTS V3 Agent 5. GDATB дээрх docs/DOTS_TASKS_V3.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v3/05-maps
branch үүсгэ. Map-ийн эх холбоос, гэрэл, LOD ба байрлалыг хариуц.

1. Өмнөх дөрвөн map-ийн нэр, scene ID, нийт ба баталгаатай renderer-ийг Agent 3-ын
   бүртгэлээс ол. Хуучин оношилгооны 4 жишээг багцтай андуурахгүй. Өмнөх placement,
   mesh болон эрэмбэлсэн material ID-г хадгал. Ижил denominator, өссөн coverage,
   previous SHA-г тулгаж шинэ revision үүсгэ. Өмнөх файлыг өөрчлөхгүй.
2. Тус бүрд root хүртэлх parent, child, active төлөв, pivot, local/world matrix, instance,
   сөрөг scale, override, lightmap, probe, LODGroup ба гэрлийн эх ID-г бүртгэ.
   Parent тасарсан, давхардсан, буруу материалтай, өөр LOD-оос зээлсэн мөрийг илрүүл.
   Standalone-ийн байрлалын засварыг map руу хуулж болохгүй.
3. Хамгийн цөөн батлагдаагүй холбоостой map-аас эхэл. Light-ийн төрөл, өнгө, хүч,
   чиглэл, хүрээ, bake төлөвийг эхтэй тулга. LOD түвшин бүрийг тусдаа collection-д
   хадгалж, босго ба renderer бүрийг тулга. Fixed LOD 0 болон тоглоомын runtime
   шилжилтийг ялга. Гэрэл эсвэл динамик төлөвийг нотолж чадаагүй бол шалтгааныг гарга.
4. Agent 2-ын material, Agent 4-ийн хугацааны замыг ашиглаж TrainStation-ийн хаалгыг
   яг эх parent дор нэг удаа холбо. Scene-д давхар mesh үүсгэхгүй. Append ба reopen үед
   world position, UV, mesh, Action, цаг, гэрэл, LOD-г шалга. 50 scene, 117,268 байрлал,
   141,080 Transform-ийн бүртгэлийг тулгаж, үлдсэн бүх дэмжигдсэн байрлалыг ажиллуул.

Agent 6-д map бүрээр нийт, шинээр сэргэсэн, үлдсэн байрлал, батлагдаагүй parent, гэрэл,
LOD, motion-ийн тоо ба ID-г өг. Шаардлагатай нэг хэсэг дутуу map PREVIEW хэвээр байна.
```

## Agent 6

[Сангийн шалгалт](complete-library.md#verify-and-use) · [Тусгаарлах орчин](../game_direct_api/library_isolation.py)

```text
Та yesunbileg/GameToBlend-ийн DOTS V3 Agent 6. GDATB дээрх docs/DOTS_TASKS_V3.md-ийг
бүтнээр унш. Эхэнд нь нийтлэг интерфейс, төгсгөлд нь нэгтгэл, шалгалт, багцыг хариуц.

1. Энэ файлыг агуулсан origin/GDATB-ийн SHA-г тэмдэглэж dots-v3/integration үүсгэ.
   Эхний commit-д зорилтот fps, эх ба гаралтын ID, төлөв, receipt, нийцлийн жишээ,
   эерэг ба сөрөг тестийг оруул. Бусад таван агент авах боломжтой commit SHA-г өг.
2. library --complete-д --target-fps сонголт нэм. Өгөөгүй үед хуучин ажиллагаа хэвээр.
   Эерэг бүхэл эсвэл N/D утгыг хураасан бутархайгаар хадгал. Тэг, сөрөг, NaN,
   хуваарь 0, Blender-д илэрхийлэх боломжгүй утгыг эхлэхээс өмнө татгалз.
   Хугацааны cache ба receipt-д source_fps, target_fps, start, stop, scale, clip ID
   болон recipe хувилбарыг холбо. FPS солигдоход static ажлыг дахин ажиллуулахгүй.
   Төслийн хурдтай таарах Collection-ийг Append хийхээр заа. Дан Action-ийн эх key
   болон NLA-аар тохируулсан Collection-ийн хугацааг хэрэглэгчид ялгаж харуул.
3. 1 → 2 → 3 → 4 → 5 дарааллаар нэгтгэж, алхам бүрд regression test ажиллуул.
   Бүхлээр нь эхээс үүсгэх замд хөдөлгөөнт эд зүйлийн баталгаатай багцыг холбо.
   Offline индекс, v1/v2 DB, CLI, Local HTTP API-г унших нийцлийг хадгал. V2-ийн
   ready=0 шаардлагыг хуучин баримтад мөрд. Шинэ төрөлд READY олгохын өмнө тухайн
   төрөлд тусдаа шалгагч, эвдсэн баримтын тест, бүрэн нотолгоо шаардана.
4. Цэвэр санг эхээс үүсгэ. Тусгаарлагдсан Blender-д эх, cache, review, staging-ийн
   бодит файлыг уншиж чадаагүйг бүртгэ. Reopen, Append, edit, save, reopen, дахин
   хайлт, catalog, SHA-256, SQLite, гадаад холбоос ба хувийн замын шалгалт хий.
   Нийтлэгдсэн өмнөх санг шинэ шалгалт дуустал хэвээр үлдээ.
5. READY ZIP хийх нөхцөлийг доорх хэсгээр мөрд. Хэрэглэгчид тайлагнахдаа бодитоор
   шалгасан READY, PREVIEW, HOLD, FAILED, NOT_RUN_BUDGET, бүрэн ба хэсэгчилсэн map,
   эх clip ба fps хувилбарын тоог салга. 445, 446-ын аль нь батлагдсаныг ID-аар тайлбарла.

Хялбаршуулсан тест, mock эсвэл нэг амжилттай файл бүх сангийн баталгаа болохгүй.
Нэгтгэсэн commit, давтах команд, PASS/FAIL/SKIP, үлдсэн асуудал, багцын SHA-г хүлээлгэн өг.
```

## Шалгах команд ба хүлээн авах нөхцөл

**Одоогийн суурь.** [Орчны заавар](complete-library.md#before-exporting)-аар Linux, Blender
5.3.1, `bwrap`, SQLite, `zstd`, `prlimit`, Rust, Python 3.11+ болон codec-ийг бэлтгэ.
`SOURCE_ROOT`, `BLENDER`, `GDATB_CODEC_PYTHON`-ийг бодит замд тохируул. `LIBRARY` нь
шинэ хувийн зам байна. Репогийн үндсээс ажиллуул.

```bash
export SOURCE_ROOT BLENDER GDATB_CODEC_PYTHON LIBRARY
cargo build --release --locked -p gda-cli
export GDATB_BINARY="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
export GDATB_TEST_SOURCE="$SOURCE_ROOT" GDATB_SCENE_BINARY="$GDATB_BINARY"
cargo test --locked -p gda-cli geometry_holds_report_the_failing_condition_without_changing_acceptance
PYTHONPATH="$PWD/tests:$PWD" python3 -B -m unittest \
  test_rigid_prop test_offline_preview_index test_library_complete \
  test_library_admission test_material_ready test_scene_hierarchy test_offline_scene_source
```

**V3 хэрэгжсэний дараа** шинэ 24 fps төслийн үндсэн санг дараах командаар үүсгэнэ.
`--target-fps` нь V3-д нэмэх сонголт. Нэг гаралт нэг зорилтот fps-тэй байна. Сангийн
тайлбар, хөдөлгөөнт asset-ийн tag-д fps-ийг харуул. Эхийн цаг, зорилтот цаг, хэрэглэх
төсөл нь ялгаатай байвал тохирох хувилбарыг дахин гаргах заавар өг.

```bash
python3 -B -m game_direct_api library --source "$SOURCE_ROOT" \
  --output "$LIBRARY" --complete --profile expanded --target-fps 24
GDATB_ISOLATED_AUDIT=1 python3 -B -m game_direct_api library-check "$LIBRARY" --blender "$BLENDER"
python3 -B -m game_direct_api library-search "$LIBRARY" Packed --limit 10
```

`GDATB_ISOLATED_AUDIT=1`-ийг эх, review, cache бүхий үүсгэгч орчинд ажиллуул.
Зөөсөн хуулбарыг дахин шалгахад `library-check`-ийг уг хувьсагчгүй хэрэглэ.
Материалын сөрөг тестэд `PREFAB_CHECK`-ийг шалгасан `asset.blend`, `proof.json`,
`evidence.json` агуулсан хувийн хавтас руу заа.

```bash
cargo test --workspace --locked --all-targets --no-fail-fast -- --test-threads=1
cargo test --release --locked -p gda-cli -- --ignored --test-threads=1
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s examples/auto_export -v
python3 -B -m unittest discover -s examples/static_v2 -v
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 \
  --python-exit-code 91 --python tests/test_blender_material.py
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 \
  --python-exit-code 91 --python tests/test_blender_material_v2.py -- "$PREFAB_CHECK"
```

### Хүлээлгэн өгөх шалгуур

- [ ] 77 эх файл өөрчлөгдөөгүй. 449-ийн сонголт, 13 HOLD, 445 ба хаалганы түүхэн
      тоонуудыг сэргээсэн эсвэл тулгах боломжгүй хэсгийг яг тэмдэглэсэн. Баталгаажаагүй
      түүхэн тоог шинэ PASS-д оруулаагүй.
- [ ] 24 fps төсөлд 30 ба 60 fps эхийг хамтад нь Append хийсэн. Зургаан зорилтот
      хурдыг бодит asset дээр шалгасан. Action засварлах боломжтой, эхийн хугацаа хэвээр.
- [ ] Бодит эхийн дор хаяж нэг asset READY шалгалтыг бүрэн давсан. Үгүй бол энэ зорилт
      биелээгүйг тайлагнаж эхний унасан шалгалтыг хавсаргасан. Дутуу map-ууд PREVIEW.
- [ ] Бүрэн ажиллуулалтад `bounded=false`, `all_supported_attempted=true` байна.
      Бүх ажлын төрөлд `FAILED=0`, `NOT_RUN_BUDGET=0`. Техникийн алдаа, алгассан тест,
      хамраагүй төрөл бүрийг тусад нь шалгасан. Хугацаа, RAM, дискний хэмжилттэй.
- [ ] **READY ZIP** зөвхөн баталгаажсан READY файлтай, тусдаа цэвэр сангаас үүснэ.
      Уг дэд санд таарсан catalog, dependency, receipt, индекс, checksum-ийг дахин үүсгэ.
      ZIP-ийг шинэ хавтаст задлан бүх файлыг шалгаж, шинэ Blender-д Append, засвар,
      хадгалалт, дахин нээлтийг давт. READY 0, дутуу нотолгоо эсвэл алдаатай багцад
      READY ZIP гаргахгүй. PREVIEW, эх өгөгдөл, cache, хувийн логийг ZIP-д хийхгүй.

`GDATB` руу код, тест, баримт л оруул. Тоглоомын asset, `.blend`, ZIP-ийг хувийн гаралтад
үлдээ. Нэгтгэхийн өмнө remote-ийн шинэ өөрчлөлтийг тулгаж, зөрвөл дахин нэгтгэн шалга.
`git merge-base --is-ancestor origin/GDATB HEAD`, `git diff --check`, ажлын мод болон
push хийсний дараах remote SHA-г баталгаажуул. `main`-ийг өөрчлөхгүй, force-push хийхгүй.
