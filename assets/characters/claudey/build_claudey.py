"""Build Claudey from scratch: mesh, rig, clips, sockets, .blend, .glb, manifest and preview renders.

Run: blender -b -P assets/character/build_claudey.py -- [--no-render]
Blender is Z-up with Claudey facing -Y; the glTF export gives Y-up facing +Z. Units are metres.
"""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

HERE = Path(__file__).resolve().parent
PREVIEWS = HERE / "previews"
FPS = 30

COLORS = {
    "shell": "#FFE9D4", "rim": "#FFD2B0", "limb": "#A2644C", "joint": "#F6D9C2",
    "claude": "#FF9E77", "openai": "#84D9BD", "gemini": "#9FB3F7",
}
CENTRE = Vector((0.0, 0.0, 0.47))
CORE = (0.268, 0.240, 0.250)

# Fin centre lines, front view: (x, depth y, height z, thickness)
FINS = {
    "claude": [(0.020, -0.040, 0.262, 0.022), (0.180, -0.045, 0.290, 0.068), (0.272, -0.025, 0.430, 0.096),
               (0.235, 0.000, 0.620, 0.112), (0.125, 0.005, 0.765, 0.105), (-0.005, 0.005, 0.855, 0.074),
               (-0.130, 0.000, 0.885, 0.038), (-0.232, -0.005, 0.815, 0.003)],
    "openai": [(0.075, -0.005, 0.690, 0.022), (-0.090, -0.035, 0.690, 0.066), (-0.232, -0.045, 0.580, 0.090),
               (-0.262, -0.050, 0.420, 0.096), (-0.150, -0.055, 0.288, 0.084), (0.015, -0.055, 0.228, 0.058),
               (0.160, -0.045, 0.202, 0.028), (0.285, -0.035, 0.222, 0.003)],
    "gemini": [(0.130, 0.095, 0.660, 0.030), (-0.020, 0.100, 0.745, 0.078), (-0.225, 0.095, 0.725, 0.114),
               (-0.362, 0.085, 0.575, 0.112), (-0.372, 0.075, 0.420, 0.076), (-0.380, 0.065, 0.305, 0.040),
               (-0.450, 0.055, 0.225, 0.003)],
}
SPUR = [(0.250, 0.015, 0.520, 0.060), (0.345, 0.010, 0.575, 0.040), (0.405, 0.005, 0.670, 0.003)]


def linear(hex_color):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return tuple(channel(int(hex_color[i:i + 2], 16)) for i in (1, 3, 5)) + (1.0,)


def material(name, color, roughness=0.34, coat=0.5, image=None, vertex_colors=False):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = linear(color)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Coat Weight"].default_value = coat
    bsdf.inputs["Coat Roughness"].default_value = 0.18
    if image:
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(str(image))
        tex.extension = "EXTEND"
        links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = 0.22
    if vertex_colors:
        attr = nodes.new("ShaderNodeVertexColor")
        attr.layer_name = "Color"
        links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
    return mat


