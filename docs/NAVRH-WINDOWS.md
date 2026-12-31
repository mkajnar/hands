# Návrh: Hands pro Ubuntu a Windows 11

> **Stav: návrh z 29. 12. 2026. Od 31. 12. 2026 běží na Windows oba příkazy (kroky 0 až 3).** Čím se liší od návrhu, je v části [Postup](#postup). Vychází z dokumentace Microsoftu, Googlu a UiPath a ze zkušeností projektu dsh-desktop-clone (odkazy na konci). Co z nich neplyne, je označeno jako *předpoklad* a ověří se v kroku 0 nebo v testech.

## Shrnutí

- **`hands`** poběží v **podřízené relaci Windows** (child session). Je to druhé přihlášení téhož uživatele na témže počítači, s vlastní plochou, myší a klávesnicí. Stejný základ používá režim obraz v obraze v Power Automate a UiPath.
- **`hands-desktop`** poběží přímo na skutečné ploše. Souhlas si musí vyžádat sám, protože Windows nemají obdobu portálu z GNOME.
- **Příkazy, výstupy a chybové hlášky zůstanou stejné.** Agent se nemusí nic učit a testy s Chromem půjdou z větší části převzít.
- **Bude to jeden projekt pro oba systémy.** Příkazy, výběr prvků a testy budou společné, ovládání systému bude mít Ubuntu a Windows každé svoje.
- **Na Windows stačí Python, bez balíčků a bez vlastního EXE.** Kdo si Hands stáhne, spouští jen Python, který už zná, a zdrojový kód, který si může přečíst. Na Ubuntu zůstanou dnešní systémové balíčky.
- **Největší riziko je přihlášení do podřízené relace.** Kdo se do Windows hlásí PINem, bude nejspíš muset zadávat heslo. Účet přepnutý jen na Windows Hello se nemusí přihlásit vůbec. Na edici Home podřízená relace nefunguje, tam zbude jen `hands-desktop`.

![Agent volá hands a hands-desktop, každý mluví rourou s démonem ve své relaci](hands-windows.svg)

## Čím se co nahradí

| Úloha | Ubuntu | Windows 11 |
|---|---|---|
| oddělená obrazovka | Xvfb | podřízená relace, 2560 × 1440, měřítko 100 % |
| snímek | PIL, PipeWire | GDI, kopie plochy dané relace |
| myš | XTest, portál | `SendInput` s absolutními souřadnicemi |
| psaní textu | přemapování kláves, mrtvé klávesy | `SendInput`: klávesy a pro ostatní znaky `KEYEVENTF_UNICODE` |
| prvky podle názvu | AT-SPI | UI Automation |
| souhlas uživatele | dialog portálu | vlastní dialog a ikona v oznamovací oblasti |
| ochrana hesel | strom GNOME Shellu | kontrola zabezpečené plochy a vlastnosti `IsPassword` |
| spojení s démonem | soket s právy 0600 | pojmenovaná roura jen pro SID uživatele |
| ukončení aplikací | PID a čas startu | odhlášení podřízené relace |

## Proč podřízená relace

| Možnost | Verdikt | Důvod |
|---|---|---|
| **podřízená relace** | **zvoleno** | skutečný vstup, vlastní myš, nainstalované aplikace i soubory uživatele |
| druhá plocha (`CreateDesktop`) | ne | vstup od uživatele dostává vždy jen jedna aktivní plocha; zbyly by podvržené zprávy, které Chrome pozná |
| virtuální monitor | ne | sdílí myš a klávesnici s uživatelem |
| Windows Sandbox | ne | nevidí aplikace nainstalované v počítači a `wsb exec` nevrací výstup |
| Agent workspace | zatím ne | předběžná verze; nenašla jsem veřejné rozhraní pro cizí nástroj |

Agent workspace stojí za sledování. Je to také oddělená relace, ale s vlastním účtem agenta, takže by přinesla i oddělení práv, které Hands nemá.

## hands: podřízená relace

`hands start` udělá toto:

1. Ověří, že jsou podřízené relace povolené. Povolují se jednou, při instalaci, s právy správce. Vzdálená plocha zapnutá být nemusí.
2. Otevře okno (`tkinter`) s ovládacím prvkem Vzdálené plochy, který je součástí Windows, a nastaví `ConnectToChildSession`. Schránku, zvuk ani disky nepřesměruje.
3. Počká na přihlášení. Když Windows chtějí heslo, zadá ho uživatel přímo do jejich okna. Hands ho nevidí ani neukládá.
4. Spustí v nové relaci démona přes Plánovač úloh, metodou `RunEx` s číslem relace. Systémová služba tak není potřeba a podle dsh-desktop-clone stačí práva běžného uživatele. Dokud přihlášení neskončí, volání selže, takže se opakuje.

Další příkazy posílají požadavky démonovi rourou. `hands stop` podřízenou relaci odhlásí, čímž skončí všechno, co v ní běželo, a nic jiného.

Na rozdíl od Ubuntu tu tedy mezi příkazy běží démon a okno s obrazovkou. Bez nich by relace zanikla nebo do ní nešel poslat vstup.

## hands-desktop: skutečná plocha

- **Souhlas.** `start` ukáže dialog a bez kliknutí na „Povolit“ démon nic nepřijme. Pak je v oznamovací oblasti ikona s volbou „Ukončit“. Po 30 minutách nečinnosti skončí sám.
- **Souhlas se neukládá.** Na Ubuntu uložený token vydává a kontroluje systém. Na Windows by to byl jen soubor, který si může vytvořit kdokoli. Proto se ptá při každém startu.
- **Souřadnice.** Snímek má logickou velikost hlavního monitoru, výřez `--crop` plné rozlišení, stejně jako dnes. Démon pracuje ve skutečných pixelech (Per-Monitor V2) a přepočítává je na jednom místě. Obezlička s měřítkem z GNOME odpadá.
- **Tažení jen absolutními kroky.** Relativní pohyb Windows zrychlují podle nastavení myši, takže by minul cíl.
- **Okna spuštěná jako správce.** `SendInput` do nich nesmí a chybu neohlásí. Démon proto předem porovná úroveň oprávnění cílového okna se svou a příkaz odmítne s vysvětlením.

## Prvky podle názvu

UI Automation vrací skutečné pixely a celý strom jde načíst najednou přes mezipaměť. Pravidla z `hands` zůstávají: při více shodách se nehádá, zakázané prvky a prvky mimo obrazovku se odmítnou. Výjimka pro GTK4 odpadá a klikat se bude vždy skutečnou myší.

Role se přeloží na dnešní názvy (`button`, `entry`, `check box`), aby `--role` fungovalo stejně. Chrome podporuje UI Automation ve výchozím stavu od verze 138.

Protože démon je pro oba příkazy stejný, může `find` a `click NÁZEV` umět i `hands-desktop`. Na Ubuntu je to zatím v plánu.

## Co se bude chovat jinak

- **Jen jedna oddělená obrazovka.** Systém dovolí jedinou aktivní podřízenou relaci. `HANDS_SESSION` proto skončí srozumitelnou chybou.
- **Některé aplikace nejdou otevřít dvakrát.** Office ani prohlížeč se stejným profilem nemohou běžet zároveň v hlavní i podřízené relaci. Prohlížeč pro agenta potřebuje vlastní `--user-data-dir`.
- **Na obrazovce agenta je hlavní panel**, který ubere místo dole. Programy po spuštění se tam podruhé nespustí.
- **Počítač nejde vypnout ani restartovat, dokud relace běží.** I `hands` proto skončí po 30 minutách nečinnosti.
- **Text není omezen rozložením klávesnice.** Půjde i to, co na klávesnici chybí. *(Předpoklad: emoji jako dvojice kódů a aplikace, které čtou přímo klávesy, například Blender.)*

## Bezpečnost

- **Souhlas je zdvořilost, ne zámek.** Windows dovolí každému programu pod stejným účtem číst obrazovku a posílat vstup i bez Hands. README to musí říct otevřeně.
- **Podřízená relace není sandbox.** Aplikace v ní vidí soubory a síť uživatele. Navíc ji nejde zamknout.
- **Ochrana hesel bude silnější než na Ubuntu.** `hands-desktop` odmítne myš i klávesnici, když je aktivní zabezpečená plocha (UAC, zamčená obrazovka) nebo okno Zabezpečení Windows. *(Předpoklad: zabezpečenou plochu démon pozná podle toho, že ji nemůže otevřít.)* Psaní odmítne také, když má fokus pole s `IsPassword`, tedy i na webu. Při psaní se kontrola opakuje po každých 40 znacích. Pole, které se jako heslo neoznačí, nepozná.
- **Roura** má v oprávněních jen SID uživatele a odmítá vzdálená připojení. Přihlašovací SID použít nejde, protože podřízená relace má jiný.
- **Hands nepoběží jako správce** a nebude žádat o `uiAccess`, které je určené asistenčním technologiím.

## Jazyk a instalace

**Python a jeho standardní knihovna, nic dalšího.** Hands je open source a cizí EXE by si k ovládání vlastního počítače rozumný člověk nepustil. Totéž platí o balíčcích:

- **Bez vlastního EXE.** Nevznikne ani omylem: `pip` na Windows vyrábí pro příkazy spouštěcí programy, proto se Hands nebude instalovat přes `pip`.
- **Bez balíčků.** Pillow a pywin32 obsahují přeložené knihovny. `comtypes` je čistý Python, ale jeho instalace přes `pip` také vytvoří spouštěcí program.
- **Volání Windows přes `ctypes`.** Stejně to dnes `hands` dělá s X11. Navíc přibude malá obsluha rozhraní COM pro UI Automation, Plánovač úloh a Vzdálenou plochu. Snímek uloží do PNG `zlib`, okna a dialogy obstará `tkinter`.

Instalace na Windows vyžádá práva správce jen pro povolení podřízených relací. Kdo chce pouze `hands-desktop`, krok přeskočí.

**Spouštění na Windows.** Agent má volat `py` se souborem `bin/hands`. Pro lidi instalace přidá krátké `hands.cmd` a `hands-desktop.cmd`, ale příkazový řádek v nich znovu vykládá znaky jako `%`, `&` a `"`. Text pro `type` by se tak mohl poškodit, nebo dokonce spustit jako příkaz. `type -` proto přečte text ze standardního vstupu.

**Co to stojí.** Obsluha COM přes `ctypes` je ukecanější než v C# a chyba v typu ukazatele shodí celý proces. Proto bude na jednom místě a s vlastními testy.

## Jeden Hands pro oba systémy

```
hands/screen.py      společné pro hands: příkazy, výběr prvku podle názvu, hlášky
hands/desktop.py     společné pro hands-desktop: příkazy, pravidla démona
hands/ubuntu/        Xvfb, XTest, AT-SPI, portál GNOME
hands/windows/       SendInput, UI Automation, roura, podřízená relace
bin/                 krátké spouštěče hands a hands-desktop
tests/               společné testy
install.sh           instalace na Ubuntu
install.py           instalace na Windows
```

Společná je dnes asi čtvrtina kódu obou nástrojů. Je to ale ta část, kterou vidí agent: názvy příkazů, pravidlo „při více shodách nehádej“ a texty chyb. Kdyby existovala dvakrát, časem by se rozešla. Zbylé tři čtvrtiny volají systém a společné být nemohou.

- **Každý systém dodá stejné operace:** start, stop, spuštění aplikace, snímek, seznam prvků, myš, klávesnici a kontrolu hesla. `hands/__init__.py` podle `sys.platform` vybere složku a společný kód dál rozdíl neřeší.
- **Ubuntu se nesmí změnit.** Rozdělení je jen přesun kódu. Před ním i po něm musí projít všech 17 testů `hands` a 17 kontrol `hands-desktop`. Systémové balíčky zůstanou stejné.
- **Rozdíly se přiznají, neschovají.** Co systém neumí, například druhou obrazovku přes `HANDS_SESSION` na Windows, skončí chybou s vysvětlením.
- **Cena:** nástroj už nebude jeden soubor na příkaz. Kdo si ho chce přečíst, čte dva: společný a ten pro svůj systém.

| Systém | `hands` | `hands-desktop` |
|---|---|---|
| Ubuntu s GNOME na Waylandu | ano, jako dnes | ano, jako dnes |
| Windows 11 Pro, Enterprise | ano, vyzkoušené jen na Pro | ano |
| Windows 11 Home | ne | ano |

## Testy

- **Chrome:** `page.html` a scénáře zůstanou. Změní se spouštění prohlížeče, několik souřadnic kvůli hlavnímu panelu a testy poběží po jednom, protože obrazovka je jen jedna.
- **Blender:** scénáře zůstanou a ukážou, zda funguje psaní do aplikace bez UI Automation.
- **Skutečná plocha:** nové okno, které zapisuje skutečně přijaté události, místo dnešního okna v GTK4. Zkouší měřítka 100, 125, 150 a 200 %, okno správce a pole s heslem.

## Postup

**Krok 0: zkušební program [`windows/probe.py`](../windows/probe.py).** Rozhodne, zda je `hands` v této podobě proveditelné. Potřebuje počítač s Windows 11 Pro, [postup je tady](../windows/POSTUP.md). Na část otázek už kladně odpověděl dsh-desktop-clone (přihlášení bez hesla, spuštění démona, klidná myš), ten je ale v PowerShellu a C# a výsledky hlásí jen jeho autor.

| Otázka | Když to nevyjde |
|---|---|
| Přihlásí se relace sama při hesle, PINu a účtu Microsoft bez hesla? | uživatel zadá heslo při každém startu; účet bez hesla `hands` nejspíš nepoužije |
| Jde ovládací prvek Vzdálené plochy hostovat jen přes `ctypes` a `tkinter`? | malé okno v PowerShellu, který je ve Windows také; zbytek zůstane v Pythonu |
| Spustí Plánovač úloh démona v podřízené relaci bez práv správce? | spuštění přes položku po přihlášení, ta se v relaci provádí také |
| Funguje vstup a snímek, když je okno relace zakryté, mimo obrazovku nebo minimalizované? | okno zůstane otevřené pod ostatními, případně `RemoteDesktop_SuppressWhenMinimized` = 2 |
| Běží relace dál, když uživatel zamkne počítač? | příkazy se do odemčení odmítnou |
| Zůstane uživateli myš, fokus a schránka netknutá? | bez toho `hands` nesplní svůj hlavní cíl a návrh je potřeba změnit |

**Krok 1: rozdělení dnešního kódu (hotovo 29. 12. 2026).** Společná část a Ubuntu zvlášť, beze změny chování. Prošlo všech 17 testů `hands` i 17 kontrol `hands-desktop`.

**Krok 2: `hands-desktop` na Windows (hotovo 31. 12. 2026).** Na podřízené relaci nezávisí. Prošlo všech 36 kontrol na jednom počítači s měřítkem 150 %. Windows Home, jiná měřítka a jiné prohlížeče než Chrome vyzkoušené nejsou. Proti návrhu se liší v tomhle:

- **Souhlas ukazuje systémový dialog (`TaskDialogIndirect`), ne `tkinter`.** Vypadá jako ostatní okna Windows a Python kvůli němu nemusí mít Tk. Výchozí tlačítko je Odmítnout, takže náhodný Enter nic nepovolí.
- **Démon se vzdá práv správce.** Agent často běží v terminálu spuštěném jako správce a démon by jeho práva zdědil. Spouští se proto s tokenem Průzkumníka (`CreateProcessWithTokenW`).
- **Heslo se kontroluje po každých 10 znacích**, ne po 40. Kontrola trvá jednotky milisekund.
- **V poli pro heslo projdou zkratky a klávesy jako Tab**, jen znaky ne. Jinak by z něj agent neodešel.
- **Po každém pohybu se ověří, že kurzor je na místě.** Když myší hýbe i uživatel, příkaz skončí chybou a neklikne jinam.
- **`click`, `type` a `key` vypíšou okno, do kterého vstup šel.** Při zkoušení text jednou skončil v cizím okně a z výstupu to nebylo poznat.
- **Když je aktivní okno správce, Windows zahodí i pohyb myši**, ne jen vstup do toho okna. Typicky je to terminál, ve kterém agent běží. Démon to pozná předem a řekne, ať uživatel klikne jinam.
- **Chrome na první dotaz neodpoví.** Vnitřek stránky začne zpřístupňovat až po něm a do té doby (naměřeno 17 ms) hlásí celé okno. Démon takovou odpověď neuzná, zeptá se znovu a bez jasné odpovědi do sekundy nic nenapíše.
- **Pole s našeptávačem umí spolknout písmena.** V dialogu Uložit jako se ztrácela hned po prvním znaku, i při tempu 15 ms na znak. Proto je po něm pauza 200 ms a před závěrečným Enterem se obsah pole přečte a porovná.

Emoji jako dvojice kódů fungují. Že zabezpečenou plochu nejde otevřít, na skutečném zámku ani dotazu UAC ověřené není.

**Krok 0 (hotovo 31. 12. 2026).** Vyšel na jednom počítači s Windows 11 Pro a účtem Microsoft. Ovládací prvek jde hostovat z Pythonu, Plánovač úloh spustí démona bez práv správce a vstup i snímek fungují, i když je okno mimo obrazovku nebo minimalizované. Zamčený počítač a účet bez hesla vyzkoušené nejsou.

**Krok 3: `hands` na Windows (hotovo 31. 12. 2026).** Prošlo všech 25 testů, které tam jdou spustit (15 v prohlížeči nad Chromiem, 9 na dialogy a zamrzlou aplikaci, 1 na spuštění). Co ukázala praxe:

- **Vzdálená plocha může zůstat vypnutá.** Stačí povolené podřízené relace.
- **Heslo musí znát i samotný počítač.** Po změně hesla k účtu Microsoft si Windows pamatovaly to staré a správné heslo odmítaly pořád dokola. Pomohlo jednou se s novým heslem přihlásit, třeba přes `runas`.
- **První spuštění démona se ztratí.** Plánovač ho během přihlašování přijme, ale nic nespustí. Hostitel to proto po 3 sekundách opakuje, dokud démon neodpoví.
- **Programy po spuštění.** Druhé přihlášení je otevře znovu. Průzkumník si pro každou relaci pamatuje, že už je spustil (`SessionInfo\ČÍSLO\StartupHasBeenRun` a `RunStuffHasBeenRun`). Hostitel mu to zapíše dřív, než začne. Klíče po restartu zmizí.
- **Chybová hláška `CrossDeviceResume.exe`** je chyba Windows: funkce Pokračovat se spouští v každé relaci, ale podruhé běžet neumí. Démon hlášku zavře.
- **Znaky poslané jako Unicode se můžou zkomolit.** Aplikace se jen dozví, že nějaký přišel, a vyzvedne si ho později. Když mezitím přijde další, dostane dvakrát ten. Poznámkový blok to dělal pokaždé. Znaky, které mají klávesu, se proto píšou klávesou, a mezi ostatními je pauza 30 ms. Týká se to i `hands-desktop`.
- **Jeden prvek, který neodpovídá, znehodnotí celé okno.** V Poznámkovém bloku je to seznam karet. Takové okno se čte po úrovních a vadný prvek se přeskočí.
- **Nové okno samo nedostane klávesnici.** V relaci platí trvalý zákaz přebírat aktivní okno, takže klávesy šly dál do předchozí aplikace. Windows ho pustí jen po vstupu, proto démon napřed stiskne klávesu 0xE8, kterou žádná klávesnice nemá.
- **Dialogy se hledají třemi způsoby:** podle třídy okna `#32770`, podle okna, které patří jinému, a podle vlastností `IsDialog` a `WindowIsModal` v UI Automation. Moderní aplikace i `alert()` v prohlížeči totiž kreslí dialog uvnitř svého okna. Hledání stojí 10 až 35 ms, i na velké stránce. U dialogů se soubory se vypíšou jen tlačítka, ne jména souborů.
- **Zamrzlá aplikace provede vstup až později**, najednou a bez kontroly. Démon se proto před každým vstupem zeptá Windows (`IsHungAppWindow`) a příkaz odmítne. Windows to poznají asi po 5 sekundách. V téhle relaci zamrzlo Malování, pokaždé při otevření editoru barev.
- **Kurzor agenta není v okně vidět**, Vzdálená plocha kreslí jen ten uživatelův. Hostitel proto nad obraz kreslí vlastní šipku. Polohu mu démon předává přes malý soubor v paměti. Šipka uvnitř relace možná není: buď ji vidí i agent, nebo ji po vyloučení ze snímků nevidí ani uživatel.
- **Snímek trvá asi 30 ms bez ohledu na velikost**, protože relace kreslí zhruba třicetkrát za sekundu.

**Krok 4: rozšíření.** Hledání podle názvu na skutečné ploše, více monitorů.

## Zdroje

- Podřízené relace: [Child Sessions](https://learn.microsoft.com/en-us/windows/win32/termserv/child-sessions), [ConnectToChildSession](https://learn.microsoft.com/en-us/windows/win32/termserv/imsrdpextendedsettings-property)
- Omezení v praxi: [dsh-desktop-clone](https://github.com/makotowu/dsh-desktop-clone), [Power Automate](https://learn.microsoft.com/en-us/power-automate/desktop-flows/run-desktop-flows-pip), [UiPath](https://docs.uipath.com/assistant/standalone/latest/user-guide/pip-child-session), [minimalizované okno](https://support.smartbear.com/testcomplete/docs/testing-with/running/via-rdp/in-minimized-window.html)
- Vstup: [SendInput](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput), [KEYBDINPUT](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-keybdinput), [MOUSEINPUT](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-mouseinput), [plochy](https://learn.microsoft.com/en-us/windows/win32/winstation/desktops)
- Prvky: [vlastnosti UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-automation-element-propids), [mezipaměť](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-cachingforclients), [uiAccess](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-securityoverview), [Chrome](https://developer.chrome.com/blog/windows-uia-support-update)
- Spouštění a instalace: [RunEx](https://learn.microsoft.com/en-us/windows/win32/api/taskschd/nf-taskschd-iregisteredtask-runex), [práva rour](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights), [Python na Windows](https://docs.python.org/3/using/windows.html), [spouštěcí programy z pip](https://packaging.python.org/en/latest/specifications/entry-points/), [hostování ActiveX v Pythonu](https://github.com/wxWidgets/Phoenix/blob/master/wx/lib/activex.py)
- Alternativy: [Windows Sandbox](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/), [wsb](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/windows-sandbox-cli), [Agent workspace](https://support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features)
