# GDATB · DOTS V2 — Blender Creator Library-г дуусгах зургаан даалгавар

> **Дараагийн ээлжийн [DOTS V3 даалгавар](DOTS_TASKS_V3.md) бэлэн.**
> Эхлээд [Agent 6](DOTS_TASKS_V3.md#agent-6)-гийн блокийг өг. Доорх V2 төлөвлөгөөг түүх болгон хадгалав.

Хэрэглэгч эх хавтсаа сонгоод нэг командаар ажиллуулна. GDATB офлайн горимд эх өгөгдлийг
уншиж, Blender Asset Browser-оос хайж, шинэ төсөлд Append хийгээд засварлаж болох сан үүсгэнэ.
Хэрэглэгч тоглох, дэлгэц бичих, Unity Editor эсвэл Godot ажиллуулах шаардлагагүй.

**Эхлээд [Agent 6](#agent-6)-гийн блокийг хуулж өг.** Нийтлэг интерфейсийн commit бэлэн
болмогц SHA-г нь 1–5-р агентуудад өөрсдийнх нь блоктой хамт өг. Тэд зэрэг ажиллана.
Agent 6 эцэст нь нэгтгэл, бүрэн экспорт, бие даасан шалгалтыг хариуцна.

| Хуулах даалгавар | Хүлээлгэж өгөх үр дүн | Branch |
|---|---|---|
| [Agent 6](#agent-6) | Нийтлэг интерфейс, нэг команд, READY шалгалт, нэгтгэл | `dots-v2/integration` |
| [Agent 1](#agent-1) | Texture тайлалт, формат сонголт, баталгаатай cache | `dots-v2/01-textures` |
| [Agent 2](#agent-2) | Material, shader, UV, Blender node ба өнгөний баталгаа | `dots-v2/02-materials` |
| [Agent 3](#agent-3) | Бүх scene-ийн static экспорт, хурд, тасарсан ажлыг үргэлжлүүлэх | `dots-v2/03-performance` |
| [Agent 4](#agent-4) | Дүр, яс, жин, morph, эх Action | `dots-v2/04-animation` |
| [Agent 5](#agent-5) | Газрын зураг, шатлал, байрлал, LOD ба dependency | `dots-v2/05-scenes` |

## Харьцуулах суурь

[Эхний ээлжийн тайлан](dots-integration.md) болон
[`11c99fd`](https://github.com/yesunbileg/GameToBlend/commit/11c99fd9ecb08e4789aa7e4db1b817c70f3b9cea)
дээрх кодыг суурь болго. Доорх тоонууд эхний ээлжийн хэмжилт. V2-д дахин хэмжинэ.

| Хүрээ | Баталгаажсан үр дүн | V2-д шалгах зүйл |
|---|---|---|
| Blender сан | 185 PREVIEW, 0 READY. Дахин шалгасан 185/185 | 179 объект, 4 дүр, 2 хэсэгчилсэн map-ийн чанарыг хадгалж, шаардлага хангасан бүх файлыг READY болгох |
| Static | 721 байрлал, 179 хувилбар, 178 ялгаатай mesh | `expanded` шинжилгээнд нийт 33,472 байрлал, 1,232 хувилбар илэрсэн. Бүгдийг бодитоор оролдох |
| Texture | 674-өөс 661 шууд, 8 Crunch-ийг баталгаатай нэмэлт блокоор тайлсан | 669-ийн тайлалтыг автоматжуулж, өгөгдөлгүй 5 эхийн холбоосыг нягтлах |
| Material | 953-аас 13 тохиргоог хянасан. 383 shader бүртгэлтэй | 12 саарал сорьц, 3 AO зөрүү, 16 олон slot-той renderer-ээс эхлэх |
| Дүр | 555 Avatar-аас 4, 2,538 clip-ээс 2 ялгаатай эх хөдөлгөөн | 609 Controller болон эхийн холбоосоор бүх нийцтэй хөдөлгөөнийг олох |
| Scene | 50 scene, 48 нь renderer-тэй. 117,268 байрлал, 141,080 Transform | Бүх scene-ийг шалгаж, байрлал бүрийн үр дүнг тайлагнах |

1,232 хувилбарт өмнөх 179 орсон. Байрлал, давтан ашигласан холбоос, ялгаатай mesh, экспортолсон
файл, READY тоог тусад нь гарга. Map дотор орсон объектыг давхар тоолохгүй.

## Хамтын ажиллагаа

- Нэгтгэгч `origin/GDATB`-ийн бүтэн SHA-г тэмдэглэнэ. Эхний commit-д [v1 интерфейс](dots-v1.md)
  дээр суурилсан өргөтгөл, жишээ оролт, гаралт, хуучин сан унших тест оруулна. Нийтлэг CLI,
  SQLite, schema, workspace dependency болон `Cargo.lock`-ийг Agent 6 хариуцна.
- 1–5 тус бүр нийтлэг commit-оос тусдаа worktree эсвэл clone үүсгэнэ. Өөрийн модуль, тест,
  тайлангаа хариуц. Нэг output эсвэл бичих эрхтэй cache хуваалцахгүй. Нэг машин дээр хурд
  хэмжихдээ өөр хүнд ажил давхар ажиллуулахгүй.
- Бусад агентын код бэлэн болох хүртэл нийтлэг жишээгээр интерфейсээ шалга. Нэгтгэхдээ
  Agent 1-ийн texture-г 2-т, 1 ба 2-ын үр дүнг 3-т, 3 ба 4-ийн гаралтыг 5-д дамжуулж
  бодит эхээр дахин шалга. Жишээний тэнцсэн дүнг бодит экспортын тоонд оруулахгүй.
- [Source `7434ed2`](https://github.com/yesunbileg/Source/tree/7434ed26b262e759e3f68fed759dfc77f2ca73c0)
  хувилбарыг зөвхөн унш. `SOURCE_ROOT` нь `mognol/`-ийн эцэг хавтас. [77 эх файл](baseline.json)-ын
  зам, хэмжээ, SHA-256-ийг эхлэх болон дуусахад тулга. Гаралтыг репо болон эхээс тусдаа хадгал.
- ID-д `game_id`, `build_id`, `source_sha256`, serialized member, тэмдэгтэй 64 битийн `path_id`
  ашигла. JSON-д PathID-г аравтын мөрөөр дамжуул. Owner, renderer, slot, dependency-г эхийн
  холбоосоор тогтоо. Ижил нэрээр тааруулах, өнгө, хөдөлгөөн, дутуу өгөгдлийг AI-аар зохиохгүй.
- Өөр төслөөс хэрэгтэй алгоритм, тестийн санааг сонгож, лиценз, үнэн зөв байдал, гүйцэтгэлийг
  шалга. Хуучин төслийг бүхэлд нь импортлохгүй. Rust-аар өгөгдөл уншиж, Blender-ийн Python
  интерфейсээр засварлах боломжтой объект үүсгэ. Одоогийн Local HTTP API хэвээр ажиллана.
- Агент бүр commit SHA, ажиллуулсан команд, хэмжилт, PASS/FAIL/SKIP, үлдсэн шалтгаан,
  дахин шалгах эх ID-г Agent 6-д өг. Git-д тоглоомын файл, `.blend`, texture, cache, хувийн
  замтай лог, нууц мэдээлэл оруулахгүй. `main` дээр ажиллахгүй, force-push хийхгүй.

## Agent 1

[Texture-ийн хэмжилт ба decoder](texture-engine.md) · [Crunch шалгалтын өгөгдөл](texture-crunch-v1.json)

```text
Та yesunbileg/GameToBlend төслийн DOTS V2 Agent 1. GDATB дээрх docs/DOTS_TASKS_V2.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v2/01-textures
branch үүсгэ. Rust decoder, texture файлын формат, дахин ашиглах cache-ийг хариуц.

1. 674 Texture2D бүрийн inline/streamed payload, offset, хэмжээ, mip-ийг шалга.
   8 Crunch-ийн 22 mip-ийг одоогийн баталгаатай замаар автоматжуул. Хоосон 5 эхийн
   stream болон reference-ийг мөрд. Өгөгдөл олдохгүй бол эх ID, шалтгаантай HOLD үлдээ.
2. BC7, BC6H, DXT1/5, RGBAHalf, HDR, alpha, color space, мөрийн чиглэлийг хараат бус
   тайлалттай тулга. BC7-ийн босоо эргэлтийг Agent 2-той тохирч ганц удаа зас.
3. Ижил texture, ижил материал дээр DDS болон PNG/EXR-ийг Blender 5.3.1-д нээж,
   pack, save, reopen, Append хий. Өнгө, alpha, UV болон shader-ийн сорьц тэнцсэн
   замуудаас cache-гүй ба cache-тай нийт хугацаагаар сонго. DDS өнгө зөрсөн эсвэл
   нээгдээгүй бол баталгаатай SDR PNG, HDR EXR-г хэрэглэ. Эх шахсан байтыг тусад нь хадгал.
4. Agent 2, 3-д texture ID, payload hash, mip, хэмжээ, encoding, alpha, color space,
   мөрийн чиглэл, хувиргалтын хувилбар, output hash өг. Өөр role-той нэг texture-д
   буруу color space дахин ашиглах, эвдэрсэн cache, дутуу блокийн тест нэм.

Тайлагнахдаа тайлсан, Blender-д таарсан, эцсийн материалд орсон тоог тусад нь өг.
```

## Agent 2

[Shader, UV, slot-ын нотолгоо](dots-materials.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS V2 Agent 2. GDATB дээрх docs/DOTS_TASKS_V2.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v2/02-materials
branch үүсгэ. Материалын холбоос, Blender node, shader-ийн бие даасан шалгалтыг хариуц.

1. Эхний 179 объектын Reports/color.json дахь neutral_only 12 ID-г өргөтгөсөн экспортын
   өмнө шалга. Тайлан байхгүй бол --profile all горимоор шинэ санд дахин үүсгэ.
   Эхийн UV, пиксел, tint, emission болон бодит Blender сорьцыг тулгаж
   эхээсээ саарал, хөрвүүлэлтийн алдаа, баталгаа дутуу гэж тусад нь тайлагна.
2. 953 material, 383 shader-ийг hash, pass, property, ашигласан байрлалаар бүлэглэ.
   Хамгийн олон байрлалыг нээх баталгаатай хувилбаруудаас эхэл. WzDiffuse, WzCoreWar,
   NoFog, AO болон static-slots дэмжлэгийг ердийн экспорттой холбо.
3. UV0/UV1, tiling, offset, wrap, normal, emission, alpha, tint, culling, slot дараалал,
   polygon material index-ийг эхтэй тулга. Agent 1-ийн чиглэлийн засварыг UV transform-ын
   дараа wrap-аас өмнө нэг удаа хий. AO-ийн гурван BC7 mesh дээр UV1-ийн нарийвчлал,
   интерполяц ба sampling-ийг салгаж шалга. UV0-оор орлуулахгүй.
4. Олон slot-той 16 renderer-ийг тус бүрд нь шалга. Баталгаагүй нэг slot байвал бүтэн
   материал гэж зөвшөөрөхгүй. Буруу texture, slot солигдох, дутуу tint, буруу UV,
   ар талын өнгөний тест нэм. Одоо байгаа RGB абсолют алдаа < 1e-5 шалгуурыг хадгал.

Agent 3, 5, 6-д material, shader hash, slot, texture ID, UV, node холбоос, CPU сорьц,
дэмжигдсэн хүрээ, HOLD шалтгааныг дамжуул. Эхний READY-д WzDiffuse-ийн бүрэн нотолгоо өг.
```

## Agent 3

[Batch ба хурдны хэмжилт](../examples/auto_export/MEASUREMENTS.md) · [Native worker](static-worker.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS V2 Agent 3. GDATB дээрх docs/DOTS_TASKS_V2.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v2/03-performance
branch үүсгэ. Static экспортын дараалал, worker, cache, тасарсан ажлыг үргэлжлүүлэхийг хариуц.

1. Нэг Rust индекс ашигла. Одоо байгаа --profile expanded-аар 33,472 боломжит байрлал,
   1,232 хувилбарыг дахин тоол. Өмнөх 721 байрлал, 179 хувилбарын үр дүнг тулга.
   Agent 2-ын 12 сорьцын шалгалтын дараа --max-jobs 1 горимоор турш. Амжилттай бол
   --max-jobs сонголтыг хасаж бүрэн багцыг ажиллуул. RAM, дискний хяналтыг хэвээр үлдээ.
2. Mesh, texture, material болон хувилбарын давхардлыг эх ID, дараалсан dependency hash,
   shader, slot, UV, хувиргалт, Blender ба хөрвүүлэгчийн хувилбараар шалга. Байрлал бүрийн
   эх холбоосыг хадгал. Agent 5-д дахин ашиглах баталгаатай packet өг.
3. CPU, сул RAM, дискээр 1–4 worker сонго. Хэрэглэгчийн --workers хязгаарыг мөрд.
   --resume үед дууссан ажлын receipt, checksum, оролтыг дахин баталгаажуул. Хагас бичсэн
   файлыг дахин үүсгэ. Нийтлэгдсэн өмнөх санг шинэ шалгалт дуустал хэвээр хадгал.
4. Процесс таслах, диск дүүрэх, cache гэмтэх, эх эсвэл recipe өөрчлөгдөхөд турш.
   Үргэлжлүүлсэн болон цэвэр ажиллуулсан сангийн ID, холбоос, QA үр дүнг тулга.
   1, 3, 4 worker дээр ижил багцаар cache-гүй болон cache-тай хурд, p95, оргил RAM,
   диск, эхний файл хүртэлх хугацаа, файл/сек хэмж.

Өмнөх 523.323 сек нь 3 worker, 179 шинэ объект, бэлэн 4 дүр ба 2 map импортолсон хугацаа.
Үүнийг ижил ажлаар харьцуул. Бүрэн шинээр үүсгэх болон эцсийн QA хугацааг тусад нь өг.
```

## Agent 4

[Дүр ба Action-ийн эх баримт](rig-source.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS V2 Agent 4. GDATB дээрх docs/DOTS_TASKS_V2.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v2/04-animation
branch үүсгэ. Native rig, skin, morph болон засварлах боломжтой Action-ийг хариуц.

1. 555 Avatar, 2,538 AnimationClip, 609 Controller-ийг шалга. Animator, controller override,
   hierarchy, binding болон эх ID-аар нийцтэй хослолуудыг ол. Нэр төстэй эсвэл олон утгатай
   холбоосыг таахгүй. Тохирохгүй clip бүрийн шалтгааныг бүртгэ.
2. Ясны дараалал, parent, bind pose, skin weight, morph, root motion, interpolation,
   frame rate болон хугацааг эхтэй тулга. Зөв холбоос бүрийг автоматаар хөрвүүл.
   Asset Browser-оос ажилладаг rig, Action болон тэдгээрийн хамаарлыг хадгал.
3. Rusty, Ruby (Springfield), GenericMan A, Worm-ийг дахин шалга. rig-local-2-ын
   tint, ар тал, packed texture, материалын шалгалтыг шинэ дүр бүрд хэрэглэ.
   Хуучин rig-local-1 багц таарвал эхээс нь дахин үүсгэ.
4. Шинэ Blender процессоор reopen болон Append хийж эхлэл, төгсгөл, бүтэн болон хагас
   frame дээр bone, орой, morph, root motion-ийг эх тооцоотой харьцуул. Буруу bind,
   clip, жин, тасарсан hierarchy-г илрүүлэх тест нэм. Эхний 86 bind, 20,230 skin record,
   14 morph-ийн шалгалтыг хадгал.

Agent 5-д эх байрлалтай холбох root, Agent 6-д Avatar, Controller, clip, renderer,
mesh-ийн шууд ID болон receipt өг. Ялгаатай clip ба дахин ашигласан тоог тусад нь өг.
```

## Agent 5

[Scene экспорт](dots-scenes.md) · [Байрлалын хамрах хүрээ](dots-scene-coverage.md)

```text
Та yesunbileg/GameToBlend төслийн DOTS V2 Agent 5. GDATB дээрх docs/DOTS_TASKS_V2.md-ийн
нийтлэг дүрэм, эцсийн шалгалтыг унш. Agent 6-ийн нийтлэг commit-оос dots-v2/05-scenes
branch үүсгэ. Scene, hierarchy, placement, instance, LOD болон map-ийг хариуц.

1. Бүх 50 scene, 117,268 renderer байрлал, 141,080 Transform-ийг дахин шалга.
   TrainStation 372/1,762, FiveAvenue 238/6,456-аас эхэл. Өмнө нь оролдоогүй 11 ба
   132 байрлалыг ажиллуул. Mesh байхгүй 6, material байхгүй 2 холбоосыг эхээс мөрд.
2. Agent 2, 3-ын шалгасан packet-ийг ашигла. Parent-child, pivot, local/world transform,
   instance, material override, идэвхтэй төлөв ба LOD бүлгийг хадгал. Ижил mesh-ийг
   Blender дотор хуваалцаж, өөр material-ийг объектын slot-оор ялга. Agent 4-ийн rig-ийг
   эх Transform-д нэг удаа холбо. Тогтмол LOD 0-ийг тусад нь тэмдэглэ.
3. Үлдсэн бүх scene-ийг боловсруул. Renderer-гүй level0, level1-ийг тайланд бүртгэ.
   Reopen, Append бүрд world-space орой, parent, матриц, material, байрлалын тоог эхтэй
   тулга. Давхар Transform, тасарсан parent, буруу instance, алга болсон slot-ын тест нэм.
4. Static READY нэр дэвшигч бүрд эх root, бүх хүүхэд, шаардлагатай компонент, dependency,
   skin, morph, motion байгаа эсэхийг шалгасан баримт өг. Хараахан уншаагүй компонентыг
   байхгүй гэж үзэхгүй. LOD, гэрэл эсвэл бусад шаардлагатай хэсэг дутуу map-ийг
   PREVIEW-д үлдээ.

Agent 6-д scene бүрийн тайлан, collection, placement ID, давтан холбоос, LOD, дутуу
dependency ба HOLD шалтгааныг өг. Нэг байрлалыг олон удаа тоолохгүй.
```

## Agent 6

[Creator Library](creator-library.md) · [Одоогийн төлөв тогтоох код](../game_direct_api/library_gate.py)

```text
Та yesunbileg/GameToBlend төслийн DOTS V2 Agent 6. GDATB дээрх docs/DOTS_TASKS_V2.md-ийг
бүтнээр унш. Нэгтгэл, Creator Library, CLI, SQLite, нийцэл, READY ба эцсийн QA-г хариуц.

1. origin/GDATB-ийн энэ төлөвлөгөөг агуулсан commit-оос dots-v2/integration үүсгэ.
   Нийтлэг schema, эх ID, dependency, шалгалтын баримт, статусын интерфейс, амжилттай ба
   алдаатай жишээ, v1 нийцлийн тестийг эхэлж commit хий. SHA-г Agent 1–5-д өг.
2. library --complete сонголт нэм. Rust индексээс объект, дүр, хөдөлгөөн, map-ийн ажлыг
   автоматаар гаргаж шалга. --rig-report, --scene-report-ийг гараар бэлтгэх шаардлагыг
   бүрэн горимд арилга. Хуучин CLI, Local HTTP API, v1 санг унших боломжийг хадгал.
   library.db-д эх ID, шууд dependency, Avatar, clip, shader, placement, receipt-ийг холбо.
   Хайлт, tag, catalog болон Asset Browser-оос Append хийх ажиллагааг шалга.
3. WzDiffuse-ийн эхээр бүрэн нотлогдох static хувилбараас READY шалгагчийг эхлүүл.
   Хуучин PREVIEW дүрмийг хадгал. Worker-ийн READY мэдэгдэл, бүх flag үнэн, хуулсан
   receipt эсвэл өөр хувилбарын hash-аар READY өгөхгүй. Доорх бүх шалгуурыг бие даан
   баталгаажуул. Дүр, map-д тухайн төрөлд шаардлагатай бүрэн нотолгоо шаардана.
4. Агентуудын commit-ийг 1 → 2 → 3 → 4 → 5 дарааллаар нэгтгэ. Алхам бүрд нийцлийн
   тест ажиллуул. Жижиг туршилтын дараа дэмжигдсэн бүх ажлыг дуустал үргэлжлүүл.
   FAILED болон NOT_RUN_BUDGET бүрийг дахин ажиллуулж шалтгааныг шийд.
5. Шинэ замд гаргасан санг тусгаарласан Blender орчинд бүхэлд нь дахин шалга.
   Зөвхөн баталгаажсан үр дүнг нийтэл. Сан эвдэрсэн, өөр build, сольсон receipt,
   symlink, алга болсон texture, гаднын зам, хуурамч READY-г илрүүлэх тест нэм.

Эцсийн тайландаа суурь ба шинэ SHA, орчин, команд, тест, coverage, хурд, нөөц,
READY/PREVIEW/HOLD/FAILED/NOT_RUN_BUDGET тоо, үлдсэн эх ID ба шалтгааныг өг.
Бүх шалгуур хангагдаагүй бол дутуу ажлыг тодорхой бич. main-д өөрчлөлт оруулахгүй.
```

## Хэрэглэгчийн команд

`--profile expanded` нь одоогийн CLI-д бий. **`--complete`-ийг V2-д нэмнэ.** Хэрэглэгч
`SOURCE_ROOT` болон шинэ `LIBRARY` замыг өгнө. Native executable ба Blender-ийг
[одоогийн дүрмээр](creator-library.md) олно. Бүрэн ажиллуулахдаа `--max-jobs`-оор хязгаарлахгүй.

```bash
python3 -B -m game_direct_api library \
  --source "$SOURCE_ROOT" --output "$LIBRARY" \
  --profile expanded --complete
```

```plaintext
CreatorLibrary/
├── Characters/
├── Animations/
├── Buildings/
├── Environment/
├── Vehicles/
├── Props/
├── Materials/
├── Maps/
├── Audio/
├── Preview/
├── Reports/
├── blender_assets.cats.txt
├── library.index.json
└── library.db
```

Үндсэн ангилалд READY файлыг, `Preview/`-д шалгасан хэсэгчилсэн файлыг байрлуул.
`HOLD` нь эх, холбоос эсвэл нотолгоо дутууг, `FAILED` нь техникийн алдааг,
`NOT_RUN_BUDGET` нь нөөцийн хязгаараар хойшилсныг заана. Шалтгаан бүрийг ID-тай хадгал.
Хоосон ангилал эсвэл амжилттай дууссан команд дангаараа хамрах хүрээг батлахгүй.

## READY батлах дараалал

1. Эх ID, бүх dependency, owner, slot, бүрэн hierarchy, normals, geometry, UV, материал,
   shader-ийн тохирол, өнгө, alpha-г тулга. Skin, morph, motion бүрийг эхтэй харьцуулж,
   тухайн төрөлд байхгүй тохиолдолд эхийн бүтцээс байхгүйг нотол.
2. Зөвхөн хүргэх санг шинэ замд хуул. Blender ба итгэмжлэгдсэн шалгагч ажиллах тусдаа
   орчин эсвэл mount namespace ашигла. Эх, staging, cache руу хандах боломжгүйг шалгагчийн
   процессоос унших оролдлогоор батал. Эхийг зөөх, нэр солих, устгахгүй. Тусгаарлалтыг
   баталж чадаагүй тохиолдолд READY олгохгүй.
3. Шинэ Blender процессыг `--factory-startup --disable-autoexec` горимд ажиллуул.
   Файл бүрийг дахин нээж, тусдаа хоосон төсөлд Append хий. Орон нутгийн хуулбарыг
   засварлаж хадгалаад дахин нээ. Packed texture, catalog, tag, холбоосыг шалга.
   Гаднын хамаарал, script, хувийн абсолют зам үлдээгүйг батал.
4. Эцсийн SHA-256, receipt, сангийн индекс, SQLite integrity ба foreign key-г тулга.
   Зөрүү гарвал өмнөх баталгаатай санг хэвээр хадгал. Офлайн шалгалтад
   `runtime_verified=false` үлдэнэ. Бодит тоглоомын runtime нотолгоог тусад нь авч үзнэ.

## Эцсийн шалгалт

Linux, Python 3.11+, Rust, Blender 5.3.1, `prlimit`, `zstd` ашиглана. `BLENDER`-т executable-ийн
замыг өг. Бодит эхийн тусгай fixture, бие даасан decoder болон дүрийн шалгалтын хамаарлыг
[нэгтгэлийн тайлангаас](dots-integration.md) бэлтгэ. Репогийн үндсээс ажиллуул.

```bash
export BLENDER SOURCE_ROOT
cargo build --release --locked -p gda-cli
export GDATB_TEST_SOURCE="$SOURCE_ROOT"
export GDATB_SCENE_BINARY="${CARGO_TARGET_DIR:-target}/release/game-direct-api"
cargo test --workspace --locked --all-targets --no-fail-fast -- --test-threads=1
cargo test --release --locked -p gda-cli -- --ignored --test-threads=1
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s examples/auto_export -v
"$BLENDER" -b --factory-startup --disable-autoexec --threads 1 \
  --python-exit-code 91 --python tests/test_blender_material.py
```

Бүрэн экспортын дараа тусгаарласан орчинд `LIBRARY`-г зөөсөн хуулбарын замд тохируул.

```bash
python3 -B -m game_direct_api library-check "$LIBRARY" --blender "$BLENDER"
python3 -B -m game_direct_api library-search "$LIBRARY" Packed --limit 10
```

- [ ] Эхийн 77/77 файл өөрчлөгдөөгүй. 16,275 asset бүр бүртгэлтэй, 50 scene болон
      117,268 байрлалын тайлан бүрэн. Бүх нэр дэвшигчийн үр дүнг тоогоор тулгасан.
- [ ] Өмнөх 185 файлын эх холбоос, засварлах боломж, чанар хадгалагдсан. Бодит эхээс дор
      хаяж нэг READY батлагдсан. Шаардлага хангасан бүх файл READY, үлдсэн бүрд шалтгаан бий.
- [ ] Дэмжигдсэн бүх ажлыг дуусгаж `FAILED=0`, `NOT_RUN_BUDGET=0` болсон. Бүрэн экспортыг
      бага багцын тестээр орлуулахгүй. Техникийн алдааг HOLD руу шилжүүлж далдлахгүй.
- [ ] Rust, Python, Blender, бодит эхийн тестүүд тэнцсэн. `strace` эрхээс хамаарсан хоёр
      runtime тестийг зөвшөөрөлтэй орчинд шалгасан. Алгассан тест бүрийг тусад нь мэдээлсэн.
- [ ] Хүргэх бүх `.blend` файлын бие даасан шалгалт тэнцсэн. Хурд, RAM, диск, төлөв тус
      бүрийн тоо болон дахин ажиллуулах командтай харьцуулсан тайлан бэлэн.

Нэгтгэхийн өмнө `origin/GDATB`-ийг дахин шалга. Шинэ commit нэмэгдсэн бол түүнийг нэгтгэж
шалгалтаа давт. `git merge-base --is-ancestor origin/GDATB HEAD` тэнцэж, ажлын мод цэвэр,
дээрх шалгалтууд бүрэн үед баталгаажсан өөрчлөлтийг `GDATB` руу түүх хадгалан шилжүүл.
Remote SHA-г тулгаж, зөвхөн код, тест, баримт нийтэлсэн эсэхийг шалга.
