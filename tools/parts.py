"""The small pictures on the desktop: processor, memory, lightning bolt, safe, house, server and satellite. Made with Blender.
    pip install bpy ; python3 parts.py cpu|ram|bolt|safe|house|house-dark|server|satellite out.png HEIGHT SAMPLES"""
import sys, math, random, bpy
from mathutils import Vector
what, out, H, SPP = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene

def mat(name, col, metal=0.0, rough=.5, coat=0, glow=0, bump=0, scale=60, trans=0, glowcol=None):
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links
    I = next(x for x in n if x.type == "BSDF_PRINCIPLED").inputs
    I["Base Color"].default_value = (*col, 1); I["Metallic"].default_value = metal; I["Roughness"].default_value = rough
    I["Coat Weight"].default_value = coat; I["Coat Roughness"].default_value = .05; I["Transmission Weight"].default_value = trans
    if glow: I["Emission Color"].default_value = (*(glowcol or col), 1); I["Emission Strength"].default_value = glow
    if bump:
        x = n.new("ShaderNodeTexNoise"); x.inputs["Scale"].default_value = scale; p = n.new("ShaderNodeBump"); p.inputs["Strength"].default_value = bump; p.inputs["Distance"].default_value = .02
        l.new(x.outputs[0], p.inputs["Height"]); l.new(p.outputs[0], I["Normal"])
    return m

def fin(o, m, bev=0, seg=4):
    o.data.materials.append(m)
    if bev:
        b = o.modifiers.new("b", "BEVEL"); b.width = bev; b.segments = seg; b.limit_method = "ANGLE"; b.angle_limit = .5
    for p in o.data.polygons: p.use_smooth = True
    w = o.modifiers.new("w", "WEIGHTED_NORMAL"); w.keep_sharp = True
    return o

def box(x, y, z, w, d, h, m, bev=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z + h / 2)); o = bpy.context.object; o.scale = (w, d, h)
    bpy.ops.object.transform_apply(location=False, rotation=False); return fin(o, m, bev)

def cyl(x, y, z, r, h, m, bev=0, v=96):
    bpy.ops.mesh.primitive_cylinder_add(vertices=v, radius=r, depth=h, location=(x, y, z + h / 2)); return fin(bpy.context.object, m, bev)

def tor(x, y, z, R, r, m):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, major_segments=96, minor_segments=24, location=(x, y, z)); return fin(bpy.context.object, m)

def poly(pts, z, h, m, bev=0):
    me = bpy.data.meshes.new("p"); n = len(pts)
    me.from_pydata([(x, y, z) for x, y in pts] + [(x, y, z + h) for x, y in pts], [], [tuple(reversed(range(n))), tuple(range(n, 2 * n))] + [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])
    o = bpy.data.objects.new("p", me); S.collection.objects.link(o); bpy.context.view_layer.objects.active = o; return fin(o, m, bev)

def rrect(w, d, r, cx=0, cy=0, k=8):
    P = []
    for sx, sy, a in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(k + 1):
            t = math.radians(a + 90 * i / k); P.append((cx + sx * (w / 2 - r) + r * math.cos(t), cy + sy * (d / 2 - r) + r * math.sin(t)))
    return P

gold = mat("gold", (1, .68, .24), 1, .2); chip = mat("chip", (.02, .021, .025), 0, .4, bump=.2, scale=200); cap = mat("cap", (.5, .35, .2), 0, .4); sol = mat("sol", (.8, .82, .85), 1, .28); ink = mat("ink", (.42, .45, .5), 0, .6)
random.seed(3); tilt, spin, asp = 24, 0, 1    # how it is turned towards you
if what == "cpu":
    sub = mat("sub", (.01, .115, .07), 0, .35, coat=.8, bump=.08); lid = mat("lid", (.80, .82, .86), 1, .24, bump=.05, scale=20); eng = mat("eng", (.30, .32, .36), 1, .5)
    poly(rrect(10, 10, .25), 0, .3, sub, .04)
    poly(rrect(8.7, 8.7, .55), .3, .28, lid, .06); poly(rrect(7.5, 7.5, .75), .5, .42, lid, .16)
    for i, w in enumerate((3.9, 2.7, 4.6, 3.3)): box(-2.9 + w / 2, 1.9 - i * .78, .92, w, .26 if i else .44, .012, eng)
    box(2.35, -2.3, .92, 1.1, 1.1, .012, eng)
    for i in range(22):
        for s in (-1, 1): box(-4.4 + i * .42, s * 4.68, .3, .22, .34, .02, gold); box(s * 4.68, -4.4 + i * .42, .3, .34, .22, .02, gold)
    poly([(-4.95, -4.95), (-4.3, -4.95), (-4.95, -4.3)], .3, .03, gold); spin = 32; tilt = 36; size = 14
