# Hands

[English](README.md) · **Česky**

Oči, myš a klávesnice pro AI agenty na Ubuntu a [Windows 11](#windows-11). Hands ovládá jakoukoli aplikaci z příkazové řádky, bez cloudové služby a bez dalšího účtu.

![Agent používá hands na virtuální obrazovce a hands-desktop na skutečné ploše, když uživatel souhlasí](docs/overview.svg)

| Příkaz | Kde pracuje | K čemu je |
|---|---|---|
| `hands` | na oddělené obrazovce | práce na pozadí, která uživatele nikdy neruší |
| `hands-desktop` | na skutečné ploše, v GNOME nebo ve [Windows 11](#windows-11), se souhlasem uživatele | práce v oknech, která už má uživatel otevřená |

Oba příkazy jsou čistý Python. Neobsahují žádný model a nic nerozhodují: agent se podívá na snímek, rozhodne se a pošle další příkaz.

> **Soukromí jako výhoda: s lokálním modelem nic neopustí tvůj počítač.** Samotné Hands nikam nic neposílá. Když k němu dáš model, který běží přímo u tebe, zůstanou doma i snímky obrazovky. **Nejlepší volby jsou [Strata a Basalt](#lokální-modely).**

> **Stav: funkční prototyp.** Vyzkoušený je jen na jednom počítači. Tam prochází všech 22 testů `hands` a všech 18 kontrol `hands-desktop`. Než Hands připojíš ke skutečné ploše, přečti si [Bezpečnost](#bezpečnost).

## Co je nového

### 31. prosince 2026: Windows 11

Oba příkazy běží i na [Windows 11](#windows-11), jen s Pythonem. `hands` tam má oddělenou obrazovku 2560 × 1440 a ukazuje na ní šipkou, kde je myš agenta.

**[Podívej se na ukázku s Blenderem](examples/blender-football/README.cs.md):** `hands` otevře na oddělené obrazovce Blender a asi za 20 sekund v něm postaví scénu s poskakujícím fotbalovým míčem. [Přehraj si video](docs/blender-football.mp4) (31 s).

[![Hands staví v Blenderu scénu s poskakujícím fotbalovým míčem](docs/blender-football.gif)](examples/blender-football/README.cs.md)

**[Druhá ukázka, Volavka](examples/blender-volavka/README.cs.md):** agent podle hlasového zadání postavil v Blenderu průlet stíhačky zřícenými stavbami. [Přehraj si nebo stáhni video](https://volavka.mikesoft.cz) (10 s).

[![Volavka prolétá kolem výbuchu](docs/blender-volavka.jpg)](examples/blender-volavka/README.cs.md)

### 30. prosince 2026: rychlejší a víc kroků v jednom volání

Stejný úkol, vyplnění formuláře v Chromu a pořízení snímku, teď trvá **0,85 s místo 4,5 s** a agent potřebuje **jedno volání místo šesti**.

- **Víc kroků v jednom volání.** [`--then`](#víc-kroků-v-jednom-volání) spojuje příkazy, `wait` čeká na text nebo na klidný obraz a `look -` ukáže snímek agentovi rovnou.
- **Čeká se na obraz, ne na hodiny.** `hands` sleduje obrazovku a pokračuje, jakmile aplikace vykreslí odpověď. Dřív čekal pevně danou dobu.
- **Rychlejší kontrola hesla.** `hands-desktop` se před každým příkazem pro myš nebo klávesnici podívá, jestli není otevřené okno s heslem. Na vyzkoušené ploše to trvalo 950 ms, teď 4 ms.
- **Přísnější kontrola hesla.** Při psaní se opakuje po každých 10 znacích místo 40, takže do okna s heslem může utéct méně textu.
- **Skill pro Claude Code.** Naučí agenta tohle všechno používat, viz [Použití z Claude Code](#použití-z-claude-code).
- **Víc testů.** `hands` jich má 22 místo 17 a `hands-desktop` jde zkontrolovat [bez zásahu do tvé plochy](#testy).

| Příkaz | Dřív | Teď |
|---|---|---|
| `hands type`, 50 znaků | 1280 ms | 267 ms |
| `hands type`, 20 českých znaků | 1247 ms | 200 ms |
| `hands scroll` | 1262 ms | 383 ms |
| `hands click JMÉNO` | 273 ms | 202 ms |
| `hands key` | 97 ms | 210 ms |
| `hands hover` | 172 ms | 208 ms |
| `hands-desktop look` | 582 ms | 203 ms |
| `hands-desktop type`, 40 znaků | 1059 ms | 328 ms |
| `hands-desktop drag` | 1482 ms | 920 ms |

`key` a `hover` jsou pomalejší záměrně: nově čekají, až aplikace odpoví. Všechny časy jsou mediány z jednoho počítače. Časy `hands-desktop` pocházejí z odděleného GNOME, kde byla kontrola hesla rychlá už dřív, takže její zrychlení v nich není.

## Instalace

Hands se vyvíjí na Ubuntu 26.04 s GNOME na Waylandu.

```sh
sudo apt install xvfb xauth libxtst6 libxdamage1 ffmpeg python3-gi python3-pil gir1.2-atspi-2.0 gir1.2-gstreamer-1.0 \
    gir1.2-gst-plugins-base-1.0 gstreamer1.0-pipewire gstreamer1.0-plugins-base
./install.sh
```

Pro odinstalaci smaž `~/.local/bin/hands`, `~/.local/bin/hands-desktop`, `~/.local/share/hands` a `~/.local/state/hands`. Pro aktualizaci smaž první tři a znovu spusť `./install.sh`.

## Windows 11

Stačí [Python](https://www.python.org), nic dalšího. Příkazy jsou stejné jako na Ubuntu.

```powershell
py install.py --screen
hands start
```

`--screen` jednou s právy správce povolí ve Windows podřízené relace, které potřebuje `hands`. Pro samotné `hands-desktop` stačí `py install.py`. Zpátky je zakážeš přes `py hands\windows\session.py disable`.

Pro odinstalaci smaž `~/.local/share/hands` a v `~/.local/bin` soubory `hands`, `hands.cmd`, `hands-desktop` a `hands-desktop.cmd`. Pro aktualizaci udělej totéž a znovu spusť `py install.py`.

### `hands` na Windows

Obrazovka je druhé přihlášení tvého účtu na tomtéž počítači, s vlastní myší a klávesnicí. Vidíš ji v okně Hands, které se po startu schová na hlavní panel. Oranžová šipka v něm ukazuje, kde je myš agenta.

- **Potřebuje Windows 11 Pro nebo vyšší.** Na edici Home běží jen `hands-desktop`. Vzdálená plocha může zůstat vypnutá.
- **Při startu se Windows můžou zeptat na heslo.** Zadej heslo účtu, ne PIN, a zadávej ho jen ty. Hands ho nevidí. Při dalších startech se už ptát nemusely.
- **Má 2560 × 1440 bodů** při měřítku 100 %. Na menším monitoru se okno zmenší, obrazovka uvnitř ne.
- **Programy po spuštění se v ní podruhé nespustí**, takže tam nevyskakuje Disk Google ani Teams. Tvého vlastního přihlášení se to netýká.
- **Dialogy hlásí samo.** Když nějaký čeká na odpověď, každý příkaz vypíše jeho text a tlačítka. Do dialogu, který vyskočil bez agentova vědomí, `type` ani `key` nic nepošlou. Hesla a dotazy na práva správce zůstávají na tobě a uvnitř vzdálené plochy Hands vidí jen obraz.
- **Pozná zamrzlou aplikaci.** Nic do ní nepošle a řekne, jak ji ukončit.
- **Je jen jedna.** `HANDS_SESSION` na Windows nefunguje.
- **Prohlížeč potřebuje vlastní profil**, jinak by se stránka otevřela na tvé ploše: `hands run chrome --user-data-dir=C:\hands-chrome --no-first-run`.
- **Některé aplikace otevřou tvoje rozdělané věci.** Třeba Poznámkový blok obnoví tvoje karty, i neuložené.
- **`hands stop` relaci odhlásí** a zavře v ní všechno, i neuložené. Totéž se stane po 30 minutách nečinnosti a když okno Hands zavřeš.

### `hands-desktop` na Windows

- **Ptá se při každém startu** a nic neukládá. Když u počítače nejsi, můžeš [souhlasit v konverzaci](#když-nejsi-u-počítače). Dokud je připojený, svítí u hodin červená tečka (Windows ji můžou schovat pod šipku). Kliknutím na ni spojení ukončíš.
- **Nikdy neběží jako správce**, ani když ho spustíš ze správcovského terminálu. Okna, která jako správce běží, odmítne, protože Windows by vstup potichu zahodily. Dokud je takové okno aktivní, třeba správcovský terminál, nepohne se ani kurzor: klikni nejdřív do jiného okna.
- **Pozná pole pro heslo**, i na webu, pokud ho tak aplikace označí. Znaky do něj nenapíše. Dokud je vidět Zabezpečení Windows, dotaz na práva správce nebo zamčená obrazovka, odmítá všechny příkazy pro myš a klávesnici.
- **Napíše jakýkoli znak**, i emoji, na jakémkoli rozložení klávesnice.
- **Řekne, do kterého okna** klik nebo text šel. Před `--enter` si pole přečte, a když v něm text není, Enter nestiskne.
- **`type -`** přečte text ze standardního vstupu. PowerShell 5.1 totiž v argumentech poškodí uvozovky a `cmd` si vykládá `%` a `&`.

Souhlas je zdvořilost, ne zámek: Windows dovolí každému programu téhož uživatele vidět obrazovku a posílat vstup, s Hands i bez něj.

### Když nejsi u počítače

Když agenta řídíš z mobilu, nemá na dialog na obrazovce kdo kliknout. Povol proto jednou souhlas v konverzaci:

```
hands-desktop remote on
```

Agent se tě pak zeptá přímo v konverzaci a dá ti na výběr z možností. Po tvém souhlasu se připojí přes `hands-desktop start --remote`, bez dialogu na obrazovce. Ptát se před každým připojením ho učí [skill](#použití-z-claude-code). Vypneš to přes `hands-desktop remote off`.

Hands neumí ověřit, že se agent opravdu zeptal: se zapnutou volbou se spoléháš na něj. Po instalaci je proto vypnutá. Červená tečka u hodin, ochrana hesel i odmítání oken správce platí dál a zamčený počítač zůstane zamčený.

### Nastavení

`hands-desktop settings` vytvoří `~/.config/hands/settings.json` a vypíše ho. Soubor uprav sám. Změna platí od dalšího připojení, takže nejdřív spusť `hands-desktop stop`.

| Nastavení | Hodnoty | Co dělá |
|---|---|---|
| `consent` | `"ask"` (výchozí), `"never"` | `never`: agent se v konverzaci neptá a Windows neukážou dialog. Připojit se pak může kterýkoli agent kdykoli; na Windows to poznáš jen podle ikony u hodin. |
| `idle_minutes` | `30` (výchozí), `0` = bez limitu | Jak dlouho vydrží nepoužívané spojení. |
| `remember_consent` | `true` (výchozí), `false` | Jen GNOME. `false`: GNOME ukáže svůj dialog při každém startu. |

```json
{"consent": "never", "idle_minutes": 480, "remember_consent": true}
```

Chybná hodnota nebo neznámý klíč zastaví `start` s chybou. Ochrana hesel a odmítání oken správce fungují při každém nastavení.

Dialog se ukáže, ať agent běží jako správce, nebo ne. Spouštěj ho ale radši **v terminálu bez práv správce**: aktivní správcovský terminál blokuje i pohyb myši.

Na skutečné ploše to zkontroluje `py tests\check_desktop_windows.py`. Zabere obrazovku asi na 40 sekund.

## Virtuální obrazovka

```sh
hands start
hands run gnome-calculator
hands type "17*23" --enter
hands find 391
hands look /tmp/screenshot.png
hands stop
```

| Příkaz | Co dělá |
|---|---|
| `run PŘÍKAZ [ARGUMENT...]` | spustí aplikaci |
| `view` | ukáže obrazovku naživo v okně na tvé ploše; okno jen zobrazuje, `stop` ho zavře |
| `look [SOUBOR]` | uloží snímek; `look -` ho vypíše jako data URI |
| `find [TEXT] [--all]` | vypíše prvky podle jména |
| `click JMÉNO` nebo `click X Y` | klikne; `--double`, `--right`, `--role ROLE` |
| `scroll SMĚR [N] [--at MÍSTO]` | otočí kolečkem myši |
| `hover MÍSTO`, `drag ODKUD KAM` | najede myší, přetáhne |
| `type TEXT [--enter]`, `key ctrl+s ...` | napíše text, stiskne zkratky |
| `wait [TEXT] [--gone]` | počká, až je TEXT vidět nebo až zmizí; bez TEXTU čeká na klidný obraz |
| `start`, `status`, `stop` | zapne obrazovku, ukáže její stav, vypne ji |

`MÍSTO` je jméno prvku nebo `x,y`. Když nastavíš `HANDS_SESSION=jmeno`, může vedle sebe běžet několik obrazovek.

### Víc kroků v jednom volání

Agenta nejvíc zdržuje jeho vlastní kolo mezi dvěma příkazy. Když kroky spojíš přes `--then`, tahle kola ušetříš:

```sh
hands click Hledat --then type "sýkora modřinka" --enter --then wait Výsledky --then look -
```

Všechny kroky se zkontrolují dřív, než se spustí první. Když některý selže, zbytek se přeskočí a výstup řekne, který to byl. `look -` musí být poslední: Claude Code pak ukáže obrázek modelu rovnou, bez otevírání souboru.

Mezi příkazy nejsou potřeba pauzy: `hands` skončí, až aplikace vykreslí první odpověď. Na to, co přijde později, třeba na stránku ze sítě, použij `wait`.

## Skutečná plocha

```sh
hands-desktop start
hands-desktop look /tmp/desktop.png
hands-desktop click 640 400
hands-desktop type "Ahoj"
hands-desktop stop
```

Při prvním startu požádá GNOME o souhlas. Ostatní příkazy jsou stejné jako u `hands`, včetně `--then`, `wait` a `look -`. Liší se v tom, že místa jsou vždy souřadnice na snímku, `run` a `find` chybí a `wait` nebere text. `look --crop X,Y,ŠÍŘKA,VÝŠKA` uloží výřez v plném rozlišení.

## Použití z Claude Code

Skill naučí Claude Code, kdy a jak oba příkazy používat. Je [česky](skills/hands/SKILL.md) i [anglicky](skills/hands-en/SKILL.md) a obsah je stejný. Obě verze čekají tenhle repozitář v `~/src/hands`.

Vyvoláš ho přes `/hands <úkol>`. Druhý, krátký skill přidává `/hands-desktop <úkol>`, který jde rovnou na skutečnou plochu ([česky](skills/hands-desktop/SKILL.md), [anglicky](skills/hands-desktop-en/SKILL.md)). Bez prvního nefunguje.

Nainstaluj oba v jednom jazyce, tady česky. Pro angličtinu kopíruj ze složek `skills/hands-en` a `skills/hands-desktop-en`:

```sh
mkdir -p ~/.claude/skills/hands ~/.claude/skills/hands-desktop
cp skills/hands/SKILL.md ~/.claude/skills/hands/
cp skills/hands-desktop/SKILL.md ~/.claude/skills/hands-desktop/
```

Claude Code čte jen kopie v `~/.claude/skills`, proto to po každé změně skillů zopakuj.

## Lokální modely

**Tohle je největší výhoda Hands pro soukromou práci: nástroj i model můžou běžet na tvém počítači, takže tvou obrazovku nevidí nikdo cizí.**

### Nejlepší volby: Strata a Basalt

**[Strata](https://github.com/Niko1221/Strata)** a **[Basalt](https://github.com/jesdga95/basalt)** spustí velké modely i na běžném počítači: co se nevejde na grafickou kartu, zůstane v RAM. Oba mají otevřený kód (MIT), běží na Ubuntu, nabízejí rozhraní OpenAI i Anthropic a ve výchozím nastavení poslouchají jen na tvém počítači.

| Program | Grafická karta | Dobré vědět |
|---|---|---|
| **Strata** | NVIDIA, AMD nebo Intel | Aplikace s instalátorem. Nemá telemetrii a se staženým modelem funguje bez internetu. Na čtení obrázků potřebuje navíc soubor Vision |
| **Basalt** | jen NVIDIA Blackwell, třeba řada RTX 50 | Celý model je v jednom souboru i s částí, která čte obrázky. Zapneš ji přes `--vision dynamic` |

### Který model

Model musí umět číst obrázky a volat nástroje. Podle popisu vydavatelů to umí tyhle:

| Model | Strata | Basalt | LM Studio | Licence |
|---|---|---|---|---|
| **[Qwen4 35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)**, první volba | [karta od 6 GB](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) | [karta od 16 GB](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt) | [22 GB paměti](https://lmstudio.ai/models/qwen/qwen4-35b-a3b) | Apache 2.0 |
| **[Mistral 5 Nano](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview)**, pro silné stroje | [karta od 8 GB, dohromady s RAM 40 GB](https://huggingface.co/strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata) | [karta s 32 GB a asi 60 GB RAM](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt) | [55 GB paměti](https://lmstudio.ai/models/mistralai/mistral-5-nano-preview) | vlastní od Mistralu, s omezením pro velké firmy |
| [GLM-4.6V-Flash](https://huggingface.co/zai-org/GLM-4.6V-Flash) | – | – | [8 GB paměti](https://lmstudio.ai/models/zai-org/glm-4.6v-flash) | MIT |
| [Gemma 4 12B](https://huggingface.co/google/gemma-4-12B-it) | – | – | [7 GB paměti](https://lmstudio.ai/models/google/gemma-4-12b) | Apache 2.0 |
| [Qwen3-VL 8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | – | – | [6 GB paměti](https://lmstudio.ai/models/qwen/qwen3-vl-8b) | Apache 2.0 |

- **Malé modely spouštěj v [LM Studiu](https://lmstudio.ai), ne v Ollamě.** Mistral 5 Nano z Ollamy k 30. prosinci 2026 přijímá jen text, takže snímky nevidí. Ollama navíc nabízí i modely s označením `cloud` a ty na tvém počítači neběží.
- **Lokální musí být celý agent.** Vyhledávání na webu nebo jiný online nástroj může data poslat ven i tak.
- **S Hands zatím nevyzkoušené.** Hands se dosud používalo s Claude Code. Začni jednoduchým úkolem na virtuální obrazovce.

## Bezpečnost

- **Souhlas se ukládá.** GNOME vrátí token uložený v `~/.local/state/hands/desktop.token` (práva 0600) a příští start se připojí bez dialogu. Token i soket démona může použít každý program, který běží pod stejným účtem. Souhlas odvoláš smazáním tokenu.
- **Snímky můžou uniknout, ale jen ke cloudovému modelu.** Hands nikam nic neposílá. Když snímek čte model v cloudu, dostane jeho provozovatel všechno, co je na obrazovce. **S [lokálním modelem](#lokální-modely) tohle není problém: nic se s nikým nesdílí.**
- **Hesla patří uživateli.** Dokud GNOME ukazuje okno s heslem, `hands-desktop` odmítá příkazy pro myš a klávesnici. Pole pro heslo na webu ani v běžných aplikacích nepozná.
- **Klik může minout.** Nástroj neví, co je pod kurzorem. Když se okno po pořízení snímku pohne, klik dopadne jinam. Nevratné kroky si nech od agenta nejdřív potvrdit.
- **Virtuální obrazovka není sandbox.** Aplikace na ní vidí tvoje soubory i síť.

Podrobnosti a omezení jsou v [docs/DESIGN.cs.md](docs/DESIGN.cs.md#bezpečnost).

## Testy

```sh
tests/run.py            # 16 testů v Chromu, 5 v Blenderu, 1 na spuštění, vše na virtuálních obrazovkách
tests/run.py Chrome     # jen některé z nich
```

Na Windows napřed zapni obrazovku přes `py bin\hands start` a pak spusť `py tests\run.py`. Testy tam běží jeden po druhém, asi 5 minut, a jeden se přeskočí. Prošlo všech 25, které tam jdou spustit, Blender tam vyzkoušený není. `test_dialogs.py` je jen pro Windows.

Testy v Chromu potřebují `google-chrome`. Testy v Blenderu se přeskočí, když Blender není nainstalovaný.

`tests/isolated_gnome.py [MĚŘÍTKO]` zkontroluje `hands-desktop` v odděleném GNOME bez okna: asi 25 sekund, bez souhlasu a bez zásahu do tvé plochy. Potřebuje navíc `gir1.2-gcr-4`.

Kontrola skutečné plochy zabere obrazovku asi na 20 sekund a schválně otevře okno s heslem. Nehýbej myší a **heslo nezadávej**, okno se zavře samo.

```sh
bin/hands-desktop start
tests/check_desktop.py
bin/hands-desktop stop
```

## Známá omezení

- Na Windows je vyzkoušený jen jeden počítač s jedním monitorem, měřítkem 150 % a českým rozložením klávesnice.
- Na Ubuntu je vyzkoušené jen GNOME, jeden monitor a české rozložení klávesnice. Měřítka 100, 125 a 200 % jsou vyzkoušená jen v odděleném GNOME.
- `hands` má pevnou obrazovku, na Ubuntu 1280 × 800 a na Windows 2560 × 1440. Na Ubuntu kreslí na procesoru, takže 3D aplikace jsou pomalé.
- `hands-desktop` napíše jen znaky, které jsou na aktivním rozložení klávesnice, včetně háčků a čárek přes mrtvé klávesy. Jinak odmítne celý text, třeba kvůli emoji.
- `hands-desktop` nebere ohled na Caps Lock a o myš a klávesnici se dělí s uživatelem.
- Chování na zamčené obrazovce není známé.

## Licence

[MIT](LICENSE)