def mesh_object(name, verts, faces, mat, weights, uvs=None, colors=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.materials.append(mat)
    if uvs:
        layer = mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            for loop in poly.loop_indices:
                layer.data[loop].uv = uvs[mesh.loops[loop].vertex_index]
    if colors:
        layer = mesh.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        for i, color in enumerate(colors):
            layer.data[i].color = color
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for index, per_vertex in enumerate(weights):
        for bone, weight in per_vertex.items():
            if weight <= 0:
                continue
            group = obj.vertex_groups.get(bone) or obj.vertex_groups.new(name=bone)
            group.add([index], weight, "REPLACE")
    return obj


def catmull(points, samples):
    pts = [points[0]] + points + [points[-1]]
    out = []
    spans = len(points) - 1
    for i in range(samples + 1):
        u = i / samples * spans
        k = min(int(u), spans - 1)
        t = u - k
        p0, p1, p2, p3 = (Vector(pts[k + j]) for j in range(4))
        out.append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                          + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    return out


def tube(name, controls, mat, weight_of, samples=56, sides=28, depth_scale=0.92, color=None):
    """Sweep a rounded cross-section along a spline of (x, y, z, radius) controls, with round ends."""
    spine = catmull([tuple(c) for c in controls], samples)
    positions = [Vector((p[0], p[1], p[2])) for p in spine]
    radii = [max(0.002, p[3]) for p in spine]
    rings = []

    def frame(i):
        tangent = (positions[min(i + 1, samples)] - positions[max(i - 1, 0)]).normalized()
        depth = Vector((0, 1, 0))
        depth = (depth - tangent * depth.dot(tangent)).normalized()
        if depth.length < 0.5:
            depth = tangent.orthogonal().normalized()
        return tangent, tangent.cross(depth).normalized(), depth

    for end, order in ((0, (3, 2, 1)),):
        tangent, side, depth = frame(0)
        for k in order:  # rounded start cap
            a = k / 4 * math.pi / 2
            rings.append((positions[0] - tangent * radii[0] * math.sin(a), radii[0] * math.cos(a), side, depth, 0.0))
    for i in range(samples + 1):
        _, side, depth = frame(i)
        rings.append((positions[i], radii[i], side, depth, i / samples))
    tangent, side, depth = frame(samples)
    for k in (1, 2, 3):
        a = k / 4 * math.pi / 2
        rings.append((positions[-1] + tangent * radii[-1] * math.sin(a), radii[-1] * math.cos(a), side, depth, 1.0))

    verts, weights, colors, faces = [], [], [], []
    for centre, radius, side, depth, t in rings:
        for s in range(sides):
            a = s / sides * math.tau
            verts.append(centre + side * math.cos(a) * radius + depth * math.sin(a) * radius * depth_scale)
            weights.append(weight_of(t))
            if color:
                colors.append(color(t))
    for r in range(len(rings) - 1):
        for s in range(sides):
            a, b = r * sides + s, r * sides + (s + 1) % sides
            faces.append((a, b, b + sides, a + sides))
    faces.append(tuple(reversed(range(sides))))
    faces.append(tuple((len(rings) - 1) * sides + s for s in range(sides)))
    return mesh_object(name, verts, faces, mat, weights, colors=colors or None)


def ellipsoid(name, centre, radii, mat, bone, segments=48, rings=32):
    verts, faces = [], []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        for s in range(segments):
            theta = math.tau * s / segments
            verts.append(Vector(centre) + Vector((radii[0] * math.sin(phi) * math.cos(theta),
                                                  radii[1] * math.sin(phi) * math.sin(theta),
                                                  radii[2] * math.cos(phi))))
    for r in range(rings):
        for s in range(segments):
            a, b = r * segments + s, r * segments + (s + 1) % segments
            faces.append((a, a + segments, b + segments, b))
    return mesh_object(name, verts, faces, mat, [{bone: 1.0}] * len(verts))


# --- face ---------------------------------------------------------------------------------------

FACE_C, FACE_W, FACE_H = Vector((0.008, 0.0, 0.468)), 0.215, 0.188
FACE_UV = 0.80  # the screen shows the middle of the face art, so features read large


def face_depth(dx, dz):
    """Front surface of the face screen: follows the round head and stands a little proud of it."""
    x, z = FACE_C.x + dx - CENTRE.x, FACE_C.z + dz - CENTRE.z
    inside = max(0.04, 1.0 - (x / CORE[0]) ** 2 - (z / CORE[2]) ** 2)
    r2 = min(1.0, (dx / FACE_W) ** 2 + (dz / FACE_H) ** 2)
    return -CORE[1] * math.sqrt(inside) - 0.012 - 0.016 * (1.0 - r2)


def build_face(screen, rim):
    rings, sides = 18, 72
    verts, uvs, faces = [], [], []

    def add(dx, dz):
        verts.append(Vector((FACE_C.x + dx, face_depth(dx, dz), FACE_C.z + dz)))
        uvs.append((0.5 + dx / (2 * FACE_W) * FACE_UV, 0.5 + dz / (2 * FACE_H) * FACE_UV))

    add(0, 0)
    for r in range(1, rings + 1):
        for s in range(sides):
            a = math.tau * s / sides
            add(FACE_W * r / rings * math.cos(a), FACE_H * r / rings * math.sin(a))
    for s in range(sides):
        faces.append((0, 1 + s, 1 + (s + 1) % sides))
    for r in range(rings - 1):
        base = 1 + r * sides
        for s in range(sides):
            a, b = base + s, base + (s + 1) % sides
            faces.append((a, a + sides, b + sides, b))
    mesh_object("face_screen", verts, faces, screen, [{"body": 1.0}] * len(verts), uvs=uvs)

    ring_sides, tube_sides = 96, 14
    verts, faces = [], []
    for s in range(ring_sides):
        a = math.tau * s / ring_sides
        dx, dz = FACE_W * math.cos(a), FACE_H * math.sin(a)
        centre = Vector((FACE_C.x + dx, face_depth(dx, dz) + 0.006, FACE_C.z + dz))
        out = Vector((math.cos(a) / FACE_W, 0, math.sin(a) / FACE_H)).normalized()
        for t in range(tube_sides):
            b = math.tau * t / tube_sides
            verts.append(centre + out * math.cos(b) * 0.013 + Vector((0, 1, 0)) * math.sin(b) * 0.016)
    for s in range(ring_sides):
        for t in range(tube_sides):
            a, b = s * tube_sides + t, s * tube_sides + (t + 1) % tube_sides
            c = ((s + 1) % ring_sides) * tube_sides
            faces.append((a, b, c + (t + 1) % tube_sides, c + t))
    mesh_object("face_rim", verts, faces, rim, [{"body": 1.0}] * len(verts))


# --- rig ----------------------------------------------------------------------------------------

BONES = {  # name: (head, tail, parent)
    "root": ((0, 0, 0), (0, 0, 0.12), None),
    "body": ((0, 0, 0.27), (0, 0, 0.56), "root"),
    "arm.L": ((0.245, -0.050, 0.385), (0.430, -0.085, 0.300), "body"),
    "arm.R": ((-0.245, -0.050, 0.385), (-0.430, -0.085, 0.300), "body"),
    "leg.L": ((0.105, -0.01, 0.275), (0.125, -0.02, 0.045), "root"),
    "leg.R": ((-0.105, -0.01, 0.275), (-0.125, -0.02, 0.045), "root"),
    "fin_claude": ((0.125, 0.0, 0.765), (-0.20, 0.0, 0.85), "body"),
    "fin_openai": ((-0.15, -0.055, 0.29), (0.23, -0.04, 0.21), "body"),
    "fin_gemini": ((-0.332, 0.085, 0.575), (-0.38, 0.06, 0.28), "body"),
}


def build_armature():
    data = bpy.data.armatures.new("claudey_rig")
    rig = bpy.data.objects.new("claudey_rig", data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for name, (head, tail, parent) in BONES.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def smoothstep(a, b, t):
    t = min(1.0, max(0.0, (t - a) / (b - a)))
    return t * t * (3 - 2 * t)


def back_swirl(phase):
    """One arm of the pinwheel on his back: broad at the rim, curling to a point at the middle."""
    controls = []
    for i in range(8):
        t = i / 7
        angle = math.radians(phase + 205 * t)  # seen from behind
        reach = 0.97 - 0.86 * t
        x = -math.cos(angle) * CORE[0] * reach
        z = CENTRE.z + math.sin(angle) * CORE[2] * reach
        y = CORE[1] * math.sqrt(max(0.0, 1 - reach * reach)) + 0.018 - 0.012 * t
        radius = 0.004 + 0.100 * math.sin(math.pi * min(1.0, 0.16 + 0.84 * t)) ** 0.9 * (1 - 0.25 * t)
        controls.append((x, y, z, radius))
    return controls


def build_character():
    mats = {
        "shell": material("shell", COLORS["shell"], 0.35),
        "rim": material("rim", COLORS["rim"], 0.3),
        "limb": material("limb", COLORS["limb"], 0.4, 0.35),
        "joint": material("joint", COLORS["joint"], 0.25),
        "face": material("face_screen", "#FFF1E0", 0.30, 0.45, image=PREVIEWS / "face_happy.png"),
    }
    for provider in ("claude", "openai", "gemini"):
        mats[provider] = material(f"fin_{provider}", COLORS[provider], 0.3, 0.55)

    ellipsoid("core", CENTRE, CORE, mats["shell"], "body")
    build_face(mats["face"], mats["rim"])

    for provider, controls in FINS.items():
        bone = f"fin_{provider}"

        def weight(t, bone=bone):
            w = smoothstep(0.55, 1.0, t)
            return {"body": 1 - w, bone: w}

        tube(f"fin_{provider}", controls, mats[provider], weight, depth_scale=0.80, samples=72)
    for provider, phase in (("claude", 30), ("openai", 270), ("gemini", 150)):
        tube(f"back_{provider}", back_swirl(phase), mats[provider], lambda t: {"body": 1.0},
             samples=48, depth_scale=0.55)
    tube("fin_claude_spur", SPUR, mats["claude"], lambda t: {"body": 1.0}, samples=24)

    for side, sign in (("L", 1), ("R", -1)):
        tube(f"arm_{side}", [(sign * 0.245, -0.050, 0.385, 0.038), (sign * 0.335, -0.072, 0.343, 0.036),
                             (sign * 0.397, -0.082, 0.315, 0.047), (sign * 0.430, -0.087, 0.300, 0.050)],
             mats["limb"], lambda t, b=f"arm.{side}": {b: 1.0}, samples=20, sides=24, depth_scale=1.0)
        tube(f"leg_{side}", [(sign * 0.105, -0.01, 0.270, 0.050), (sign * 0.116, -0.015, 0.150, 0.045),
                             (sign * 0.125, -0.022, 0.062, 0.058), (sign * 0.128, -0.048, 0.058, 0.057)],
             mats["limb"], lambda t, b=f"leg.{side}": {b: 1.0}, samples=20, sides=24, depth_scale=1.0)
        ellipsoid(f"shoulder_{side}", (sign * 0.258, -0.052, 0.380), (0.046, 0.046, 0.046), mats["joint"], "body", 24, 16)

    rig = build_armature()
    for obj in bpy.context.scene.collection.objects:
        if obj.type == "MESH":
            obj.parent = rig
            obj.modifiers.new("rig", "ARMATURE").object = rig
    sockets = {"socket_eye": ("body", (0.012, -0.27, 0.48)), "socket_hand_L": ("arm.L", (0.455, -0.095, 0.29)),
               "socket_hand_R": ("arm.R", (-0.455, -0.095, 0.29)), "socket_seat": ("root", (0.0, 0.02, 0.22))}
    for name, (bone, position) in sockets.items():
        empty = bpy.data.objects.new(name, None)
        bpy.context.scene.collection.objects.link(empty)
        empty.parent, empty.parent_type, empty.parent_bone = rig, "BONE", bone
        bpy.context.view_layer.update()
        empty.matrix_world = Matrix.Translation(position)
    return rig, sockets


# --- animation ------------------------------------------------------------------------------------

def rot(rig, bone, x=0.0, y=0.0, z=0.0):
    """Pose rotation expressed about world axes at rest (degrees)."""
    rest = rig.data.bones[bone].matrix_local.to_quaternion()
    world = Quaternion((0, 0, 1), math.radians(z)) @ Quaternion((0, 1, 0), math.radians(y)) @ Quaternion((1, 0, 0), math.radians(x))
    return rest.inverted() @ world @ rest


def move(rig, bone, x=0.0, y=0.0, z=0.0):
    return rig.data.bones[bone].matrix_local.to_quaternion().inverted() @ Vector((x, y, z))


S = lambda p, phase=0.0: math.sin(math.tau * (p + phase))
# Right arm: +y raises it, +z swings it forward. Left arm mirrors both. Legs: -x swings forward.


def idle(p):
    return {"body": {"loc": (0, 0, 0.011 * S(p)), "rot": (0, 1.5 * S(p, 0.2), 0)},
            "arm.L": {"rot": (0, -4 * S(p), 0)}, "arm.R": {"rot": (0, 4 * S(p), 0)},
            "fin_claude": {"rot": (0, 5 * S(p, -0.15), 0)}, "fin_openai": {"rot": (0, 4 * S(p, -0.3), 0)},
            "fin_gemini": {"rot": (0, 4 * S(p, -0.45), 0)}}


def walk(p):
    return {"leg.L": {"rot": (-34 * S(p), 0, 0), "loc": (0, 0, max(0, 0.04 * S(p, 0.25)))},
            "leg.R": {"rot": (34 * S(p), 0, 0), "loc": (0, 0, max(0, -0.04 * S(p, 0.25)))},
            "body": {"loc": (0, 0, 0.028 * abs(S(p, 0.25))), "rot": (4, 5 * S(p), 0)},
            "arm.L": {"rot": (0, -8, 26 * S(p))}, "arm.R": {"rot": (0, 8, 26 * S(p))},
            "fin_claude": {"rot": (0, 9 * S(p * 2, 0.1), 0)}, "fin_openai": {"rot": (0, 7 * S(p * 2, -0.1), 0)},
            "fin_gemini": {"rot": (0, 8 * S(p * 2, -0.25), 0)}}


def turn(p):
    return {"leg.L": {"loc": (0, 0, max(0, 0.05 * S(p)))}, "leg.R": {"loc": (0, 0, max(0, -0.05 * S(p)))},
            "body": {"loc": (0, 0, 0.015 * abs(S(p))), "rot": (0, 3 * S(p), 6 * S(p, 0.25))},
            "arm.L": {"rot": (0, -10, 0)}, "arm.R": {"rot": (0, 10, 0)}}


SIT = {"root": {"loc": (0, 0, -0.175)}, "leg.L": {"rot": (-78, 0, 8)}, "leg.R": {"rot": (-78, 0, -8)}}


def sit(p):  # seated at the desk, tapping keys
    return {**SIT, "body": {"loc": (0, 0, 0.005 * S(p)), "rot": (7, 0, 0)},
            "arm.L": {"rot": (0, -2 + 9 * max(0, S(p * 3)), -68)}, "arm.R": {"rot": (0, 2 + 9 * max(0, -S(p * 3)), 68)},
            "fin_claude": {"rot": (0, 3 * S(p), 0)}}


def work(p):  # painting: the right hand sweeps in front, the body follows
    return {"body": {"rot": (5, 3 * S(p), 6 * S(p, 0.1)), "loc": (0, 0, 0.008 * S(p * 2))},
            "arm.R": {"rot": (0, 24 + 20 * S(p, 0.25), 66 + 20 * S(p))}, "arm.L": {"rot": (0, -6, -12)},
            "fin_claude": {"rot": (0, 5 * S(p, -0.2), 0)}, "fin_openai": {"rot": (0, 3 * S(p, -0.35), 0)}}


def look(p):
    return {"body": {"rot": (-6 * max(0, S(p * 2)), 5 * S(p), 22 * S(p))},
            "arm.L": {"rot": (0, -3 * S(p * 2), 0)}, "arm.R": {"rot": (0, 3 * S(p * 2), 0)},
            "fin_claude": {"rot": (0, 7 * S(p, -0.2), 0)}}


def wave(p):
    return {"arm.R": {"rot": (0, 58 + 28 * S(p * 3), 24), "loc": (-0.075, -0.07, 0.095)}, "arm.L": {"rot": (0, 4, 0)},
            "body": {"rot": (0, -7, 0), "loc": (0, 0, 0.022 * abs(S(p * 2)))},
            "fin_claude": {"rot": (0, 8 * S(p * 3, -0.2), 0)}, "fin_gemini": {"rot": (0, 5 * S(p * 3, -0.4), 0)}}


def cheer(p):
    hop = abs(S(p))
    return {"root": {"loc": (0, 0, 0.12 * hop)}, "body": {"rot": (-6 * hop, 0, 0)},
            "arm.R": {"rot": (0, 62 + 10 * S(p * 4), 10), "loc": (-0.07, -0.05, 0.08)},
            "arm.L": {"rot": (0, -62 - 10 * S(p * 4), -10), "loc": (0.07, -0.05, 0.08)},
            "leg.L": {"rot": (18 * hop, -10 * hop, 0)}, "leg.R": {"rot": (18 * hop, 10 * hop, 0)},
            "fin_claude": {"rot": (0, -12 * S(p * 2), 0)}, "fin_openai": {"rot": (0, 9 * S(p * 2), 0)}}


def think(p):
    return {"body": {"rot": (-4, 9 + 2 * S(p), 0)}, "arm.R": {"rot": (0, 30 + 3 * S(p * 2), 112)},
            "arm.L": {"rot": (0, 0, -22)}, "fin_claude": {"rot": (0, 6 * S(p), 0)}}


def rest(p):  # flopped down, slow breathing
    return {"root": {"loc": (0, 0, -0.215)}, "leg.L": {"rot": (-84, 0, 22)}, "leg.R": {"rot": (-84, 0, -22)},
            "body": {"rot": (-9, 6, 0), "loc": (0, 0, 0.012 * S(p))},
            "arm.L": {"rot": (0, 18, -16)}, "arm.R": {"rot": (0, -18, 16)},
            "fin_claude": {"rot": (0, 8 + 3 * S(p, -0.2), 0)}, "fin_gemini": {"rot": (0, 3 * S(p, -0.4), 0)}}


CLIPS = {"idle": (idle, 2.8), "walk": (walk, 0.72), "turn": (turn, 0.7), "sit": (sit, 2.4), "work": (work, 1.6),
         "look": (look, 4.0), "wave": (wave, 1.5), "cheer": (cheer, 1.1), "think": (think, 2.2), "rest": (rest, 4.2)}


def apply_pose(rig, pose):
    for bone in BONES:
        spec = pose.get(bone, {})
        pb = rig.pose.bones[bone]
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = rot(rig, bone, *spec.get("rot", (0, 0, 0)))
        pb.location = move(rig, bone, *spec.get("loc", (0, 0, 0)))


def build_clips(rig):
    rig.animation_data_create()
    bpy.context.scene.render.fps = FPS
    for name, (fn, seconds) in CLIPS.items():
        action = bpy.data.actions.new(name)
        rig.animation_data.action = action
        frames = round(seconds * FPS)
        for frame in range(0, frames + 1, 2 if frames > 40 else 1):
            apply_pose(rig, fn(frame / frames))
            for bone in BONES:
                rig.pose.bones[bone].keyframe_insert("rotation_quaternion", frame=frame)
                rig.pose.bones[bone].keyframe_insert("location", frame=frame)
        apply_pose(rig, fn(1.0))
        for bone in BONES:
            rig.pose.bones[bone].keyframe_insert("rotation_quaternion", frame=frames)
            rig.pose.bones[bone].keyframe_insert("location", frame=frames)
        slot = rig.animation_data.action_slot
        track = rig.animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 0, action)
        if slot:
            strip.action_slot = slot
        track.mute = True
        rig.animation_data.action = None
    apply_pose(rig, {})


# --- output -----------------------------------------------------------------------------------------

def export(rig, sockets):
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE / "claudey.blend"))
    for track in rig.animation_data.nla_tracks:
        track.mute = False
    bpy.ops.export_scene.gltf(filepath=str(HERE / "claudey.glb"), export_format="GLB", export_yup=True,
                              export_animations=True, export_animation_mode="NLA_TRACKS", export_apply=False,
                              export_skins=True, export_force_sampling=True, export_image_format="AUTO",
                              export_vertex_color="MATERIAL")
    for track in rig.animation_data.nla_tracks:
        track.mute = True
    apply_pose(rig, {})
    manifest = {
        "label": "Classic",
        "voice": {"pitch": 330, "speed": 1, "wave": "sawtooth"},
        "schemaVersion": 2, "name": "claudey", "model": "claudey.glb",
        "viewScale": 1.3, "navRadius": 0.3, "units": "metres", "gltfAxes": {"up": "+Y", "forward": "+Z"},
        "height": 0.93, "collisionCapsule": {"radius": 0.42, "height": 0.93},
        "bones": list(BONES), "sockets": list(sockets), "clips": {n: s for n, (_, s) in CLIPS.items()},
        "meshes": sorted(o.name for o in bpy.context.scene.collection.objects if o.type == "MESH"),
        "materials": sorted({m.name for o in bpy.context.scene.collection.objects if o.type == "MESH" for m in o.data.materials}),
        "faceMaterial": "face_screen",
        "providerMaterials": {"claude": "fin_claude", "openai": "fin_openai", "gemini": "fin_gemini"},
        "faceControls": "faces.json", "faceBackground": "#FFF1E0",
        # Pose held per clip when motion is reduced.
        "stillTimes": {"wave": 0.12, "cheer": 0.28, "think": 0.5, "work": 0.1, "sit": 0.2, "rest": 1.0},
        # Logical animation name -> clip name, for models whose clips are named differently.
        "clipNames": {},
        "provenance": "Original model generated by build_claudey.py from the owner's reference sheet in docs/reference.",
        "license": "Private to the project owner.",
    }
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


