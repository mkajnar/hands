"""A bouncing football. The steps in order: ball(), pitch(), goal(), motion(), camera()."""
import bpy, math
from mathutils import Vector
R, FPS, END = 0.11, 60, 300
D, S = bpy.data, bpy.context.scene

def material(name, color, rough=.5, setup=None):
    m = D.materials.new(name); m.use_nodes = True; n, l = m.node_tree.nodes, m.node_tree.links
    b = next(x for x in n if x.type == "BSDF_PRINCIPLED"); b.inputs["Base Color"].default_value = (*color, 1); b.inputs["Roughness"].default_value = rough
    if setup: setup(n, l, b)
    m.diffuse_color = (*color, 1); return m

def leather(n, l, b):
    t, u = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeBump"); c = n.new("ShaderNodeTexCoord")
    t.inputs["Scale"].default_value = 900; u.inputs["Strength"].default_value = .08; u.inputs["Distance"].default_value = .001
    l.new(c.outputs["Object"], t.inputs["Vector"]); l.new(t.outputs[0], u.inputs["Height"]); l.new(u.outputs[0], b.inputs["Normal"])

def add(name, verts, faces, mats=(), index=None, parent=None):
    me = D.meshes.new(name); me.from_pydata(verts, [], faces); [me.materials.append(m) for m in mats]
    if index: me.polygons.foreach_set("material_index", index)
    me.update(); o = D.objects.new(name, me); bpy.context.collection.objects.link(o); o.parent = parent; return o

def ball():
    """12 black pentagons and 20 white hexagons, each one convex with a seam around it."""
    g = (1 + 5 ** .5) / 2
    V = [Vector(p).normalized() for p in ((0,1,g),(0,-1,g),(0,1,-g),(0,-1,-g),(1,g,0),(-1,g,0),(1,-g,0),(-1,-g,0),(g,0,1),(-g,0,1),(g,0,-1),(-g,0,-1))]
    e = min((a - b).length for a in V for b in V if a != b) * 1.01
    near = {i: [j for j in range(12) if j != i and (V[i] - V[j]).length < e] for i in range(12)}
    third = lambda i, j: V[i] + (V[j] - V[i]) / 3
    def around(points):
        c = sum(points, Vector()) / len(points); x = (points[0] - c).normalized(); y = c.normalized().cross(x)
        return c, sorted(points, key=lambda p: math.atan2((p - c).dot(y), (p - c).dot(x)))
    panels = [(0, *around([third(i, j) for j in near[i]])) for i in range(12)]
    panels += [(1, *around([third(a, b) for a in t for b in t if a != b])) for i in range(12) for j in near[i] for k in near[i] if i < j < k and k in near[j] for t in [(i, j, k)]]
    N, verts, faces, index, seen = 14, [], [], [], {}
    def vertex(c, a, b, r, s):
        u = 1 - (1 - r / N) ** 2; p = c + (a + (b - a) * (s / r if r else 0) - c) * u
        p = p.normalized() * R * (1 - .035 * math.exp(-((1 - u) / .05) ** 2) + .006 * (1 - u * u)); k = tuple(round(v, 6) for v in p)
        if k not in seen: seen[k] = len(verts); verts.append(p)
        return seen[k]
    for kind, c, ring in panels:
        for a, b in zip(ring, ring[1:] + ring[:1]):
            for r in range(1, N + 1):
                for s in range(r):
                    faces.append((vertex(c, a, b, r - 1, s), vertex(c, a, b, r, s), vertex(c, a, b, r, s + 1))); index.append(kind)
                    if s < r - 1: faces.append((vertex(c, a, b, r - 1, s), vertex(c, a, b, r, s + 1), vertex(c, a, b, r - 1, s + 1))); index.append(kind)
    o = add("Ball", verts, faces, (material("Black leather", (.012, .012, .014), .32, leather), material("White leather", (.86, .86, .84), .36, leather)), index)
    o.data.polygons.foreach_set("use_smooth", [True] * len(faces)); o.location.z = R
    print("panels", len(panels), "faces", len(faces)); return o

def pitch():
    def grass(n, l, b):
        c, w, r, t, u, m = (n.new("ShaderNode" + k) for k in ("TexCoord", "TexWave", "ValToRGB", "TexNoise", "Bump", "MixRGB"))
        w.inputs["Scale"].default_value = .35; w.bands_direction = "X"; w.wave_profile = "SIN"
        r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = .48, .52
        r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = (.030, .115, .018, 1), (.052, .175, .028, 1)
        t.inputs["Scale"].default_value, t.inputs["Detail"].default_value = 260, 8; m.blend_type = "MULTIPLY"; m.inputs[0].default_value = .75
        u.inputs["Strength"].default_value, u.inputs["Distance"].default_value = .9, .02
        for a, z in ((c.outputs["Object"], w.inputs["Vector"]), (c.outputs["Object"], t.inputs["Vector"]), (w.outputs[0], r.inputs[0]), (r.outputs[0], m.inputs[1]), (t.outputs[0], m.inputs[2]), (m.outputs[0], b.inputs["Base Color"]), (t.outputs[0], u.inputs["Height"]), (u.outputs[0], b.inputs["Normal"])): l.new(a, z)
    p = add("Grass", [(-30, -8, 0), (30, -8, 0), (30, 45, 0), (-30, 45, 0)], [(0, 1, 2, 3)], [material("Grass", (.05, .17, .03), .9, grass)])
    import random; random.seed(8); v, f = [], []
    for _ in range(60000):
        x, y = random.uniform(-2.6, 2.6), random.uniform(-2.2, 3.2); a = random.uniform(0, 6.28); h = random.uniform(.010, .024); w = .0011; k = random.uniform(-.008, .008); q = random.uniform(-.008, .008)
        i = len(v); v += [(x - w * math.cos(a), y - w * math.sin(a), 0), (x + w * math.cos(a), y + w * math.sin(a), 0), (x + k, y + q, h)]; f.append((i, i + 1, i + 2))
    add("Blades", v, f, [material("Blade", (.075, .24, .035), .7)])
    white = material("Line", (.8, .8, .8), .9)
    add("Line", [(-30, 2.44, .012), (30, 2.44, .012), (30, 2.56, .012), (-30, 2.56, .012)], [(0, 1, 2, 3)], [white]); return p

