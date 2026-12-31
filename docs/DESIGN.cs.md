# Návrh Hands

[English](DESIGN.md) · **Česky**

## Cíle

- Ovládat jakoukoli aplikaci: dívat se, klikat, psát.
- Bez cloudové služby a bez dalšího účtu.
- Málo závislostí, všechny z balíčků Ubuntu.
- Psaní, které zvládne háčky, čárky i velká písmena.
- Práce na pozadí nesmí uživateli brát myš.
- Na skutečnou plochu jen se souhlasem uživatele.

## Uspořádání kódu

```
bin/hands, bin/hands-desktop    spouštěče
hands/screen.py                 hands: příkazy, výběr prvku podle jména, hlášky
hands/desktop.py                hands-desktop: příkazy, pravidla démona
hands/ubuntu/                   stejné dva soubory ještě jednou, se vším, co mluví s Ubuntu
```

To, co vidí agent, je ve společných souborech, takže to zůstává stejné na každém systému. Nový systém přidáš tak, že pro něj napíšeš `screen.py` a `desktop.py` a vybereš je v `hands/__init__.py`. Co společný kód volá, je vypsané na prvních řádcích souborů pro Ubuntu.

`hands/windows/` má stejné dva soubory, k tomu `session.py` s oddělenou obrazovkou a `api.py` s voláním Windows. Proč je co jak, popisuje [návrh pro Windows](NAVRH-WINDOWS.md).

## hands: virtuální obrazovka

![hands mluví s aplikací na Xvfb přes XTest, AT-SPI a XGetImage](hands.svg)

Mezi příkazy neběží žádný vlastní démon. Stav relace je v `$XDG_RUNTIME_DIR/hands/state.json`.

- **Čeká na obraz, ne na hodiny.** X server hlásí každou změnu (DAMAGE). Příkaz skončí, až aplikace vykreslí odpověď a obraz je chvíli v klidu. Když se nic nezmění, čekání brzy vzdá: u kliknutí po 0,15 s.
- **Po spuštění aplikace čeká déle.** Obraz musí být v klidu 0,4 s. Prohlížeče kreslí okno s přestávkami a co mezitím dostanou, zahodí.
- **Rolování se hlásí se zpožděním.** Chrome dává nové polohy prvků až půl sekundy po obrazu. Čekají na to jen příkazy, které čtou prvky, a jen těsně po rolování.
- **Prvky odpovídají jen na to, na co se někdo zeptá.** Nejdřív jméno a stav, potom role, text a poloha jen u prvků, kde jsou potřeba. Každá otázka je zpráva pro aplikaci.
- **Kliknutí podle jména nehádá.** Při více shodách je vypíše a skončí chybou. Zakázané prvky a prvky mimo obrazovku odmítne.
- **GTK4 je výjimka.** Hlásí nepřesné polohy, proto `hands` místo myši vyvolá přímo akci prvku. Kde to nejde, musí volající zadat souřadnice ze snímku.
- **Znaky, které na rozložení chybí,** dostanou volné klávesy. Česká písmena je dostanou při `start`, ještě než se spustí první aplikace. Ostatní se přidávají při psaní, s pauzou, protože se aplikace musí nové klávesy nejdřív naučit.
- **Ukončuje jen vlastní procesy.** Pozná je podle PID a času startu, takže cizí proces se stejným PID nikdy nezasáhne.

## hands-desktop: skutečná plocha

Na Waylandu běžná aplikace nemůže snímat obrazovku ani posílat vstup do cizích oken. Oficiální cesta je `xdg-desktop-portal`: systém ukáže dialog a uživatel ovládání povolí.

![Příkaz mluví s démonem přes soket, démon mluví s GNOME přes portál](hands-desktop.svg)

Relace portálu žije jen tak dlouho jako její spojení s D-Bus, proto ji drží démon. Obraz přichází přes PipeWire a GStreamer. Démon skončí příkazem `stop`, přes ikonu sdílení v horní liště nebo po 30 minutách nečinnosti.

### Obezlička s měřítkem

Vyzkoušená plocha má 2560 × 1440 logických bodů a obraz 3840 × 2160, tedy měřítko 150 %. Poloha kurzoru se bere jako pixely, ale portál ji zároveň kontroluje proti logické velikosti.

![Absolutní polohy dosáhnou jen na dvě třetiny plochy, zbytek dojede relativní pohyb](scale.svg)

`hands-desktop` proto násobí polohy poměrem šířky obrazu a šířky plochy a zbytek cesty dojede relativním pohybem.

