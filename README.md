# Hands

**English** · [Česky](README.cs.md)

Eyes, a mouse and a keyboard for AI agents on Ubuntu and [Windows 11](#windows-11). Hands controls any application from the command line, with no cloud service and no extra account.

![An agent uses hands on a virtual screen and hands-desktop on the real desktop after the user consents](docs/overview.svg)

| Command | Where it works | What it is for |
|---|---|---|
| `hands` | a separate screen | background work that never disturbs the user |
| `hands-desktop` | the real desktop, GNOME or [Windows 11](#windows-11), with the user's consent | work in windows the user already has open |

Both commands are plain Python. Neither contains a model or makes decisions: the agent looks at a screenshot, decides, and sends the next command.

> **Private by design: with a local model, nothing leaves your computer.** Hands itself sends nothing anywhere. Give it a model that runs on your own machine and the screenshots stay there too. **The best choices are [Strata and Basalt](#local-models).**

> **Status: working prototype.** It has been tried on one computer only. There, all 22 tests of `hands` and all 18 checks of `hands-desktop` pass. Read [Security](#security) before you connect it to a real desktop.

## What is new

### 31 December 2026: Windows 11

Both commands also run on [Windows 11](#windows-11), with nothing but Python. There `hands` has a separate screen of 2560 × 1440, where an arrow shows you the agent's mouse.

**[See the demo with Blender](examples/blender-football/README.md):** `hands` opens Blender on the separate screen and builds a scene with a bouncing football in about 20 seconds. [Watch the video](docs/blender-football.mp4) (31 s).

[![Hands builds a scene with a bouncing football in Blender](docs/blender-football.gif)](examples/blender-football/README.md)

**[A second demo, Volavka](examples/blender-volavka/README.md):** from spoken instructions, an agent built a fighter's flight through ruined buildings in Blender. [Watch or download the video](https://volavka.mikesoft.cz) (10 s).

[![Volavka flies past an explosion](docs/blender-volavka.jpg)](examples/blender-volavka/README.md)

### 30 December 2026: faster, and several steps in one call

The same task, filling in a form in Chrome and taking a screenshot, now takes **0.85 s instead of 4.5 s**, and the agent needs **one call instead of six**.

- **Several steps in one call.** [`--then`](#several-steps-in-one-call) joins commands, `wait` waits for a text or a still picture, and `look -` shows the screenshot to the agent directly.
- **Waiting for the picture, not for a clock.** `hands` watches the screen and continues once the application has drawn its answer. Before, it waited for a fixed time.
- **A faster password check.** `hands-desktop` looks for a password dialog before every mouse or keyboard command. That took 950 ms on the tested desktop, now it takes 4 ms.
- **A stricter password check.** While typing it looks after every 10 characters instead of 40, so less text can end up in a password dialog.
- **A skill for Claude Code.** It teaches the agent to use all of this, see [Use from Claude Code](#use-from-claude-code).
- **More tests.** `hands` has 22 instead of 17, and `hands-desktop` can be checked [without touching your desktop](#test).

| Command | Before | Now |
|---|---|---|
| `hands type`, 50 characters | 1280 ms | 267 ms |
| `hands type`, 20 Czech characters | 1247 ms | 200 ms |
| `hands scroll` | 1262 ms | 383 ms |
| `hands click NAME` | 273 ms | 202 ms |
| `hands key` | 97 ms | 210 ms |
| `hands hover` | 172 ms | 208 ms |
| `hands-desktop look` | 582 ms | 203 ms |
| `hands-desktop type`, 40 characters | 1059 ms | 328 ms |
| `hands-desktop drag` | 1482 ms | 920 ms |

`key` and `hover` are slower on purpose: they now wait for the application to answer. All times are medians from one computer. Those of `hands-desktop` come from a separate GNOME, where the password check was already fast, so they do not include that improvement.

## Install

Hands is developed on Ubuntu 26.04 with GNOME on Wayland.

```sh
sudo apt install xvfb xauth libxtst6 libxdamage1 ffmpeg python3-gi python3-pil gir1.2-atspi-2.0 gir1.2-gstreamer-1.0 \
    gir1.2-gst-plugins-base-1.0 gstreamer1.0-pipewire gstreamer1.0-plugins-base
./install.sh
```

To uninstall, delete `~/.local/bin/hands`, `~/.local/bin/hands-desktop`, `~/.local/share/hands` and `~/.local/state/hands`. To update, delete the first three and run `./install.sh` again.

## Windows 11

It needs [Python](https://www.python.org) and nothing else. The commands are the same as on Ubuntu.

```powershell
py install.py --screen
hands start
```

`--screen` allows child sessions in Windows, once, as administrator; `hands` needs them. For `hands-desktop` alone, `py install.py` is enough. To turn them off again, run `py hands\windows\session.py disable`.

To uninstall, delete `~/.local/share/hands` and the files `hands`, `hands.cmd`, `hands-desktop` and `hands-desktop.cmd` in `~/.local/bin`. To update, do the same and run `py install.py` again.

### `hands` on Windows

The screen is a second sign-in of your account on the same computer, with its own mouse and keyboard. You see it in the window Hands, which goes to the taskbar after the start. The orange arrow in it shows where the agent's mouse is.

- **It needs Windows 11 Pro or higher.** On Home only `hands-desktop` runs. Remote Desktop can stay off.
- **Windows may ask for a password at the start.** Enter the password of the account, not the PIN, and only do it yourself. Hands does not see it. Later starts did not have to ask.
- **It has 2560 × 1440 pixels** at a scale of 100 %. On a smaller monitor the window shrinks, the screen inside does not.
- **Programs that start on sign-in do not run there a second time**, so Google Drive or Teams does not pop up. Your own sign-in is not affected.
- **It reports dialogs by itself.** When one waits for an answer, every command prints its text and buttons. `type` and `key` send nothing into a dialog that appeared without the agent knowing. Passwords and administrator prompts stay with you, and inside a remote desktop Hands sees only the picture.
- **It recognises a frozen application.** It sends nothing to it and says how to end it.
- **There is only one.** `HANDS_SESSION` does not work on Windows.
- **A browser needs a profile of its own**, otherwise the page would open on your desktop: `hands run chrome --user-data-dir=C:\hands-chrome --no-first-run`.
- **Some applications open your unfinished work.** Notepad, for example, restores your tabs, even unsaved ones.
- **`hands stop` signs the session out** and closes everything in it, even unsaved work. So do 30 idle minutes and closing the window Hands.

### `hands-desktop` on Windows

- **It asks at every start** and nothing is saved. When you are away, you can [agree in the conversation](#when-you-are-not-at-the-computer) instead. While it is connected, there is a red dot next to the clock (Windows may hide it under the arrow); click it to end.
- **It never runs as administrator**, even when started from an administrator's terminal. It refuses windows that do, because Windows would silently drop the input. While such a window is active, for example an administrator's terminal, not even the pointer moves: click another window first.
- **It recognises password fields**, also on web pages, if the application marks them as such. It types no characters there. All mouse and keyboard commands stop while Windows Security, an administrator prompt or the lock screen is showing.
- **It types any character**, including emoji, on any keyboard layout.
- **It says which window** a click or a text went to. Before `--enter` it reads the field back, and if the text is not there, it does not press Enter.
- **`type -`** reads the text from standard input. PowerShell 5.1 damages quotes in arguments, and `cmd` interprets `%` and `&`.

Consent is a courtesy, not a lock: Windows lets every program of the same user see the screen and send input, with or without Hands.

### When you are not at the computer

Nobody can click the dialog on the screen while you control the agent from a phone. Allow consent in the conversation once:

```
hands-desktop remote on
```

From then on the agent asks you right in the conversation, with options to choose from. After you agree, it connects with `hands-desktop start --remote`, without the dialog on the screen. The [skill](#use-from-claude-code) teaches it to ask before every connection. `hands-desktop remote off` turns it off.

Hands cannot check that the agent really asked: with `on` you rely on the agent. That is why it is off after installation. The red dot next to the clock, the password guard and the refusal of administrators' windows stay, and a locked computer stays locked.

### Settings

`hands-desktop settings` creates `~/.config/hands/settings.json` and prints it. Edit the file yourself. A change applies from the next connection, so run `hands-desktop stop` first.

| Setting | Values | What it does |
|---|---|---|
| `consent` | `"ask"` (default), `"never"` | `never`: the agent does not ask in the conversation, and Windows shows no dialog. Any agent can then connect at any time; on Windows only the icon next to the clock shows it. |
| `idle_minutes` | `30` (default), `0` = no limit | How long an unused connection lasts. |
| `remember_consent` | `true` (default), `false` | GNOME only. `false`: GNOME shows its dialog at every start. |

```json
{"consent": "never", "idle_minutes": 480, "remember_consent": true}
```

A wrong value or an unknown key stops `start` with an error. The password guard and the refusal of administrators' windows work with any setting.

The dialog appears whether the agent runs as administrator or not. Still, run it **in a terminal without administrator rights**: an active administrator's terminal blocks even the pointer.

`py tests\check_desktop_windows.py` checks it on the real desktop. It covers the screen for about 40 seconds.

## Use the virtual screen

```sh
hands start
hands run gnome-calculator
hands type "17*23" --enter
hands find 391
hands look /tmp/screenshot.png
hands stop
```

| Command | Meaning |
|---|---|
| `run COMMAND [ARG...]` | launch an application |
| `view` | watch the screen live in a window on your desktop; the window only shows, `stop` closes it |
| `look [FILE]` | save a screenshot; `look -` prints it as a data URI |
| `find [TEXT] [--all]` | list elements by name |
| `click NAME` or `click X Y` | click; `--double`, `--right`, `--role ROLE` |
| `scroll DIRECTION [N] [--at PLACE]` | turn the mouse wheel |
| `hover PLACE`, `drag FROM TO` | move the pointer, drag |
| `type TEXT [--enter]`, `key ctrl+s ...` | type text, press shortcuts |
| `wait [TEXT] [--gone]` | wait until TEXT is visible or gone; without TEXT until the picture is still |
| `start`, `status`, `stop` | manage the screen |

`PLACE` is an element name or `x,y`. Set `HANDS_SESSION=name` to run several screens side by side.

### Several steps in one call

For an agent, the slowest part is its own turn between two commands. Join steps with `--then` to save those turns:

```sh
hands click Search --then type "blue tit" --enter --then wait Results --then look -
```

All steps are checked before the first one runs. If a step fails, the rest is skipped and the output says which one it was. `look -` has to be last: Claude Code shows the picture to the model directly, without opening a file.

Commands need no pauses between them: `hands` returns once the application has drawn its first answer. For anything that arrives later, such as a page from the network, use `wait`.

## Use the real desktop

```sh
hands-desktop start
hands-desktop look /tmp/desktop.png
hands-desktop click 640 400
hands-desktop type "Hello"
hands-desktop stop
```

On the first start GNOME asks for consent. The other commands match `hands`, including `--then`, `wait` and `look -`, except that places are always coordinates in the screenshot and there is no `run` or `find`, and `wait` takes no text. `look --crop X,Y,W,H` saves a detail in full resolution.

## Use from Claude Code

A skill teaches Claude Code when and how to use both commands. It comes in [English](skills/hands-en/SKILL.md) and in [Czech](skills/hands/SKILL.md), with the same content. Both expect this repository in `~/src/hands`.

Call it with `/hands <task>`. A second, short skill adds `/hands-desktop <task>`, which goes straight to the real desktop ([English](skills/hands-desktop-en/SKILL.md), [Czech](skills/hands-desktop/SKILL.md)). It needs the first one.

Install both in one language, here in English. For Czech, copy from `skills/hands` and `skills/hands-desktop` instead:

```sh
mkdir -p ~/.claude/skills/hands ~/.claude/skills/hands-desktop
cp skills/hands-en/SKILL.md ~/.claude/skills/hands/
cp skills/hands-desktop-en/SKILL.md ~/.claude/skills/hands-desktop/
```

Claude Code reads only the copies in `~/.claude/skills`, so repeat this after every change of the skills.

## Local models

**This is the biggest advantage of Hands for private work: the tool and the model can both run on your computer, so nobody else sees your screen.**

### Best choices: Strata and Basalt

**[Strata](https://github.com/Niko1221/Strata)** and **[Basalt](https://github.com/jesdga95/basalt)** run large models on an ordinary computer: what does not fit on the graphics card stays in RAM. Both are open source (MIT), run on Ubuntu, offer the OpenAI and Anthropic APIs, and by default listen only on your computer.

| Program | Graphics card | Good to know |
|---|---|---|
| **Strata** | NVIDIA, AMD or Intel | An app with an installer. It has no telemetry, and once the model is downloaded it works without the internet. To read images it needs the extra Vision file |
| **Basalt** | only NVIDIA Blackwell, such as the RTX 50 series | One file holds the whole model, including the part that reads images. Turn that part on with `--vision dynamic` |

### Which model

The model has to read images and call tools. By their publishers' descriptions, these do:

| Model | Strata | Basalt | LM Studio | Licence |
|---|---|---|---|---|
| **[Qwen4 35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)**, the first choice | [card from 6 GB](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) | [card from 16 GB](https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt) | [22 GB of memory](https://lmstudio.ai/models/qwen/qwen4-35b-a3b) | Apache 2.0 |
| **[Mistral 5 Nano](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview)**, for powerful machines | [card from 8 GB, 40 GB together with RAM](https://huggingface.co/strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata) | [card with 32 GB and about 60 GB of RAM](https://huggingface.co/jesdga/Mistral-5-Nano-Basalt) | [55 GB of memory](https://lmstudio.ai/models/mistralai/mistral-5-nano-preview) | Mistral's own, with limits for large companies |
| [GLM-4.6V-Flash](https://huggingface.co/zai-org/GLM-4.6V-Flash) | – | – | [8 GB of memory](https://lmstudio.ai/models/zai-org/glm-4.6v-flash) | MIT |
| [Gemma 4 12B](https://huggingface.co/google/gemma-4-12B-it) | – | – | [7 GB of memory](https://lmstudio.ai/models/google/gemma-4-12b) | Apache 2.0 |
| [Qwen3-VL 8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | – | – | [6 GB of memory](https://lmstudio.ai/models/qwen/qwen3-vl-8b) | Apache 2.0 |

- **For the small models use [LM Studio](https://lmstudio.ai), not Ollama.** As of 30 December 2026, Mistral 5 Nano from Ollama accepts text only, so it cannot see screenshots. Ollama also offers models marked `cloud`, and those do not run on your computer.
- **The whole agent has to be local.** Web search or another online tool can still send data out.
- **Not tried with Hands yet.** So far Hands has been used with Claude Code. Start with a simple task on the virtual screen.

## Security

- **Consent is saved.** GNOME returns a token stored in `~/.local/state/hands/desktop.token` (mode 0600), and the next start connects without a dialog. Any program running under the same account can use the token or the daemon's socket. Delete the token to withdraw consent.
- **Screenshots can leak, but only to a cloud model.** Hands sends nothing anywhere. If a cloud model reads the screenshot, everything on the screen goes to its provider. **With a [local model](#local-models) this is not a problem: nothing is shared with anyone.**
- **Passwords belong to the user.** While GNOME shows a password dialog, `hands-desktop` refuses mouse and keyboard commands. It does not recognise password fields on web pages or in ordinary applications.
- **A click can miss.** The tool does not know what is under the pointer. If a window moves after the screenshot, the click lands elsewhere. Have the agent confirm irreversible steps first.
- **The virtual screen is not a sandbox.** Applications on it see your files and network.

The details and limits are in [docs/DESIGN.md](docs/DESIGN.md#security).

## Test

```sh
tests/run.py            # 16 tests in Chrome, 5 in Blender, 1 of launching, all on virtual screens
tests/run.py Chrome     # only some of them
```

On Windows start the screen first with `py bin\hands start`, then run `py tests\run.py`. The tests run one by one there, in about 5 minutes, and one is skipped. All 25 that can run there have passed; Blender has not been tried there. `test_dialogs.py` is only for Windows.

The Chrome tests need `google-chrome`. The Blender tests are skipped if Blender is not installed.

`tests/isolated_gnome.py [SCALE]` checks `hands-desktop` in a separate GNOME without a window: about 25 seconds, no consent, nothing on your desktop. It also needs `gir1.2-gcr-4`.

The check of the real desktop covers the screen for about 20 seconds and opens a password dialog on purpose. Do not move the mouse and **do not enter the password**; the dialog closes by itself.

```sh
bin/hands-desktop start
tests/check_desktop.py
bin/hands-desktop stop
```

## Known limits

- On Windows only one computer with one monitor at 150 % and a Czech keyboard layout has been tried.
- On Ubuntu only GNOME, one monitor and a Czech keyboard layout have been tried. Scales of 100, 125 and 200 % have been tried only in the separate GNOME.
- `hands` has a fixed screen, 1280 × 800 on Ubuntu and 2560 × 1440 on Windows. On Ubuntu it renders on the CPU, so 3D applications are slow.
- `hands-desktop` types only characters available on the active keyboard layout, including accents made with dead keys. It refuses the whole text otherwise, for example with emoji.
- `hands-desktop` ignores Caps Lock and shares the mouse and keyboard with the user.
- Behaviour on a locked screen is unknown.

## License

[MIT](LICENSE)
