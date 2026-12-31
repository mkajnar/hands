---
name: hands-desktop
description: Zkratka pro /hands desktop – ovládá skutečnou plochu uživatele (Ubuntu s GNOME, Windows 11) přes místní nástroj Hands Desktop, se souhlasem podle jeho nastavení. Použij při /hands-desktop. Pro ostatní práci s Hands je skill hands.
argument-hint: "<úkol>"
---

# Hands Desktop

Zadání: $ARGUMENTS

1. Načti skill `hands` (nástroj Skill, argumenty `desktop $ARGUMENTS`). Je v něm celý návod i pravidla a platí beze zbytku. Když ho nástroj nenajde, přečti `~/.claude/skills/hands/SKILL.md`. Když chybí i ten, zastav se a řekni to uživateli.
2. Pracuj variantou `hands-desktop`, tedy na skutečné ploše. Na oddělenou obrazovku `hands` nepřecházej, jen ji můžeš nabídnout, když úkol skutečnou plochu nepotřebuje.
3. O tom, jestli se před připojením ptát, rozhoduje `hands-desktop settings` (část „Nastavení“). Při `consent: "ask"` a když uživatel u počítače není, nebo si nejsi jistý, postupuj podle části „Souhlas na dálku“; vyvolání `/hands-desktop` samo souhlas není. Při `consent: "never"` se neptej.
4. Po práci spusť `hands-desktop stop`.

Bez zadání spusť jen `hands-desktop status`, stručně napiš výsledek a zeptej se na úkol.