elif what == "ram":
    pcb = mat("pcb", (.008, .05, .035), 0, .32, coat=.8, bump=.08); 
    P = [(-6.9, -1.6), (.55, -1.6), (.55, -1.2), (.85, -1.2), (.85, -1.6), (6.9, -1.6), (6.9, .1), (6.6, .25), (6.6, .7), (6.9, .85), (6.9, 1.75), (-6.9, 1.75), (-6.9, .85), (-6.6, .7), (-6.6, .25), (-6.9, .1)]
    for oy in (2.3, -2.3):
        poly([(x, y + oy) for x, y in P], 0, .16, pcb, .02)
        for i in range(56):
            x = -6.6 + i * .24
            if not .4 < x < 1: box(x, oy - 1.32, .16, .15, .5, .015, gold)
        for i in range(8):
            x = -5.75 + i * 1.64; box(x, oy + .5, .17, 1.25, 1.55, .17, chip, .03); cyl(x - .45, oy + 1.08, .34, .05, .01, ink)
            for j, w in enumerate((.75, .5)): box(x - .05, oy + .65 - j * .25, .34, w, .07, .006, ink)
            for k in range(4):
                if random.random() < .85: box(x - .5 + k * .33, oy - .62, .16, .2, .11, .07, sol, .01); box(x - .5 + k * .33, oy - .62, .165, .11, .12, .085, cap, .01)
        box(.1, oy - .98, .16, .7, .34, .1, chip, .02)
    spin = -33; tilt = 30; size = 14.4; asp = 1.16
elif what == "bolt":
    b = mat("bolt", (.0, .10, .85), .25, .10, coat=1, glow=.55, glowcol=(.0, .10, 1)); core = mat("core", (.05, .35, 1), 0, .3, glow=1, glowcol=(.10, .52, 1))
    P = [(1.0, 5.2), (-2.75, -.55), (-.35, -.55), (-1.55, -5.2), (2.85, 1.15), (.35, 1.15), (2.6, 5.2)]
    poly(P, 0, .9, b, .26); c = sum(x for x, _ in P) / 7, sum(y for _, y in P) / 7
    poly([(c[0] + (x - c[0]) * .5 - .02, c[1] + (y - c[1]) * .7) for x, y in P], .86, .09, core, .04); tilt = 16; size = 11.4; asp = .66; spin = -6
elif what.startswith("house"):
    red = mat("red", (.42, .035, .025), 0, .55, bump=.15, scale=12); white = mat("white", (.85, .87, .9), 0, .5); roof = mat("roof", (.035, .045, .06), .2, .5, bump=.3, scale=16)
    warm = mat("warm", (1, .55, .18), 0, .4, glow=2.2, glowcol=(1, .42, .06)) if what == "house" else mat("glass", (.02, .035, .06), .1, .12, coat=1); wood = mat("wood", (.09, .05, .03), 0, .6); st = mat("st", (.75, .78, .82), 1, .3)
    me = bpy.data.meshes.new("h"); a, b, h, t = 3.0, 2.2, 2.7, 4.7
    me.from_pydata([(-a, -b, 0), (a, -b, 0), (a, b, 0), (-a, b, 0), (-a, -b, h), (a, -b, h), (a, b, h), (-a, b, h), (-a, 0, t), (a, 0, t)], [], [(3, 2, 1, 0), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 9, 5), (3, 0, 4, 8, 7), (4, 5, 9, 8), (6, 7, 8, 9)])
    o = bpy.data.objects.new("h", me); S.collection.objects.link(o); o.data.materials.append(red)
    L = math.hypot(b + .45, (t - h) * (b + .45) / b); an = math.atan2(t - h, b)
    for q in (-1, 1):
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, q * (b + .45) / 2, t - (t - h) * (b + .45) / b / 2 + .12), rotation=(-q * an, 0, 0)); p = bpy.context.object; p.scale = (2 * a + .9, L + .1, .2); bpy.ops.object.transform_apply(location=False, rotation=False); fin(p, roof, .05)
    for x in (-1.75, 1.75):
        box(x, -b - .04, 1.0, 1.3, .12, 1.25, white, .03); box(x, -b - .09, 1.12, 1.05, .1, 1.0, warm); box(x, -b - .15, 1.12, .07, .05, 1.0, white); box(x, -b - .15, 1.58, 1.05, .05, .07, white)
    box(0, -b - .05, 0, 1.15, .14, 2.05, white, .03); box(0, -b - .11, .06, .9, .1, 1.85, wood, .02); cyl(.3, -b - .2, .95, .06, .06, st)
    box(a + .04, 0, 1.0, .12, 1.3, 1.25, white, .03); box(a + .09, 0, 1.12, .1, 1.05, 1.0, warm); box(-1.7, .9, 3.2, .62, .62, 1.9, wood, .05)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.05, location=(1.75, -.35, 5.75), segments=48, ring_count=24); d_ = bpy.context.object; d_.scale = (1, 1, .32); d_.rotation_euler = (math.radians(52), 0, math.radians(-34)); fin(d_, st); cyl(1.75, -.1, 4.3, .07, 1.2, st)
    spin = -28; tilt = 62; size = 13.4
