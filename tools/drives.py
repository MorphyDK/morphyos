"""Models and renders the two drive pictures (hard disk and M.2 stick) with Blender.
    pip install bpy ; python3 drives.py hdd|hdd-base|hdd-arm|nvme out.png HEIGHT SAMPLES
hdd-base has no arm and hdd-arm is only the arm, so that the page can move it. Prints where the arm and the hub turn."""
import sys, math, bpy
from mathutils import Vector
what, out, H, SPP = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
what, _, part = what.partition("-")
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene

def mat(name, col, metal=0.0, rough=.5, aniso=0, bump=0, scale=200, coat=0, emit=None):
    m = bpy.data.materials.new(name); m.use_nodes = True; n = m.node_tree.nodes; l = m.node_tree.links
    b = next(x for x in n if x.type == "BSDF_PRINCIPLED"); I = b.inputs
    I["Base Color"].default_value = (*col, 1); I["Metallic"].default_value = metal; I["Roughness"].default_value = rough
    if "Anisotropic" in I: I["Anisotropic"].default_value = aniso
    if coat: I["Coat Weight"].default_value = coat; I["Coat Roughness"].default_value = .08
    if aniso:
        t = n.new("ShaderNodeTangent"); t.direction_type = "RADIAL"; t.axis = "Z"; l.new(t.outputs[0], I["Tangent"])
    if bump:
        x = n.new("ShaderNodeTexNoise"); x.inputs["Scale"].default_value = scale; x.inputs["Detail"].default_value = 4
        p = n.new("ShaderNodeBump"); p.inputs["Strength"].default_value = bump; p.inputs["Distance"].default_value = .02
        l.new(x.outputs[0], p.inputs["Height"]); l.new(p.outputs[0], I["Normal"])
    return m

def fin(o, m, bev=0, seg=3, smooth=True):
    o.data.materials.append(m)
    if bev:
        b = o.modifiers.new("b", "BEVEL"); b.width = bev; b.segments = seg; b.limit_method = "ANGLE"; b.angle_limit = .6
    if smooth:
        for p in o.data.polygons: p.use_smooth = True
        w = o.modifiers.new("w", "WEIGHTED_NORMAL"); w.keep_sharp = True
    return o

def cyl(x, y, z, r, h, m, bev=0, v=96, rot=0):
    bpy.ops.mesh.primitive_cylinder_add(vertices=v, radius=r, depth=h, location=(x, y, z + h / 2), rotation=(0, 0, rot))
    return fin(bpy.context.object, m, bev)

def box(x, y, z, w, d, h, m, bev=0, rot=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, y, z + h / 2), rotation=(0, 0, rot))
    o = bpy.context.object; o.scale = (w, d, h); bpy.ops.object.transform_apply(location=False, rotation=False)
    return fin(o, m, bev)

def poly(pts, z, h, m, bev=0):
    me = bpy.data.meshes.new("p"); n = len(pts)
    me.from_pydata([(x, y, z) for x, y in pts] + [(x, y, z + h) for x, y in pts], [], [tuple(reversed(range(n))), tuple(range(n, 2 * n))] + [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])
    o = bpy.data.objects.new("p", me); S.collection.objects.link(o); bpy.context.view_layer.objects.active = o
    return fin(o, m, bev)

def rrect(w, d, r, cx=0, cy=0, k=12):
    P = []
    for sx, sy, a in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(k + 1):
            t = math.radians(a + 90 * i / k); P.append((cx + sx * (w / 2 - r) + r * math.cos(t), cy + sy * (d / 2 - r) + r * math.sin(t)))
    return P

def arc(cx, cy, r0, r1, a0, a1, k=40):
    A = [math.radians(a0 + (a1 - a0) * i / k) for i in range(k + 1)]
    return [(cx + r1 * math.cos(a), cy + r1 * math.sin(a)) for a in A] + [(cx + r0 * math.cos(a), cy + r0 * math.sin(a)) for a in reversed(A)]

steel = mat("steel", (.80, .82, .85), 1, .28); dark = mat("dark", (.03, .034, .04), .3, .45)
screw = mat("screw", (.62, .64, .68), 1, .25)
def torx(x, y, z, r=.3):
    cyl(x, y, z, r, .1, screw, .03); cyl(x, y, z + .085, r * .5, .02, dark, 0, 6)

