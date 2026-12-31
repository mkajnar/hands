# Ukázka: poskakující fotbalový míč v Blenderu

[English](README.md) · **Česky** · [Zpět na Hands](../../README.cs.md)

`hands` otevře Blender na své oddělené obrazovce. Myší a klávesnicí smaže výchozí scénu, otevře konzoli Pythonu a jeden po druhém do ní píše kroky: míč z 32 kožených dílů, hřiště, branku, pohyb a kameru. Pak spustí animaci. Tvoje vlastní plocha zůstane celou dobu volná.

![Hands staví scénu v Blenderu](../../docs/blender-football.gif)

[Přehraj si video](../../docs/blender-football.mp4) (31 s). Je z dřívější verze ukázky, kde se kroky jmenovaly česky.

Kroky jsou v této složce připravené předem. Ukázka předvádí, jak `hands` ovládá velkou aplikaci, ne jak model navrhuje scénu.

## Spuštění

Potřebuješ [Hands na Windows 11](../../README.cs.md#windows-11) s oddělenou obrazovkou a Blender nainstalovaný v Program Files. Vyzkoušené je to s Blenderem 5.2.

```
py examples\blender-football\demo.py
```

| Příkaz | Co udělá |
|---|---|
| `demo.py` | nejvyšší rychlostí, asi 20 sekund |
| `demo.py --slow` | pomaleji, pro diváky |
| `demo.py football.mp4` | navíc nahraje celou oddělenou obrazovku; potřebuje ffmpeg 8 nebo novější v `PATH` |

- Na záznamu je všechno, co je na oddělené obrazovce, tedy i tapeta, ikony na ploše a hlavní panel. Než ho někomu dáš, podívej se na něj.
- Existující video se stejným názvem se přepíše.
- Windows oddělenou obrazovku kreslí asi 30× za sekundu, plynulejší záznam z ní být nemůže.
- Každé spuštění zavře Blender z minulé ukázky a žádný jiný.
- Hotová scéna se uloží do `%LOCALAPPDATA%\hands\blender-football\football.blend`.

## Soubory

| Soubor | Co v něm je |
|---|---|
| `demo.py` | myš a klávesnice: všechno, co dělá `hands` |
| `steps.py` | kroky psané do konzole a pohyb pohledu |
| `scene.py` | míč, hřiště, branka, pohyb a kamera |
| `record.py` | nahrávání |
