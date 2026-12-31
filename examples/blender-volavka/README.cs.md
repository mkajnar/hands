# Ukázka: Volavka, průlet zřícenými stavbami v Blenderu

[English](README.md) · **Česky** · [Zpět na Hands](../../README.cs.md)

Claude Code dostal zadání hlasem a scénu postavil v Blenderu na oddělené obrazovce `hands`. Loď začal modelovat myší a klávesovými zkratkami, zbytek psal do konzole Pythonu v Blenderu. Uživatel se na práci díval v okně Hands a průběžně ji upravoval: jiné barvy, víc detailů, noční oblohu, lepší výbuchy.

[![Volavka prolétá kolem výbuchu](../../docs/blender-volavka.jpg)](https://volavka.mikesoft.cz)

**[Přehraj si nebo stáhni video](https://volavka.mikesoft.cz)** (10 s, Full HD, se zvukem). V repozitáři není kvůli velikosti.

Na rozdíl od [ukázky s fotbalovým míčem](../blender-football/README.cs.md) nebyly kroky připravené předem, takže tu není skript, který by stavbu zopakoval. Je tu hotová scéna.

## Co je ve scéně

- **Volavka**, vlastní návrh stíhačky: petrolejový trup, křídla mířící dopředu, měděný prstenec a tři trysky.
- Tunel z ulámaných betonových staveb se sutí, noční obloha s hvězdami a měsícem.
- Dvanáct výbuchů s ohněm, kouřem, jiskrami a otřesy kamery.
- Dvě kamery se střihem a stereo zvuk vypočítaný v konzoli Blenderu.

## Otevření

Otevři `volavka.blend` v Blenderu 5.2, zvuk je uložený uvnitř. Animace má 250 snímků, 24 za sekundu. **Render > Render Animation** uloží obrázky do složky `snimky` vedle scény.

Výsledné video složil z obrázků a zvuku ffmpeg mimo `hands`.
