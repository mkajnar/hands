# Demo: Volavka, a flight through ruined buildings in Blender

**English** · [Česky](README.cs.md) · [Back to Hands](../../README.md)

Claude Code was given the task by voice and built the scene in Blender on the separate screen of `hands`. It started modelling the ship with the mouse and keyboard shortcuts and typed the rest into Blender's Python console. The user watched in the Hands window and kept changing the brief: other colours, more detail, a night sky, better explosions.

[![Volavka flies past an explosion](../../docs/blender-volavka.jpg)](https://volavka.mikesoft.cz)

**[Watch or download the video](https://volavka.mikesoft.cz)** (10 s, Full HD, with sound; the page is in Czech). It is not in the repository because of its size.

Unlike in the [football demo](../blender-football/README.md), the steps were not prepared in advance, so there is no script here that repeats the build. The finished scene is here instead.

## What is in the scene

- **Volavka** (Czech for heron), an original fighter: a teal hull, wings pointing forward, a copper ring and three engines.
- A tunnel of broken concrete buildings with rubble, under a night sky with stars and a moon.
- Twelve explosions with fire, smoke, sparks and camera shake.
- Two cameras with cuts between them, and stereo sound computed in Blender's console.

## Open it

Open `volavka.blend` in Blender 5.2; the sound is stored inside. The animation has 250 frames at 24 per second. **Render > Render Animation** saves pictures into the folder `snimky` next to the scene.

The final video was put together from the pictures and the sound by ffmpeg, outside `hands`.