**Po aktualizaci se to může rozbít.** Vypadá to na neshodu mezi portálem a GNOME 50, v jejich zdrojovém kódu to ale ověřené není. Až ji někdo opraví, obezlička bude míjet cíl při každém měřítku kromě 100 %. Po každé aktualizaci GNOME spusť `tests/check_desktop.py`. Čistší cesta je nejspíš `ConnectToEIS` s `libei`, zatím není vyzkoušená.

### Psaní

Při posílání symbolů kláves se ztrácela některá písmena (ť, ň, ď) a místo `<` a `>` vznikaly špatné znaky. Démon teď čte aktivní rozložení přes `libxkbcommon`, posílá kódy kláves a háčky a čárky skládá z mrtvých kláves. Když některý znak napsat nejde, nenapíše nic.

Složené znaky doručuje GNOME kratší cestou než obyčejné, takže předbíhaly písmena před sebou. Pauza 10 ms nestačila, 20 ms ano. Démon čeká 50 ms před složeným znakem, který následuje po obyčejném.

## hands-desktop na Windows 11

![Příkaz mluví pojmenovanou rourou s démonem s běžnými právy, démon mluví s Windows](hands-desktop-windows.svg)

Příkazy a pravidla démona jsou stejné, liší se jen cesta k systému. Windows nemají portál, proto se démon ptá na souhlas sám, a to při každém startu. `start --remote` dialog přeskočí, když uživatel souhlasil v konverzaci s agentem. Funguje jen po `hands-desktop remote on`, protože démon neumí ověřit, že se agent zeptal. Práv správce se vzdá, i když je agent má.

![Před každým příkazem si démon na Windows položí tři otázky a po kterémkoli ano příkaz odmítne](password-guard-windows.svg)

Před každým příkazem pro myš nebo klávesnici a při psaní znovu po každých 10 znacích si démon položí tři otázky. Poslední platí jen pro znaky: zkratky a klávesy jako Tab v poli pro heslo projdou, jinak by z něj agent neodešel. Když aplikace jasně neřekne, co má fokus, nenapíše se nic.

## Bezpečnost

### Uložený souhlas

`hands-desktop` žádá portál o trvalý souhlas (`persist_mode` 2) a token ukládá s právy 0600. Práva 0600 má i soket démona a další ověření už není. Plochu tedy může ovládat každý program pod stejným účtem. Nastavení `remember_consent: false` vynechá `persist_mode`, takže se GNOME ptá pokaždé. `consent` a `idle_minutes` jsou ve stejném souboru `~/.config/hands/settings.json`, který mění jen uživatel. Aktivní spojení ukazuje ikona v horní liště.

### Ochrana hesel

![Před každým příkazem démon zkontroluje, jestli není otevřené okno s heslem, a pokud je, příkaz odmítne](password-guard.svg)

Démon hledá okno s polem pro heslo ve stromu přístupnosti GNOME Shellu před každým příkazem pro myš nebo klávesnici a při psaní znovu po každých 10 znacích.

GNOME Shellu položí jedinou otázku, `GetMatches` na viditelné pole pro heslo. Na vyzkoušené ploše trvala 4 ms místo 950 ms. Věří se jen jasnému ne. Po odpovědi ano nebo po chybě projde celý strom jako dřív. Dokud rychlá otázka nefunguje, kontroluje po každých 40 znacích. Omezení:

- Pole pro heslo na webu ani v běžných aplikacích nepozná.
- Do okna, které se objeví uprostřed psaní, může utéct až 10 znaků, bez rychlé otázky až 40.
- Stavba stromu přístupnosti se může změnit.

## Testy

`tests/run.py` ovládá schválně obtížnou stránku v Chromu: vnořené rámy s uzavřeným shadow DOM, zpožděný našeptávač, přetahování, plátno, virtuální mřížku a modální dialog. Stránka hlásí svůj stav místnímu serveru, takže nástroj nikdy nehodnotí sám sebe. U Blenderu uloženou scénu otevře a zkontroluje druhý Blender bez okna.

`tests/check_desktop.py` otevře okno přes celou obrazovku, které zapisuje skutečně přijaté události, a porovná je s příkazy.

`tests/isolated_gnome.py` pustí stejnou kontrolu v druhém GNOME Shellu bez obrazovky, s vlastním D-Bus, PipeWire a domovskou složkou. Souhlas si udělí sám a ukáže vlastní okno s heslem.

## Další kroky

1. Přejít na `libei` a zrušit obezličku s měřítkem.
2. Vyzkoušet víc monitorů a měřítka 100, 125 a 200 % na skutečné ploše.
3. Hledat prvky podle jména i na skutečné ploše.
