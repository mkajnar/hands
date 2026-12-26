"""Blender: a user interface without element names, only picture, mouse and keys.
A second Blender without a window reads the saved scene."""
import json, shutil, subprocess, time, unittest
from common import OnScreen

BLENDER = shutil.which("blender")
READER = """
import bpy, json
s = bpy.context.scene
def location(o, f):
    s.frame_set(f)
    return [round(v, 3) for v in o.matrix_world.translation]
f = s.frame_current
print("SCENE" + json.dumps({"frame": f, "objects": {o.name: {
    "scale": [round(v, 3) for v in o.scale],
    "vertices": len(o.data.vertices) if o.type == "MESH" else None,
    "modifiers": [[m.type, getattr(m, "levels", None)] for m in o.modifiers],
    "location": location(o, f), "at1": location(o, 1), "at200": location(o, 200)} for o in s.objects}}))
"""
VIEW, CONTINUE, SAVE, FILENAME = "600,500", (638, 607), (1136, 415), (448, 415)


@unittest.skipUnless(BLENDER, "Blender is not installed")
class Blender(OnScreen):
    session = "test-blender"

    def colour(self, x, y):
        return self.screenshot().getpixel((x, y))

    def setUp(self):
        d, env = self.home(self._testMethodName)
        self.dir, self.blender_env = d, env
        # Rendering runs on the CPU: without a limit, parallel tests would steal every core.
        self.hands("run", *env, "LP_NUM_THREADS=4", BLENDER, "--factory-startup", "--window-geometry", 0, 0, 1280, 800,
                   "--gpu-backend", "opengl")
        # The Continue button: a grey area in a dark window.
        self.wait(lambda: 70 < self.colour(530, 607)[0] < 110 and self.colour(450, 607)[0] < 40, "splash screen", 25)
        # The window is visible a moment before it reacts; click again only while the button is still there.
        for _ in range(4):
            time.sleep(0.5)
            self.hands("click", *CONTINUE)
            try:
                self.wait(lambda: self.colour(530, 607)[0] < 60, "second splash page", 4)
                break
            except AssertionError:
                continue
        else:
            self.fail("the splash screen does not react")
        self.hands("click", 1000, 650)
        # The cube in the middle appears once the splash screen is gone.
        self.wait(lambda: self.colour(420, 590)[2] > 50, "splash screen to close", 5)
        self.hands("hover", VIEW)

    def tearDown(self):
        super().tearDown()
        self.hands("stop")
        self.hands("start")

    def scene(self):
        """Save the scene through the dialog and read it independently."""
        self.hands("hover", VIEW)
        self.hands("key", "ctrl+s")
        self.wait(lambda: self.colour(1080, 415)[2] > 150, "save dialog", 8)
        self.hands("click", *FILENAME, "--double")
        time.sleep(0.2)
        self.hands("key", "ctrl+a")
        self.hands("type", "result.blend", "--enter")
        time.sleep(0.2)
        self.hands("click", *SAVE)
        c = self.dir / "result.blend"
        self.wait(lambda: c.exists() and c.stat().st_size, "saved file", 8)
        r = subprocess.run([*self.blender_env, BLENDER, "-b", "--factory-startup", str(c), "--python-expr", READER],
                           capture_output=True, text=True, timeout=40)
        line = [l for l in r.stdout.splitlines() if l.startswith("SCENE")]
        self.assertTrue(line, r.stdout + r.stderr)
        return json.loads(line[0][5:])

    def search(self, shortcut, text):
        self.hands("key", shortcut)
        time.sleep(0.4)
        self.hands("type", text)
        time.sleep(0.4)
        self.hands("key", "enter")
        time.sleep(0.4)

    def test_location_scale_modifier(self):
        self.hands("click", 1189, 315, "--double")
        self.hands("key", "ctrl+a")
        self.hands("type", "3", "--enter")
        self.hands("hover", VIEW)
        self.hands("key", "s", "2", "enter", "ctrl+2")
        k = self.scene()["objects"]["Cube"]
        self.assertEqual(k["location"], [3, 0, 0])
        self.assertEqual(k["scale"], [2, 2, 2])
        self.assertEqual(k["modifiers"], [["SUBSURF", 2]])

    def test_rename_with_unicode(self):
        self.hands("key", "f2")
        time.sleep(0.4)
        self.hands("key", "ctrl+a")
        self.hands("type", "Žluťoučká ěšřů €", "--enter")
        self.assertIn("Žluťoučká ěšřů €", self.scene()["objects"])

    def test_add_undo_add(self):
        self.search("shift+a", "monkey")
        self.hands("key", "ctrl+z")
        time.sleep(0.4)
        self.search("shift+a", "torus")
        o = self.scene()["objects"]
        self.assertEqual(set(o), {"Cube", "Camera", "Light", "Torus"})
        self.assertEqual(o["Torus"]["vertices"], 576)

    def test_edit_mesh(self):
        self.hands("key", "tab")
        time.sleep(0.3)
        self.hands("key", "a")
        self.search("f3", "subdivide")
        self.hands("key", "tab")
        self.assertEqual(self.scene()["objects"]["Cube"]["vertices"], 26)

    def test_animation_on_the_timeline(self):
        self.hands("key", "i")
        time.sleep(0.3)
        self.hands("drag", "40,762", "226,762")
        self.hands("hover", VIEW)
        self.hands("key", "g", "x", "4", "enter", "i")
        s = self.scene()
        self.assertTrue(45 <= s["frame"] <= 53, s["frame"])
        self.assertEqual(s["objects"]["Cube"]["at1"], [0, 0, 0])
        self.assertEqual(s["objects"]["Cube"]["at200"], [4, 0, 0])


if __name__ == "__main__":
    unittest.main()
