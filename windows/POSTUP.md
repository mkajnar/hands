# Zkouška na Windows 11

Zjistí, jestli jde na Windows postavit příkaz `hands` podle [návrhu](../docs/NAVRH-WINDOWS.md). Program [probe.py](probe.py) zatím na Windows nikdy neběžel, takže i chyba hned na začátku je užitečný výsledek.

**Potřebuješ:** Windows 11 Pro nebo Enterprise (Nastavení → Systém → O systému) a svoje heslo k Windows, ne jen PIN.

1. Nainstaluj Python, pokud ho nemáš. Je to oficiální instalátor od python.org:

   ```powershell
   winget install 9NQ7512CXL7T -e
   ```

2. Otevři nové okno PowerShellu ve složce s repozitářem a jednou povol podřízené relace. Windows si řeknou o práva správce:

   ```powershell
   py windows\probe.py povolit
   ```

3. Spusť zkoušku. Otevře se okno s druhou plochou. Když bude chtít heslo, zadej ho tam. Pak nehýbej myší a nic nekopíruj, dokud se okno nezavře:

   ```powershell
   py windows\probe.py
   ```

4. Pokud to prošlo, zkus ještě zamčený počítač. Ulož si rozdělanou práci, program počítač sám zamkne. Po půl minutě se odemkni:

   ```powershell
   py windows\probe.py --zamek
   ```

5. Ulož si vypsaný text a složku `hands-probe-...`, kterou program vypíše. Snímky v ní ukazují jen druhou plochu.

## Když to nejde

- **Okno chce heslo znovu.** Nesedělo. Patří tam heslo k účtu, ne PIN. U účtu Microsoft si Windows můžou pamatovat starší heslo: zamkni počítač (Win+L), zvol Možnosti přihlášení, ikonu klíče, a přihlas se jednou heslem.
- **Relace se nepřipojí a Vzdálená plocha je vypnutá.** Zapni ji v Nastavení → Systém → Vzdálená plocha a zkus to znovu. Počítač pak přijímá vzdálená připojení ze sítě, proto ji po zkoušce zase vypni.
- **Okno nepřijme heslo.** Zkontroluj Nastavení → Účty → Možnosti přihlášení, jestli není povolené jen přihlášení přes Windows Hello.
- **Windows nejdou vypnout.** Druhá relace ještě běží: Správce úloh → Uživatelé → Odhlásit tu druhou.

## Úklid

```powershell
py windows\probe.py zakazat
```
