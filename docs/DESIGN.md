# Design of Hands

## Goals

- Control any application: look, click, type.
- No cloud service and no extra account.
- Few dependencies, all of them Ubuntu packages.
- Typing that handles accents and capital letters.
- Background work must not take the mouse away from the user.
- The real desktop only with the user's consent.

## Code layout

```
bin/hands, bin/hands-desktop    launchers
hands/screen.py                 hands: commands, choosing an element by name, messages
hands/desktop.py                hands-desktop: commands, the daemon's rules
hands/ubuntu/                   the same two files again, with everything that talks to Ubuntu
```

What an agent sees is in the shared files, so it stays the same on every operating system. To add a system, write its `screen.py` and `desktop.py` and choose them in `hands/__init__.py`. The first lines of the Ubuntu files list what the shared code calls.

## hands: the virtual screen

![hands talks to an application on Xvfb through XTest, AT-SPI and PIL](hands.svg)

No daemon of ours runs between commands. The session state is in `$XDG_RUNTIME_DIR/hands/state.json`.

- **Clicking by name does not guess.** With several matches it lists them and fails. It refuses disabled and offscreen elements.
- **GTK4 is special.** It reports inexact positions, so `hands` invokes the element's action instead of using the mouse. Where that is impossible, the caller has to give coordinates from a screenshot.
- **Characters missing from the layout** are temporarily assigned to spare keys.
- **It ends only its own processes**, recognised by PID and start time. A reused PID is never hit.

## hands-desktop: the real desktop

On Wayland an ordinary application can neither capture the screen nor send input to other windows. The official way is `xdg-desktop-portal`: the system shows a dialog and the user allows control.

![A command talks to a daemon over a socket, the daemon talks to GNOME through the portal](hands-desktop.svg)

A portal session lives only as long as its D-Bus connection, so a daemon holds it. The picture arrives through PipeWire and GStreamer. The daemon ends with `stop`, from the sharing icon in the top bar, or after 30 idle minutes.

### The scale workaround

The tested desktop has 2560 × 1440 logical points and a 3840 × 2160 picture, a scale of 150 %. The pointer position is interpreted as pixels, but the portal also checks it against the logical size.

![Absolute positions reach only two thirds of the desktop, a relative move covers the rest](scale.svg)

`hands-desktop` therefore multiplies positions by the ratio of picture width to desktop width and covers the rest of the way with a relative move.

**This can break after an update.** It looks like a mismatch between the portal and GNOME 50, which we have not verified in their source code. Once it is fixed, the workaround will miss at any scale other than 100 %. Run `tests/check_desktop.py` after every GNOME update. `ConnectToEIS` with `libei` is probably the cleaner way; we have not tried it.

### Typing

Sending key symbols lost some letters (ť, ň, ď) and produced wrong characters for `<` and `>`. The daemon now reads the active layout with `libxkbcommon`, sends key codes, and composes accents from dead keys. If any character cannot be typed, it types nothing.

## Security

### Saved consent

`hands-desktop` asks the portal for persistent consent (`persist_mode` 2) and stores the token with mode 0600. The daemon's socket has mode 0600 too, with no further authentication. Any program under the same account can therefore control the desktop. A stricter variant would drop `persist_mode` and ask every time. The icon in the top bar shows an active connection.

### Password guard

![Before every command the daemon checks for a password dialog and refuses if there is one](password-guard.svg)

The daemon looks for a dialog with a password field in GNOME Shell's accessibility tree before every mouse or keyboard command, and again after every 40 typed characters. Limits:

- It does not recognise password fields on web pages or in ordinary applications.
- A dialog that appears while typing can catch up to 40 characters.
- The structure of the accessibility tree may change.

## Tests

`tests/run.py` drives a deliberately difficult page in Chrome: nested frames with a closed shadow DOM, delayed autocomplete, drag and drop, a canvas, a virtual grid and a modal dialog. The page reports its state to a local server, so the tool never judges itself. In Blender, a second Blender without a window opens the saved scene and checks it.

`tests/check_desktop.py` opens a full-screen window that records the events that really reached it, and compares them with the commands.

## Next steps

1. Move to `libei` and drop the scale workaround.
2. Try several monitors and scales of 100, 125 and 200 %.
3. Find elements by name on the real desktop too.
4. Offer a stricter mode that asks for consent on every start.