def studio():
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.render.resolution_x = scene.render.resolution_y = 560
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    background.inputs["Color"].default_value = linear("#F7E6D6")
    background.inputs["Strength"].default_value = 0.95
    floor = bpy.data.meshes.new("floor")
    floor.from_pydata([(-4, -4, 0), (4, -4, 0), (4, 4, 0), (-4, 4, 0)], [], [(0, 1, 2, 3)])
    floor.materials.append(material("floor", "#F1DECB", 0.9, 0.0))
    scene.collection.objects.link(bpy.data.objects.new("floor", floor))
    for name, position, energy, size, color in (("key", (-1.6, -2.0, 2.2), 22, 2.2, (1.0, 0.95, 0.88)),
                                                ("fill", (2.2, -1.4, 1.0), 9, 2.0, (0.9, 0.93, 1.0)),
                                                ("rim", (0.8, 2.0, 1.8), 24, 1.0, (1.0, 0.9, 0.82))):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.size, light.color = energy, size, color
        obj = bpy.data.objects.new(name, light)
        obj.location = position
        obj.rotation_euler = (Vector((0, 0, 0.45)) - Vector(position)).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(obj)
    camera = bpy.data.cameras.new("cam")
    camera.lens = 80
    cam = bpy.data.objects.new("cam", camera)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return cam