if what == "hdd":
    cast = mat("cast", (.40, .43, .47), 1, .42, bump=.25, scale=60); floor = mat("floor", (.16, .175, .195), 1, .5, bump=.2, scale=80)
    disc = mat("disc", (.95, .955, .965), 1, .10, aniso=.8); hubm = mat("hub", (.72, .74, .78), 1, .22, aniso=.5)
    arm = mat("arm", (.74, .76, .79), 1, .32); mag = mat("mag", (.56, .58, .62), 1, .30); flex = mat("flex", (.50, .20, .035), .1, .35, coat=.6)
    ramp = mat("ramp", (.72, .66, .52), 0, .4); cop = mat("cop", (.75, .34, .14), 1, .3); grn = mat("grn", (.015, .10, .06), 0, .35, coat=.5)
    cy = 2.18; px, py = 2.35, -3.95
    body = poly(rrect(10.16, 14.7, .55), 0, 2.45, cast, .07)
    c1 = cyl(0, cy, .45, 4.86, 3, floor); c2 = poly(rrect(8.9, 5.3, .7, 0, -4.05), .45, 3, floor); c3 = poly(rrect(7.6, 3.2, .4, .3, -1.9), .45, 3, floor)
    b = body.modifiers.new("j", "BOOLEAN")
    for i, c in enumerate((c1, c2, c3)):
        m = b if i == 0 else body.modifiers.new("j", "BOOLEAN"); m.operation = "DIFFERENCE"; m.object = c; m.solver = "EXACT"; c.hide_render = True
        body.modifiers.move(len(body.modifiers) - 1, i)
    poly(rrect(9.5, 14.1, .4), .3, .16, floor)
    for i in range(4): cyl(0, cy, .62 + i * .42, 4.72, .13, disc, .025, 256)
    cyl(0, cy, .5, 1.28, 1.72, hubm, .05, 160); cyl(0, cy, 2.2, 1.12, .16, hubm, .05, 160); cyl(0, cy, 2.34, .42, .05, dark, .02)
    for i in range(6): t = math.radians(60 * i + 15); torx(.78 * math.cos(t), cy + .78 * math.sin(t), 2.33, .15)
    # the arm: from the pivot in towards the middle of the disk
    tx, ty = -1.75, .15; a = math.atan2(ty - py, tx - px); L = math.hypot(tx - px, ty - py)
    R = lambda u, v: (px + u * math.cos(a) - v * math.sin(a), py + u * math.sin(a) + v * math.cos(a))
    before = set(S.collection.all_objects)
    for z in (1.62, 2.06):
        o = poly([R(*q) for q in ((0, .72), (.9, .62), (L * .62, .26), (L * .7, .22), (L * .7, -.22), (L * .62, -.26), (.9, -.62), (0, -.72))], z, .13, arm, .03)
        for u, r in ((1.55, .27), (2.35, .19)):
            c = cyl(*R(u, 0), z - .2, r, .6, arm); m = o.modifiers.new("h", "BOOLEAN"); m.operation = "DIFFERENCE"; m.object = c; m.solver = "EXACT"; o.modifiers.move(len(o.modifiers) - 1, 0); c.hide_render = True
        poly([R(*q) for q in ((L * .66, .15), (L * .97, .06), (L * .97, -.06), (L * .66, -.15))], z + .03, .035, steel, .01)
        poly([R(*q) for q in ((L * .955, .12), (L * 1.015, .12), (L * 1.015, -.12), (L * .955, -.12))], z - .03, .07, dark, .01)
    cyl(px, py, .5, .78, 1.75, arm, .05); cyl(px, py, 2.22, .5, .1, hubm, .03); torx(px, py, 2.3, .24)
    moving = {o for o in set(S.collection.all_objects) - before if not o.hide_render}
    # coil and magnet
    b0 = math.degrees(a) + 180
    poly(arc(px, py, 1.0, 2.75, b0 - 44, b0 + 2), 1.45, .2, cop, .05)
    poly(arc(px, py, .98, 2.62, b0 - 66, b0 + 6), 1.78, .34, mag, .07)
    for d in (-57, -3): t = math.radians(b0 + d); torx(px + 2.3 * math.cos(t), py + 2.3 * math.sin(t), 2.11, .22)
    # ribbon and connector
    poly([(-3.9, -6.3), (-1.3, -6.3), (-1.3, -4.6), (-3.9, -4.6)], .46, .5, grn, .05); box(-2.6, -5.45, .96, 1.9, .5, .16, dark, .03)
    for i in range(9): box(-3.4 + i * .2, -5.45, 1.12, .07, .34, .02, cop)
    pts = [(-1.4, -5.1), (-.5, -4.9), (.6, -4.25), (1.2, -3.85), (1.75, -3.9)]
    cu = bpy.data.curves.new("f", "CURVE"); cu.dimensions = "3D"; sp = cu.splines.new("BEZIER"); sp.bezier_points.add(len(pts) - 1)
    for bp, (x, y) in zip(sp.bezier_points, pts): bp.co = (x, y, 1.3); bp.handle_left_type = bp.handle_right_type = "AUTO"
    cu.extrude = .42; cu.bevel_depth = .02; fo = bpy.data.objects.new("f", cu); S.collection.objects.link(fo); cu.materials.append(flex)
    poly([(3.55, -.95), (4.35, -1.25), (4.45, -2.35), (3.75, -2.2)], .5, 1.75, ramp, .08)
    cyl(-4.0, -2.55, .5, .42, 1.2, mat("filt", (.82, .83, .84), 0, .8), .06)
    for x, y in ((-4.62, 6.9), (4.62, 6.9), (-4.62, -6.9), (4.62, -6.9), (-4.72, -1.55), (4.72, -.35)): cyl(x, y, 2.4, .27, .07, floor, .02); torx(x, y, 2.43, .22)
    size, tall = (10.16, 14.7), 2.45