elif what == "server":
    case = mat("case", (.045, .055, .07), .7, .36, coat=.3); face = mat("face", (.012, .015, .02), .3, .42); bay = mat("bay", (.10, .12, .15), .8, .3); st = mat("st", (.62, .66, .72), 1, .26); on = mat("on", (.1, 1, .5), 0, .3, glow=5, glowcol=(.08, 1, .42)); amb = mat("amb", (1, .55, .05), 0, .3, glow=4, glowcol=(1, .45, .02))
    box(0, 0, 0, 5.2, 5.6, 7.6, case, .22); box(0, -2.78, .35, 4.6, .12, 6.9, face, .05)
    for u in range(4):
        z = .55 + u * 1.68; box(0, -2.86, z, 4.35, .14, 1.5, case, .05)
        for i in range(4): box(-1.62 + i * .8, -2.96, z + .16, .7, .12, 1.18, bay, .04); box(-1.62 + i * .8, -3.03, z + .3, .5, .08, .12, st, .02)
        box(1.72, -2.96, z + .92, .2, .1, .2, on, .03); box(1.72, -2.96, z + .5, .2, .1, .2, amb if u % 2 else on, .03)
    for x in (-2, 2): box(x, -2, -.25, .7, .7, .25, face, .05); box(x, 2, -.25, .7, .7, .25, face, .05)
    spin = 30; tilt = 66; size = 11.6
elif what == "satellite":
    foil = mat("foil", (1, .60, .16), 1, .26, bump=.7, scale=5); cell = mat("cell", (.012, .05, .24), .3, .18, coat=1); line = mat("line", (.7, .75, .82), 1, .3); st = mat("st", (.84, .86, .9), 1, .22); led = mat("led", (1, .15, .1), 0, .3, glow=6)
    box(0, 0, -1, 1.9, 1.9, 2.4, foil, .1); cyl(0, 0, 1.4, .75, .35, st, .06)
    for q in (-1, 1):
        box(q * 1.35, 0, .1, .9, .16, .16, st)
        for k in range(3):
            x = q * (2.75 + k * 1.95); box(x, 0, .1, 1.8, 2.5, .1, st, .02); box(x, 0, .19, 1.66, 2.36, .03, cell)
            for i in range(1, 4): box(x - .83 + i * .415, 0, .215, .03, 2.36, .012, line)
            for i in range(1, 5): box(x, -1.18 + i * .472, .215, 1.66, .03, .012, line)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.35, location=(0, -1.75, .2), segments=64, ring_count=32); d_ = bpy.context.object; d_.scale = (1, .36, 1); fin(d_, st); cyl(0, -2.9, .15, .1, .1, led)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=.05, depth=1.3, location=(0, -2.4, .2), rotation=(math.radians(90), 0, 0)); fin(bpy.context.object, st)
    spin = 24; tilt = 40; size = 11.6; asp = 1.5
