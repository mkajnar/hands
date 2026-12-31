---
name: hands-desktop
description: A shortcut for /hands desktop – controls the user's real desktop (Ubuntu with GNOME, Windows 11) with the local tool Hands Desktop, always with their consent. Use it for /hands-desktop. For other work with Hands there is the skill hands.
argument-hint: "<task>"
---

# Hands Desktop

Task: $ARGUMENTS

1. Load the skill `hands` (the Skill tool, arguments `desktop $ARGUMENTS`). It has the whole guide and the rules, and all of it applies. If the tool does not find it, read `~/.claude/skills/hands/SKILL.md`. If that is missing too, stop and tell the user.
2. Work with `hands-desktop`, on the real desktop. Do not switch to the separate screen of `hands`; you may only offer it when the task does not need the real desktop.
3. The connection needs consent. If the user is not at the computer, or you are not sure, follow the part "Consent from afar". Calling `/hands-desktop` is not consent by itself.
4. When the work is done, run `hands-desktop stop`.

Without a task, run only `hands-desktop status`, report the result briefly and ask for the task.