def goal():
    m = material("Goal", (.9, .9, .9), .25); y, w, h, d = 2.5, 1.5, 1.0, .7
    c = D.curves.new("Posts", "CURVE"); c.dimensions = "3D"; c.bevel_depth = .03; c.bevel_resolution = 6; c.materials.append(m)
    for pts in ([(-w, y, 0), (-w, y, h), (w, y, h), (w, y, 0)],):
        s = c.splines.new("POLY"); s.points.add(len(pts) - 1); [setattr(a, "co", (*b, 1)) for a, b in zip(s.points, pts)]
    bpy.context.collection.objects.link(D.objects.new("Posts", c))
    n, k = 40, 14; v = [(-w + 2 * w * i / n, y + d * math.sin(j / k * 1.57), h * math.cos(j / k * 1.57)) for j in range(k + 1) for i in range(n + 1)]
    f = [(j * (n + 1) + i, j * (n + 1) + i + 1, (j + 1) * (n + 1) + i + 1, (j + 1) * (n + 1) + i) for j in range(k) for i in range(n)]
    o = add("Net", v, f, [m]); z = o.modifiers.new("Strings", "WIREFRAME"); z.thickness = .006; return o

def motion():
    """Free fall and bounces: g = 9.81, each bounce keeps 78 % of the speed. The ball squashes on contact and spins in flight."""
    b = D.objects["Ball"]; rig = D.objects.new("Motion", None); rig.empty_display_size = .15; bpy.context.collection.objects.link(rig); b.parent = rig; b.location = (0, 0, 0)
    G, K, T = 9.81, .78, .05; h, v, x, vx, angle, contact, vmax = 1.35, 0., -1.35, .62, 0., None, (2 * G * 1.35) ** .5
    b.rotation_mode = "XYZ"; b.rotation_euler = (.3, .2, 0); STEP = 20; dt = 1 / FPS / STEP; hits = []
    for f in range(1, END + 1):
        q = 0
        if contact: q = .30 * contact[1] / vmax * math.sin(math.pi * min(contact[0] / T, 1))
        s = 1 - q; rig.location = (x, 0, h + R * s); rig.scale = (1 + q * .45, 1 + q * .45, s); b.rotation_euler.y = angle
        for o, k in ((rig, "location"), (rig, "scale"), (b, "rotation_euler")): o.keyframe_insert(k, frame=f)
        for _ in range(STEP):
            if contact:
                contact[0] += dt
                if contact[0] >= T: v = contact[1] * K; contact = None
            else:
                v -= G * dt; h += v * dt
                if h <= 0:
                    h = 0; vx *= .93; hits.append(f)
                    if -v > .35: contact = [0, -v]
                    v = 0
            x += vx * dt; angle += vx / R * dt * (.55 if h > .01 else 1)
            if h == 0 and not contact: vx *= 1 - .35 * dt
    print("bounces at frames", sorted(set(hits))[:9]); S.frame_start, S.frame_end = 1, END; S.render.fps = FPS

def camera():
    c = D.objects.new("Camera", D.cameras.new("Camera")); bpy.context.collection.objects.link(c); c.location = (-.2, -2.75, .5); S.camera = c
    c.rotation_euler = (Vector((0, .1, .86)) - c.location).to_track_quat("-Z", "Y").to_euler(); c.data.lens = 28; c.data.clip_end = 200
    c.data.dof.use_dof = True; c.data.dof.focus_object = D.objects["Motion"]; c.data.dof.aperture_fstop = 1.2
    s = D.objects.new("Sun", D.lights.new("Sun", "SUN")); bpy.context.collection.objects.link(s); s.data.energy = 3.6; s.data.angle = .02; s.data.color = (1, .93, .82); s.rotation_euler = (.85, .12, -.75)
    w = S.world or D.worlds.new("Sky"); S.world = w; w.use_nodes = True; n, l = w.node_tree.nodes, w.node_tree.links
    b = next(x for x in n if x.type == "BACKGROUND"); t, z, r = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = 0, .5; r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = (.42, .68, .95, 1), (.04, .20, .62, 1)
    l.new(t.outputs["Generated"], z.inputs[0]); l.new(z.outputs[2], r.inputs[0]); l.new(r.outputs[0], b.inputs[0]); b.inputs[1].default_value = 1.15
    S.render.engine = "BLENDER_EEVEE"; S.render.resolution_x, S.render.resolution_y = 1280, 720; S.render.use_motion_blur = True; S.view_settings.view_transform = "AgX"