else:
    pcb = mat("pcb", (.012, .03, .055), 0, .32, coat=.7, bump=.12, scale=30); chip = mat("chip", (.02, .021, .024), 0, .42, bump=.3, scale=300)
    gold = mat("gold", (1, .67, .22), 1, .2); lid = mat("lid", (.66, .68, .72), 1, .24); solder = mat("sol", (.8, .82, .85), 1, .3); cap = mat("cap", (.42, .29, .17), 0, .4)
    ink = mat("ink", (.5, .53, .58), 0, .6)
    W, D = 4.4, 16.0; z = .16
    p = poly(rrect(W, D, .12), 0, z, pcb, .02)
    holes = [cyl(0, D / 2, -.5, .62, 2, pcb), box(1.12, -D / 2, -.5, .3, 1.5, 2, pcb)]
    for h in holes:
        m = p.modifiers.new("h", "BOOLEAN"); m.operation = "DIFFERENCE"; m.object = h; m.solver = "EXACT"; h.hide_render = True; p.modifiers.move(len(p.modifiers) - 1, 0)
    poly(arc(0, D / 2, .64, .95, 184, 356), z, .012, gold)
    for i in range(33):
        x = -1.95 + i * .122
        if abs(x - 1.12) > .2: box(x, -D / 2 + .42, z, .082, .78, .015, gold)
    def ic(y, w, d, h=.24, m=chip):
        for k in range(int(d / .2)):
            for s in (-1, 1): box(s * (w / 2 + .03), y - d / 2 + .15 + k * .2, z, .08, .09, .05, solder)
        o = box(0, y, z + .02, w, d, h, m, .035); cyl(-w / 2 + .28, y + d / 2 - .28, z + h + .015, .07, .012, ink)
        for j, q in enumerate((.62, .48, .36)): box(-w * .06 * j, y - .12 - j * .24 + .25, z + h + .018, w * q, .06, .004, ink)
    ic(-4.55, 2.7, 2.7, .26); box(0, -4.55, z + .27, 2.05, 2.05, .05, lid, .03); ic(-1.55, 2.3, 1.7); ic(2.0, 3.4, 3.6, .3); ic(5.35, 3.0, 2.3, .3)
    import random; random.seed(4)
    for x0, y0, nx, ny in ((-1.85, -6.6, 11, 1), (-1.85, -2.95, 4, 1), (.85, -2.95, 4, 1), (-1.9, -5.6, 1, 6), (1.9, -5.6, 1, 6), (-1.85, -.4, 11, 1), (-1.75, 4.0, 4, 1), (.9, 4.0, 4, 1), (-1.75, -2.2, 1, 4), (1.75, -2.2, 1, 4)):
        for i in range(nx):
            for j in range(ny):
                if random.random() < .12: continue
                x, y = x0 + i * .37, y0 + j * .38; v = ny > 1; w, d = (.13, .26) if not v else (.26, .13)
                box(x, y, z, w, d, .08, solder, .01); box(x, y, z + .005, w * (1 if not v else .6), d * (.6 if not v else 1), .1, random.choice((cap, cap, chip)), .01)
    box(1.1, 6.95, z, .62, .62, .2, chip, .03); box(-1.25, 6.95, z, .5, .3, .14, chip, .02)
    size, tall = (W, D), .5

