# GameToBlend кодын зураглал

CLI болон GUI нь ижил хөрвүүлэлтийн кодыг дуудна. Шинэ хөрвүүлэлтийн дүрмийг
UI-д биш харгалзах уншигч эсвэл Blender worker-д нэмнэ.

| Хэсэг | Орох цэг | Юуг хариуцдаг |
| --- | --- | --- |
| Удирдлага | `cli.py`, `gui.py` | Команд, тохиргоо, явц ба тайланг харуулна. |
| Эхийг таних, индекс | `analyzer.py`, `indexing.py` | Оролтыг таньж, эх объектын нотолгоо ба оношлогоог нэгтгэнэ. `SOURCE_PASS` нь экспорт биш. |
| Эхийг унших | `extract_worker.py` → `unity.py` / `unitypackage.py` | Compiled Unity болон editor package-ийн өгөгдлийг уншиж, Blender-д өгөх завсрын өгөгдлийг бэлтгэнэ. |
| Эхийн нотолгоо | `unityfs_intake.py`, `reference_evidence.py` | UnityFS толгой болон шийдэгдээгүй холбоосын учрыг тэмдэглэнэ. Runtime playback-ийг батлахгүй. |
| Хөрвүүлэлтийн дүрэм | `animation.py`, `effects.py`, `materials.py`, `textures.py` | Source Action, эффект, материал, texture-ийн дэмжигдсэн шинжийг сонгож бэлтгэнэ. |
| Blender | `blender_worker.py`, `blender_retime.py` | Завсрын өгөгдлөөс Collection үүсгэж хадгална; нээсний дараах шалгалт ба эх FPS-ийн үйлдлийг гүйцэтгэнэ. |
| Дараалал, нийтлэх | `pipeline.py`, `isolation.py`, `learning.py` | Түр ажлын хавтас, тусгаарласан worker, шалгалтын тайлан ба баталгаажсан гаралтыг удирдана. |

Эхийг worker-д read-only өгнө. Оролтын оношлогоо нь asset статус биш.
`READY` бол хадгалсан файлын баталгааны үр дүн; `PREVIEW` нь мэдэгдэж буй
ойролцоолол, `HOLD` нь нотолгоо эсвэл дэмжлэг дутуу гэсэн үг.
Үндсэн кодыг цэвэрлэхдээ энэ зааг, JSON тайлангийн бүтэц, CLI-ийн сонголт,
гаралтын файлын SHA-256 шалгалтыг өөрчлөхгүй.

[Эх нотолгоо болон HOLD дарааллын хэрэгслүүд](workbench-review.md) нь asset-ийн төлөвийг өөрчлөхгүй.

## Өөрчлөлт шалгах

```bash
./bin/setup
.venv/bin/ruff check gametoblend tests scripts
./bin/gametoblend tools
.venv/bin/python -m pytest -ra
```

Бүтэн suite нь Blender 5.3.0, ажилладаг Bubblewrap шаарддаг. Шинэ тестэд
`tests/fixture.py`-ийн зохиомол эхийг ашиглана. Тоглоомын өгөгдөл,
хөрвүүлсэн файлыг repo-д оруулахгүй.