def shoot(cam, name, angle, height=0.85, distance=2.9, size=None):
    target = Vector((0, 0, 0.45))
    a = math.radians(angle)
    cam.location = Vector((math.sin(a) * distance, -math.cos(a) * distance, height))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.render.filepath = str(PREVIEWS / f"{name}.png")
    bpy.ops.render.render(write_still=True)


def set_face(name):
    node = next(n for n in bpy.data.materials["face_screen"].node_tree.nodes if n.type == "TEX_IMAGE")
    node.image = bpy.data.images.load(str(PREVIEWS / f"face_{name}.png"), check_existing=True)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig, sockets = build_character()
    build_clips(rig)
    export(rig, sockets)
    if "--no-render" in sys.argv:
        return
    cam = studio()
    views = [("front", 0), ("three_quarter", 32), ("side", 90), ("back", 180)]
    if "--hero" in sys.argv:
        views = views[:2]
    for name, angle in views:
        shoot(cam, name, angle)
    if "--hero" in sys.argv:
        return
    for name, face, fn, phase in (("pose_wave", "happy", wave, 0.08), ("pose_work", "thoughtful", work, 0.0),
                                  ("pose_cheer", "excited", cheer, 0.25), ("pose_sit", "content", sit, 0.1),
                                  ("pose_rest", "sleepy", rest, 0.25), ("pose_think", "curious", think, 0.25),
                                  ("pose_walk", "content", walk, 0.25)):
        set_face(face)
        apply_pose(rig, fn(phase))
        shoot(cam, name, 24)


main()