# camera: from above, tilted a little so that the depth shows
cam = bpy.data.cameras.new("c"); co = bpy.data.objects.new("c", cam); S.collection.objects.link(co); S.camera = co
asp = 0.725 if what == "hdd" else 0.295
cam.lens = 90; cam.sensor_fit = "VERTICAL"; cam.sensor_height = 24
dist = size[1] * (1.03 if what == "hdd" else 1.02) * 90 / 24; tilt = math.radians(11); T = Vector((0, 0, tall * .45))
co.location = T + Vector((0, -dist * math.sin(tilt), dist * math.cos(tilt)))
co.rotation_euler = (T - co.location).to_track_quat("-Z", "Y").to_euler()

def area(loc, w, h, e, col=(1, 1, 1), to=(0, 0, 0)):
    L = bpy.data.lights.new("a", "AREA"); L.shape = "RECTANGLE"; L.size = w; L.size_y = h; L.energy = e; L.color = col
    o = bpy.data.objects.new("a", L); S.collection.objects.link(o); o.location = loc; o.rotation_euler = (Vector(to) - Vector(loc)).to_track_quat("-Z", "Y").to_euler(); return o
area((-16, 12, 22), 9, 22, 7000); area((17, 5, 16), 4, 24, 3600, (.72, .87, 1)); area((4, 26, 14), 26, 4, 3600, (.85, .95, 1)); area((7, 9, 24), 1.2, 14, 1500); area((-3, -20, 26), 18, 3, 1500, (1, .93, .84))
wo = bpy.data.worlds.new("w"); S.world = wo; wo.use_nodes = True; n = wo.node_tree.nodes; l = wo.node_tree.links
g = n.new("ShaderNodeTexGradient"); tc = n.new("ShaderNodeTexCoord"); mp = n.new("ShaderNodeMapping"); mp.inputs["Rotation"].default_value = (0, math.radians(35), math.radians(60)); mp.inputs["Location"].default_value = (.5, 0, 0)
r = n.new("ShaderNodeValToRGB"); r.color_ramp.elements[0].color = (.02, .035, .06, 1); r.color_ramp.elements[1].color = (.95, .97, 1, 1); e = r.color_ramp.elements.new(.55); e.color = (.20, .23, .28, 1)
l.new(tc.outputs["Generated"], mp.inputs[0]); l.new(mp.outputs[0], g.inputs[0]); l.new(g.outputs[0], r.inputs[0]); l.new(r.outputs[0], next(x for x in n if x.type == "BACKGROUND").inputs[0])

if part:
    for o in S.collection.all_objects:
        if o.type in ("MESH", "CURVE") and (o in moving) == (part == "base"): o.hide_render = True
    from bpy_extras.object_utils import world_to_camera_view as see
    S.render.resolution_y = H; S.render.resolution_x = round(H * asp); bpy.context.view_layer.update()
    for name, p in (("arm", (px, py, 2.1)), ("hub", (0, cy, 2.36)), ("hub edge", (1.12, cy, 2.36)), ("disk", (0, cy, 2.01)), ("disk edge", (4.72, cy, 2.01)), ("disk top", (0, cy + 4.72, 2.01))):
        v = see(S, co, Vector(p)); print("TURN", name, round(v.x * 100, 2), round(100 - v.y * 100, 2))
S.render.engine = "CYCLES"; C = S.cycles; C.device = "CPU"; C.samples = SPP; C.use_denoising = True; C.max_bounces = 8; C.sample_clamp_indirect = 6
S.render.film_transparent = True; S.render.resolution_y = H; S.render.resolution_x = round(H * asp); S.render.resolution_percentage = 100
S.view_settings.view_transform = "AgX"; S.view_settings.look = "AgX - Medium High Contrast"; S.view_settings.exposure = -.1
S.render.image_settings.file_format = "PNG"; S.render.image_settings.color_mode = "RGBA"; S.render.filepath = out
bpy.ops.render.render(write_still=True)