else:
    body = mat("body", (.10, .20, .24), .55, .34, coat=.5, bump=.12, scale=40); door = mat("door", (.15, .30, .34), .6, .28, coat=.6, bump=.08, scale=40); st = mat("st", (.82, .84, .88), 1, .2); ok = mat("ok", (.1, 1, .5), 0, .3, glow=6)
    poly(rrect(9.6, 9.6, .9), 0, 2.4, body, .22); poly(rrect(7.9, 7.9, .6), 2.2, .55, door, .14)
    for y in (2.5, -2.5): cyl(-4.05, y, 2.2, .3, .7, st, .06); 
    tor(.35, 0, 2.95, 1.75, .17, st); cyl(.35, 0, 2.7, 1.0, .5, st, .09); cyl(.35, 0, 3.15, .55, .22, st, .08)
    for i in range(5):
        a = math.radians(72 * i + 18); r = 1.38
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=.12, depth=1.1, location=(.35 + r * math.cos(a), r * math.sin(a), 2.98), rotation=(0, math.radians(90), a)); fin(bpy.context.object, st)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=.3, location=(.35 + 1.95 * math.cos(a), 1.95 * math.sin(a), 2.98)); fin(bpy.context.object, st)
    cyl(2.75, 2.75, 2.72, .24, .14, ok, .04); tilt = 24; spin = -14; size = 12.6

cam = bpy.data.cameras.new("c"); co = bpy.data.objects.new("c", cam); S.collection.objects.link(co); S.camera = co
cam.lens = 85; cam.sensor_fit = "VERTICAL"; cam.sensor_height = 24
piv = bpy.data.objects.new("piv", None); S.collection.objects.link(piv)
for o in list(S.collection.objects):
    if o.type == "MESH": o.parent = piv
piv.rotation_euler = (0, 0, math.radians(spin))
d = size * 85 / 24
t = math.radians(tilt); T = Vector((0, 0, {"safe": 1.6, "house": 2.6, "house-dark": 2.6, "server": 3.7}.get(what, .3))); co.location = T + Vector((0, -d * math.sin(t), d * math.cos(t))); co.rotation_euler = (T - co.location).to_track_quat("-Z", "Y").to_euler()

def area(loc, w, h, e, col=(1, 1, 1)):
    L = bpy.data.lights.new("a", "AREA"); L.shape = "RECTANGLE"; L.size = w; L.size_y = h; L.energy = e * (.4 if what == "bolt" else 1); L.color = col
    o = bpy.data.objects.new("a", L); S.collection.objects.link(o); o.location = loc; o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
area((-13, 8, 18), 8, 18, 4200); area((15, 4, 12), 4, 20, 2400, (.7, .86, 1)); area((2, 22, 10), 24, 4, 2600, (.85, .95, 1)); area((0, -16, 20), 16, 3, 900, (1, .93, .84))
wo = bpy.data.worlds.new("w"); S.world = wo; wo.use_nodes = True; n = wo.node_tree.nodes; l = wo.node_tree.links
g = n.new("ShaderNodeTexGradient"); tc = n.new("ShaderNodeTexCoord"); mp = n.new("ShaderNodeMapping"); mp.inputs["Rotation"].default_value = (0, .6, 1.05); mp.inputs["Location"].default_value = (.5, 0, 0)
r = n.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].color = (.03, .045, .07, 1); r.color_ramp.elements[1].color = (.95, .97, 1, 1); e = r.color_ramp.elements.new(.55); e.color = (.20, .23, .28, 1)
l.new(tc.outputs["Generated"], mp.inputs[0]); l.new(mp.outputs[0], g.inputs[0]); l.new(g.outputs[0], r.inputs[0]); l.new(r.outputs[0], next(x for x in n if x.type == "BACKGROUND").inputs[0])
S.render.engine = "CYCLES"; C = S.cycles; C.device = "CPU"; C.samples = SPP; C.use_denoising = True; C.sample_clamp_indirect = 6
S.render.film_transparent = True; S.render.resolution_y = H; S.render.resolution_x = round(H * asp); S.render.resolution_percentage = 100
S.view_settings.view_transform = "Standard" if what == "bolt" else "AgX"; S.view_settings.look = "None" if what == "bolt" else "AgX - Medium High Contrast"
S.render.image_settings.file_format = "PNG"; S.render.image_settings.color_mode = "RGBA"; S.render.filepath = out
bpy.ops.render.render(write_still=True)
