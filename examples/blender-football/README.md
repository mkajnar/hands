# Demo: a bouncing football in Blender

**English** · [Česky](README.cs.md) · [Back to Hands](../../README.md)

`hands` opens Blender on its separate screen. With the mouse and the keyboard it deletes the default scene, opens the Python console and types the steps one by one: the ball from 32 leather panels, the pitch, the goal, the motion and the camera. Then it starts the animation. Your own desktop stays free the whole time.

![Hands builds the scene in Blender](../../docs/blender-football.gif)

[Watch the video](../../docs/blender-football.mp4) (31 s). It comes from an earlier version of the demo, where the steps had Czech names.

The steps are ready in this folder. The demo shows how `hands` controls a large application, not how a model designs a scene.

## Run it

You need [Hands on Windows 11](../../README.md#windows-11) with the separate screen, and Blender installed in Program Files. It has been tried with Blender 5.2.

```
py examples\blender-football\demo.py
```

| Command | What it does |
|---|---|
| `demo.py` | as fast as it goes, about 20 seconds |
| `demo.py --slow` | slower, for an audience |
| `demo.py football.mp4` | also records the whole separate screen; needs ffmpeg 8 or newer in `PATH` |

- The recording shows everything on the separate screen, including your wallpaper, desktop icons and taskbar. Look at it before you share it.
- An existing video with the same name is overwritten.
- Windows draws the separate screen about 30 times a second, so a recording cannot be smoother than that.
- Each run closes the Blender from the previous run of the demo, and no other.
- The finished scene is saved as `%LOCALAPPDATA%\hands\blender-football\football.blend`.

## Files

| File | What is in it |
|---|---|
| `demo.py` | the mouse and the keyboard: everything `hands` does |
| `steps.py` | the steps typed into the console, with the movement of the view |
| `scene.py` | the ball, the pitch, the goal, the motion and the camera |
| `record.py` | the recording |
