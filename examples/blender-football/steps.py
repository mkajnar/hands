"""The scene built step by step before the eyes of the viewer. Runs in the Python console of Blender, see demo.py."""
import bpy, math, sys
from pathlib import Path
from mathutils import Vector
import scene
from scene import D, S, R

SLOW, OUT = sys.argv[-2] == "slow", Path(sys.argv[-1])
TICKS, PANEL = (40, .12) if SLOW else (14, .03)


def done(step):
    """Tell demo.py that the step has ended, with the movement of the view."""
    bpy.app.timers.register(lambda: (OUT / "step").write_text(step) and None, first_interval=.1)


def views():
    for area in bpy.context.window_manager.windows[0].screen.areas:
        if area.type == "VIEW_3D":
            yield area.spaces[0]


def fly(target, distance, height, turn, step=None):
    for s in views():
        r = s.region_3d
        r.view_perspective, s.shading.type, s.clip_start = "PERSP", "MATERIAL", .005
        a, b = math.radians(turn), math.radians(height)
        start = r.view_location.copy(), r.view_distance, r.view_rotation.copy()
        end = Vector(target), distance, Vector((math.sin(a), -math.cos(a), math.tan(b))).to_track_quat("Z", "Y")
        count = [0]

        def tick():
            count[0] += 1
            k = min(count[0] / TICKS, 1)
            k = k * k * (3 - 2 * k)
            r.view_location = start[0].lerp(end[0], k)
            r.view_distance = start[1] * (end[1] / start[1]) ** k
            r.view_rotation = start[2].slerp(end[2], k)
            if count[0] < TICKS:
                return .025
            if step:
                done(step)

        bpy.app.timers.register(tick)


def ball():
    """The 32 leather panels appear one by one, from the bottom."""
    o = scene.ball()
    full, n = o.data, 14 * 14  # triangles in one sector of a panel
    verts, faces = [v.co.copy() for v in full.vertices], [tuple(p.vertices) for p in full.polygons]
    index, panels, at = [p.material_index for p in full.polygons], [], 0
    for k in range(32):
        size = (5 if k < 12 else 6) * n
        panels.append(slice(at, at + size))
        at += size
    panels.sort(key=lambda p: sum(verts[j].z for f in faces[p] for j in f) / len(faces[p]))
    o.data, count = D.meshes.new("Empty"), [0]

    def tick():
        count[0] += 1
        if count[0] > 32:
            o.data = full
            return done("ball")
        shown = panels[:count[0]]
        m = D.meshes.new("Part")
        m.from_pydata(verts, [], [f for p in shown for f in faces[p]])
        for material in full.materials:
            m.materials.append(material)
        m.polygons.foreach_set("material_index", [i for p in shown for i in index[p]])
        m.polygons.foreach_set("use_smooth", [True] * len(m.polygons))
        m.update()
        o.data = m
        return PANEL

    bpy.app.timers.register(tick, first_interval=1.2 if SLOW else .35)
    fly((0, 0, R), .75, 18, 25)


def pitch():
    scene.pitch()
    fly((0, .3, .1), 3.2, 22, 20, "pitch")


def goal():
    scene.goal()
    fly((0, .9, .4), 5, 16, -18, "goal")


def motion():
    scene.motion()
    S.frame_set(1)
    fly((0, .4, .6), 4.6, 10, 0, "motion")


def camera():
    scene.camera()
    S.eevee.taa_samples = 16
    for s in views():
        s.shading.type, s.region_3d.view_perspective, s.region_3d.view_camera_zoom = "RENDERED", "CAMERA", 29
        s.overlay.show_overlays = False
    done("camera")


def save():
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "football.blend"))
    done("save")


__all__ = ["ball", "pitch", "goal", "motion", "camera", "save"]
