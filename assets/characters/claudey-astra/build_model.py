"""Build Wick, a ceramic lantern moth. Run with Blender 5.3 in background mode."""
import json
import math
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
PREVIEWS = HERE / "previews"
PREVIEWS.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
TAU = math.tau
SCREEN = "#253444"
PROVIDERS = dict(claude="Persimmon", openai="Sea glass", gemini="Bluebell")
MATERIALS = {}
PARTS = []
BONES = {}
SOCKETS = {}
FPS = 24


def rgba(color):
    def linear(x):
        x = int(x, 16) / 255
        return x / 12.92 if x < 0.04045 else ((x + .055) / 1.055) ** 2.4
    return tuple(linear(color[i:i+2]) for i in (1, 3, 5)) + (1,)


def material(name, color, rough=.42, metal=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    node = mat.node_tree.nodes.get("Principled BSDF")
    for key, value in [("Base Color", rgba(color)), ("Roughness", rough), ("Metallic", metal)]:
        node.inputs[key].default_value = value
    MATERIALS[name] = mat
    return mat


for args in [
    ("Porcelain", "#F4DDB9"), ("Juniper", "#35645F"),
    ("Deep enamel", "#244D50"), ("Leather", "#965C49"), ("Gaiter", "#543F46"),
    ("Brass", "#D8A466", .32, .56), ("Gasket", "#393D45"),
    ("Night glass", SCREEN), ("Persimmon", "#F56941"), ("Sea glass", "#38C9A2"),
    ("Bluebell", "#818DF1")
]:
    material(*args)


def bone(name, pivot, parent=None):
    BONES[name] = (Vector(pivot), parent)


def part(name, verts, faces, mat, joint, uv=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(MATERIALS[mat])
    for poly in mesh.polygons:
        poly.use_smooth = True
    if uv:
        layer = mesh.uv_layers.new(name="Screen UV")
        for loop in mesh.loops:
            layer.data[loop.index].uv = uv[loop.vertex_index]
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.vertex_groups.new(name=joint).add(list(range(len(verts))), 1, "REPLACE")
    PARTS.append(obj)
    return obj


def rings(name, rows, mat, joint, caps=True):
    n = len(rows[0])
    faces = [(i*n+j, i*n+(j+1)%n, (i+1)*n+(j+1)%n, (i+1)*n+j)
             for i in range(len(rows)-1) for j in range(n)]
    if caps:
        faces += [tuple(reversed(range(n))), tuple(range(n*(len(rows)-1), n*len(rows)))]
    return part(name, [v for row in rows for v in row], faces, mat, joint)


def profile(name, keys, mat, joint, count=36):
    """Horizontal elliptical sections, bottom to top. Keys give z, x radius, depth, x, y."""
    rows = []
    for z, rx, ry, *offset in keys:
        x, y = offset or (0, 0)
        rows.append([(x+rx*math.cos(TAU*i/count), y+ry*math.sin(TAU*i/count), z) for i in range(count)])
    return rings(name, rows, mat, joint)


def pebble(name, center, radii, mat, joint, tilt=(0,0,0)):
    rotation = Euler(tuple(math.radians(a) for a in tilt)).to_matrix()
    rows = []
    for k in range(15):
        lat = -.5*math.pi + .008 + k*(math.pi-.016)/14
        rows.append([Vector(center) + rotation @ Vector((radii[0]*math.cos(lat)*math.cos(TAU*i/28),
                     radii[1]*math.cos(lat)*math.sin(TAU*i/28), radii[2]*math.sin(lat))) for i in range(28)])
    return rings(name, rows, mat, joint)


bone("root", (0,0,0))
bone("thorax", (0,0,.22), "root")
bone("head", (0,0,.465), "thorax")
profile("Kiln-fired belly", [(.143,.064,.055),(.151,.099,.078),(.177,.133,.101),
        (.22,.157,.118),(.282,.167,.136),(.332,.16,.127),(.39,.128,.105),
        (.425,.099,.081),(.434,.078,.073)], "Juniper", "thorax")
profile("Neck bellows", [(.414,.078,.072),(.427,.086,.078),(.44,.076,.071),
        (.45,.086,.078),(.465,.077,.072),(.485,.074,.068)], "Gaiter","thorax")

# One continuous sectioned head shell. Its front bezel ends at the first screen vertex ring.
N = 64
def outline(i):
    a = TAU*i/N
    def signed(v, power):
        return math.copysign(abs(v)**power, v)
    z = signed(math.sin(a), .80)
    return signed(math.cos(a), .78)*(1+.049*z), z


def maskpoint(i, scale, depth):
    x,z = outline(i)
    return (.246*x*scale, depth+.034*z*scale, .593+.141*z*scale)


sections = [
    (.10,.161),(.379,.1549),(.392,.1559),(.407,.1554),(.418,.1539),(.72,.133),(.92,.087),(1,.032),(1.013,-.022),
    (1.01,-.067),(.995,-.097),(.970,-.12),(.946,-.131),(.925,-.135),
    (.913,-.136),(.889,-.141),(.865,-.144)]
for name, lo, hi, mat in [("Nape hatch",0,1,"Deep enamel"),("Hatch piping",1,4,"Brass"),
                           ("Occipital dome",4,11,"Porcelain"),("Rolled visor lip",11,13,"Brass"),
                           ("Visor seal",13,16,"Gasket")]:
    rows = [[maskpoint(i, scale, depth) for i in range(N)] for scale, depth in sections[lo:hi+1]]
    obj = rings(name, rows, mat,"head",False)
    if lo == 0:
        part("Rear cap", rows[0], [tuple(reversed(range(N)))],mat,"head")

# A flush rear service hatch uses the dome's own section as its mating edge.
for n,dz in enumerate([-.016,0,.016]):
    pebble("Hatch louvre "+str(n),(0,.160+.034*dz/.141,.593+dz),
           (.047 if n==1 else .037,.003,.0038),"Brass","head",(13.5,0,0))

verts,uv,faces = [],[],[]
for k in range(8):
    radius = (8-k)/8
    for i in range(N):
        x,z = outline(i)
        verts.append(maskpoint(i,.865*radius,-.144-.020*(1-radius*radius)))
        uv.append((.5+.5*radius*x/max(outline(j)[0] for j in range(N)), .5+.5*radius*z))
    if k:
        faces.extend([((k-1)*N+i,(k-1)*N+(i+1)%N,k*N+(i+1)%N,k*N+i) for i in range(N)])
verts.append(maskpoint(0,0,-.164))
uv.append((.5,.5))
faces.extend([(7*N+i,7*N+(i+1)%N,8*N) for i in range(N)])
part("Visor",verts,faces,"Night glass","head",uv)

# Three individually sprung flame vanes, their brass ferrules buried in the crown.
for name, s, base, rise, spread, width in [
    ("claude",-1,.132,.169,.077,.048),("openai",0,0,.223,.034,.043),
    ("gemini",1,.128,.157,.079,.048)]:
    x0=s*base
    z0=.712 if s else .727
    joint="vane."+name
    depth0={-1:-.035,0:.012,1:.048}[s]
    bone(joint,(x0,depth0,z0),"head")
    def sections_for(keys):
        return [(z0+rise*t,width*w,.025*w,
                 x0+(s or 1)*spread*max(0,t)**1.35,depth0+.032*t**2) for t,w in keys]
    profile("Ferrule "+name,sections_for([(-.12,.55),(.018,.66),(.085,.64),(.12,.51)]),
            "Brass",joint)
    lamp_sections=sections_for([(.12,.51),(.17,.58),(.28,.81),(.43,1),(.55,1.03),
            (.66,.91),(.78,.70),(.90,.39),(.965,.18),(1,.028)])
    profile("Lamp "+name,lamp_sections, PROVIDERS[name],joint)
    # A swept metal retaining prong climbs the outer lower edge of each lens.
    rows=[]
    for k,(z,w,d,x,y) in enumerate(lamp_sections[:5]):
        a=-math.pi/2+(s or 1)*(.10+k*.235)
        da=[.16,.15,.115,.07,.012][k]
        rows.append([(x+(w+.0008*(1-abs(j)/1.8))*math.cos(a+da*j/3),
                      y+(d+.0008*(1-abs(j)/1.8))*math.sin(a+da*j/3),z) for j in range(-3,4)])
    part("Lens keeper "+name,[v for row in rows for v in row],
         [(k*7+j,k*7+j+1,k*7+j+8,k*7+j+7) for k in range(4) for j in range(6)],"Brass",joint)

for s,side in [(-1,"R"),(1,"L")]:
    # A circular pivot cover sits on the flattened temple of the ceramic shell.
    pebble("Temple surround "+side,(s*.244,-.023,.595),(.012,.046,.045),"Brass","head")
    pebble("Temple button "+side,(s*.253,-.023,.595),(.008,.035,.035),"Deep enamel","head")
    pebble("Temple pin "+side,(s*.26,-.023,.595),(.003,.012,.012),"Brass","head")
    arm="arm."+side
    wrist="wrist."+side
    leg="leg."+side
    wing="wing."+side
    bone(arm,(s*.17,-.003,.355),"thorax")
    bone(wrist,(s*.214,-.044,.267),arm)
    bone(leg,(s*.083,.004,.186),"root")
    bone(wing,(s*.071,.099,.386),"thorax")
    pebble("Shoulder "+side,(s*.173,-.003,.354),(.043,.045,.044),"Brass",arm)
    pebble("Sleeve "+side,(s*.198,-.019,.309),(.037,.037,.065),"Porcelain",arm,
           (-20,-s*22,0))
    pebble("Wrist swivel "+side,(s*.214,-.044,.267),(.028,.029,.028),"Gasket",wrist)
    pebble("Gauntlet "+side,(s*.217,-.055,.231),(.044,.045,.054),"Leather",wrist,(-18,0,0))
    pebble("Thumb "+side,(s*.195,-.082,.239),(.018,.022,.031),"Leather",wrist,(-25,s*8,0))
    pebble("Stocking "+side,(s*.083,.004,.125),(.041,.043,.081),"Gaiter",leg)
    profile("Boot "+side,[(z,rx,ry,s*.084,y) for z,rx,ry,y in [
        (0,.042,.060,-.015),(.007,.055,.077,-.020),(.023,.061,.081,-.023),
        (.043,.060,.08,-.023),(.061,.056,.072,-.018),(.078,.047,.055,-.007),
        (.085,.039,.046,.001)]],"Leather",leg)
    profile("Spat cuff "+side,[(z,r,r*.97,s*.083,.004) for z,r in [
        (.078,.045),(.081,.049),(.093,.048),(.096,.044)]],"Brass",leg)
    # Fluted elytra. Inlays follow the same domed cross sections as the wing surface.
    levels=[(.161,.009,.072,.092),(.185,.041,.080,.106),(.23,.068,.088,.124),
            (.285,.074,.090,.134),(.34,.070,.086,.135),(.378,.055,.079,.121),
            (.398,.030,.072,.105),(.40,.012,.069,.101)]
    profile("Wing case "+side,[(z,w,.034*w/.074,s*x,y) for z,w,x,y in levels],
            "Deep enamel",wing)
    for j,fraction in enumerate([-.32,.43]):
        rows=[]
        for k,(z,w,x,y) in enumerate(levels[1:-1]):
            f=fraction + .18*(k/5-.5)
            depth=y+.034*w/.074*math.sqrt(1-f*f)
            r=.0035*math.sin(math.pi*(k+.12)/5.24)
            rows.append([(s*(x+w*f)+r*math.cos(TAU*i/10), depth+.0006+.0017*math.sin(TAU*i/10),z) for i in range(10)])
        rings("Wing filament %s %d"%(side,j),rows,"Brass",wing)
    SOCKETS["socket_hand_"+side]=(wrist,(s*.217,-.071,.213))
SOCKETS.update(socket_eye=("head",(0,-.165,.594)),socket_seat=("thorax",(0,.02,.148)))

# A pen-brush cartridge telescopes from the right mitten during easel work.
brush_x, brush_y = -.217, -.068
bone("brush", (brush_x, brush_y, .195), "wrist.R")
def brush_section(name, sections, mat):
    profile(name, [(.195 + .035*(z-.195), .035*width, .035*width*.83, brush_x+.035*offset, brush_y)
                   for z, width, offset in sections], mat, "brush", 20)


brush_section("Brush ferrule", [(.135,.010,0),(.137,.012,0),(.142,.012,0),
                                (.145,.009,0),(.184,.012,0),(.199,.013,0)], "Brass")
brush_section("Brush tuft", [(.084,.001,-.009),(.093,.005,-.006),(.103,.010,-.003),
                             (.116,.014,-.001),(.126,.014,0),(.135,.01,0)], "Leather")

# Small vent escutcheon and its three stamped slots on the breast.
pebble("Breast escutcheon",(0,-.122,.304),(.064,.020,.054),"Brass","thorax",(-5,0,0))
for i,z in enumerate([.286,.303,.320]):
    pebble("Sound grille "+str(i),(0,-.140,z),(.026 if i!=1 else .034,.003,.0045),"Gaiter","thorax")

rig_data = bpy.data.armatures.new("Wick skeleton")
rig = bpy.data.objects.new("Wick",rig_data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for name,(p,parent) in BONES.items():
    b = rig_data.edit_bones.new(name)
    b.head,b.tail = p,p+Vector((0,.045,0))  # identity rest axes on every joint
    if parent:
        b.parent=rig_data.edit_bones[parent]
for name,(parent,pos) in SOCKETS.items():
    b = rig_data.edit_bones.new(name)
    b.head,b.tail=pos, Vector(pos)+Vector((0,.012,0))
    b.parent=rig_data.edit_bones[parent]
bpy.ops.object.mode_set(mode="OBJECT")
for obj in PARTS:
    obj.parent=rig
    obj.modifiers.new("Rigid assembly","ARMATURE").object=rig

# action duration in frames, held phase, face, studio azimuth
CLIPS = {
    "idle":(72,.22,"content",16), "walk":(20,.23,"happy",38), "turn":(30,.52,"curious",12),
    "sit":(60,.17,"content",34), "work":(44,.21,"thoughtful",-38), "look":(84,.25,"curious",8),
    "wave":(42,.43,"wink",-14), "cheer":(36,.49,"excited",12), "think":(72,.3,"thoughtful",-20),
    "rest":(96,.31,"sleepy",32)}
scene.render.fps=FPS

# Sample the planted boot geometry so pitching the legs always gives a grounded stance.
soles = {side:[v.co.copy() for v in bpy.data.objects["Boot "+side].data.vertices]
         for side in ("R","L")}


def pose(clip, phase):
    a=TAU*phase
    s,c=math.sin(a),math.cos(a)
    bob=(1-c)/2
    envelope=math.sin(math.pi*phase)**2
    angles={"thorax":(-1+s,0,0),"head":(1-.8*s,2*s,1.5*c)}
    squash=1+.009*s
    sides=[(-1,"R"),(1,"L")]
    height=0
    for sign,side in sides:
        angles["arm."+side]=(-7+2*s,-sign*(8+1.5*c),0)
        angles["wrist."+side]=(-4,0,0)
        angles["leg."+side]=(0,0,0)
    if clip=="walk":
        angles.update(thorax=(-6+2*math.cos(2*a),3*s,5*c),head=(3, -2*s,-3*c))
        for sign,side in sides:
            angles["leg."+side]=(sign*31*s,0,0)
            angles["arm."+side]=(-8-sign*27*s,-sign*9,0)
    elif clip=="turn":
        angles.update(head=(3*bob,8*s,28*s),thorax=(-3*bob,4*s,16*math.sin(a-.3)*envelope))
        for sign,side in sides:
            angles["leg."+side]=(-17*max(0,sign*s),0,sign*8*bob)
    elif clip in ("sit","rest"):
        asleep=clip=="rest"
        angles.update(thorax=((10 if asleep else 5)+s,3 if asleep else 0,0),
                      head=((20 if asleep else 7)+2*s,13 if asleep else 2*c,0))
        for sign,side in sides:
            angles["leg."+side]=(-72 if asleep else -56,-sign*9,0)
            angles["arm."+side]=((-17 if asleep else -60)+sign*(2 if asleep else 7)*s,-sign*9,0)
            angles["wrist."+side]=(-13+3*c,0,0)
    elif clip=="work":
        angles.update(thorax=(8+3*c,3*s,8*s),head=(2+3*c,-5+2*s,-5*s))
        angles["arm.R"]=(-75+13*c,18+17*s,-5)
        angles["wrist.R"]=(-10+8*s,14*c,0)
        angles["arm.L"]=(-23-5*c,-15,0)
    elif clip=="look":
        angles.update(head=(8*c,9*s,30*s),thorax=(2*c,3*s,9*math.sin(a-.24)))
    elif clip=="think":
        angles.update(head=(-3+2*c,8+2*s,-10),thorax=(1,4,3))
        angles["arm.R"]=(-73+3*s,13,-6)
        angles["wrist.R"]=(-20,0,-12)
    elif clip=="wave":
        angles.update(thorax=(-4*s,-8*envelope,5*envelope),head=(3*c,10*envelope,-5*s))
        angles["arm.R"]=(-9*envelope,9+93*envelope,0)
        angles["wrist.R"]=(0,(28+23*math.sin(3*a))*envelope,0)
    elif clip=="cheer":
        lift=max(0,-c)
        height=.078*lift**2
        squash=1-.065*math.sin(a)**4+.035*lift
        angles.update(thorax=(7*s,0,0),head=(8*lift-4*s,3*c,0))
        for sign,side in sides:
            angles["arm."+side]=(-18*bob,-sign*(8+91*bob),0)
            angles["leg."+side]=(sign*19*lift,0,0)
    for sign,side in sides:
        angles["wing."+side]=(1+3*math.sin(a-.4),sign*(2+4*bob),sign*(2+3*bob))
        if clip=="cheer":
            angles["wing."+side]=(18*bob,-sign*27*bob,-sign*19*bob)
    for i,name in enumerate(PROVIDERS):
        amp={"walk":8,"wave":8,"cheer":15,"rest":2}.get(clip,4)
        angles["vane."+name]=(amp*math.sin(a-.5-i*.22),
                              (amp*.65)*math.sin(a-.8-i*.25),0)
    for b in rig.pose.bones:
        b.matrix_basis=Matrix.Identity(4)
    for name,xyz in angles.items():
        rig.pose.bones[name].rotation_quaternion=Euler(tuple(math.radians(v) for v in xyz)).to_quaternion()
    rig.pose.bones["thorax"].scale=(1/math.sqrt(squash),1/math.sqrt(squash),squash)
    extension = 1.0 / .035 if clip == "work" else 1.0
    rig.pose.bones["brush"].scale = (extension,) * 3
    floor=[]
    for _,side in sides:
        name="leg."+side
        pivot=BONES[name][0]
        q=rig.pose.bones[name].rotation_quaternion
        floor.append(min((q @ (v-pivot)).z+pivot.z for v in soles[side]))
    rig.pose.bones["root"].location.z=height-min(floor)


rig.animation_data_create()
for name,(frames,*_) in CLIPS.items():
    action=bpy.data.actions.new(name)
    rig.animation_data.action=action
    for frame in range(frames+1):
        pose(name,frame/frames)
        for joint in BONES:
            b=rig.pose.bones[joint]
            b.keyframe_insert(data_path="rotation_quaternion",frame=frame)
        rig.pose.bones["root"].keyframe_insert(data_path="location",frame=frame)
        for joint in ("thorax", "brush"):
            rig.pose.bones[joint].keyframe_insert(data_path="scale", frame=frame)
    slot=rig.animation_data.action_slot
    track=rig.animation_data.nla_tracks.new()
    track.name=name
    strip=track.strips.new(name,0,action)
    strip.action_slot=slot
    track.mute=True
    rig.animation_data.action=None

for b in rig.pose.bones:
    b.matrix_basis=Matrix.Identity(4)
for track in rig.animation_data.nla_tracks:
    track.mute=False
model="claudey-astra.glb"
bpy.ops.export_scene.gltf(filepath=str(HERE/model),export_format="GLB",export_yup=True,
                          export_animation_mode="NLA_TRACKS",export_force_sampling=True)
for track in rig.animation_data.nla_tracks:
    track.mute=True

manifest=dict(schemaVersion=2,name="claudey-astra",label="Wick",model=model,
              voice=dict(pitch=294,speed=.92,wave="triangle"),viewScale=1.28,navRadius=.3,
              units="metres",gltfAxes=dict(up="+Y",forward="+Z"),height=.95,
              collisionCapsule=dict(radius=.3,height=.95),bones=list(BONES),sockets=list(SOCKETS),
              clips={k:v[0]/FPS for k,v in CLIPS.items()},clipNames={},
              stillTimes={k:v[0]*v[1]/FPS for k,v in CLIPS.items()},
              meshes=sorted(o.name for o in PARTS),materials=sorted(MATERIALS),
              faceMaterial="Night glass",faceControls="faces.json",faceBackground=SCREEN,
              providerMaterials=PROVIDERS,provenance="Original lantern moth designed and generated by build_model.py.",
              license="Private to the project owner.")
(HERE/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")

LIGHT="#FFE5AC"
PEACH="#F9AA86"
def oval(x,y,rx,ry,col):
    return dict(t="oval",cx=x,cy=y,rx=rx,ry=ry,c=col,a=1)


def stroke(points,width=.026,color=LIGHT):
    return dict(t="line",pts=points,w=width,c=color)


def arc(x,y,rx,depth,width=.026):
    return stroke([[x+rx*t/10,y+depth*(1-(t/10)**2)] for t in range(-10,11)],width)


def expression(name):
    ops=[]
    for sign in (-1,1):
        x=.5+.225*sign
        y=.462
        if name in ("sleepy","blink","proud") or (name=="wink" and sign==1):
            ops.append(arc(x,y,.067,.028 if name=="sleepy" else -.033,.030))
        elif name=="happy":
            ops.append(arc(x,y,.068,-.083,.040))
        elif name=="excited":
            ops.append(dict(t="fill",c=LIGHT,pts=[[x,y-.133],[x+.024,y-.033],[x+.078,y],
                [x+.023,y+.032],[x,y+.131],[x-.023,y+.033],[x-.078,y],[x-.024,y-.033]]))
        else:
            dx=.027 if name in ("curious","thoughtful") else 0
            ry=.112 if name=="surprised" or (name=="curious" and sign==1) else .084
            ops.append(oval(x+dx,y,.049,ry,LIGHT))
            ops.append(oval(x+dx+.042,y-.026,.015,.020,SCREEN))
        if name in ("curious","thoughtful","surprised","proud"):
            ops.append(arc(x,y-.16-(.03 if sign==1 and name=="curious" else 0),.042,-.017,.017))
        for j in range(3):
            ops.append(oval(x+sign*(.023+j*.029),.628-.017*(j%2),.008,.014,PEACH))
    if name in ("excited","happy","surprised"):
        ops.append(oval(.5,.642,.034 if name=="surprised" else .056,.050,LIGHT))
        if name!="surprised":
            ops.append(oval(.5,.659,.03,.014,PEACH))
    elif name=="sleepy":
        ops.append(oval(.5,.655,.019,.024,PEACH))
    elif name=="thoughtful":
        ops.append(stroke([[.48,.65],[.504,.639],[.534,.642]],.021))
    else:
        ops.append(arc(.5,.625,.054,.043))
    return ops


FACES={n:expression(n) for n in "happy surprised excited thoughtful curious proud sleepy content wink blink".split()}
(HERE/"faces.json").write_text(json.dumps(dict(version=1,faces=FACES),separators=(",",":"))+"\n")

def face_image(name):
    size=600
    image=Image.new("RGB",(size,size),SCREEN)
    draw=ImageDraw.Draw(image)
    for op in FACES[name]:
        if op["t"]=="oval":
            x,y,rx,ry=[op[key]*size for key in ("cx","cy","rx","ry")]
            draw.ellipse((x-rx,y-ry,x+rx,y+ry),fill=op["c"])
        else:
            pts=[(x*size,y*size) for x,y in op["pts"]]
            if op["t"]=="fill":
                draw.polygon(pts,fill=op["c"])
            else:
                w=round(size*op["w"])
                draw.line(pts,fill=op["c"],width=w,joint="curve")
                for x,y in pts:
                    draw.ellipse((x-w/2,y-w/2,x+w/2,y+w/2),fill=op["c"])
    return image


def make_sheet():
    sheet=Image.new("RGB",(1000,290),"#F3E3D0")
    draw=ImageDraw.Draw(sheet)
    font=ImageFont.load_default(size=17)
    for i,name in enumerate(FACES):
        x,y=(i%5)*200,(i//5)*145
        tile=face_image(name).resize((180,102),Image.Resampling.LANCZOS)
        mask=Image.new("L",tile.size)
        ImageDraw.Draw(mask).rounded_rectangle((0,0,179,101),radius=45,fill=255)
        sheet.paste(tile,(x+10,y+9),mask)
        draw.text((x+100,y+125),name,font=font,fill=SCREEN,anchor="mm")
    sheet.save(PREVIEWS/"faces.png")


def set_face(name):
    import numpy as np
    mat=MATERIALS["Night glass"]
    tree=mat.node_tree
    bsdf=tree.nodes.get("Principled BSDF")
    tex=tree.nodes.get("Studio expression")
    if not tex:
        tex=tree.nodes.new("ShaderNodeTexImage")
        tex.name="Studio expression"
        tree.links.new(tex.outputs["Color"],bsdf.inputs["Base Color"])
        tree.links.new(tex.outputs["Color"],bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value=.26
    image=bpy.data.images.get("Drawing "+name)
    if image is None:
        pixels=np.asarray(face_image(name).resize((300,300),Image.Resampling.LANCZOS).convert("RGBA"))[::-1]/255.
        image=bpy.data.images.new("Drawing "+name,width=300,height=300)
        image.pixels.foreach_set(np.ascontiguousarray(pixels,dtype=np.float32).ravel())
        image.update()
    tex.image=image


def studio():
    scene.render.engine="CYCLES"
    scene.render.threads_mode="FIXED"
    scene.render.threads=6
    scene.cycles.seed=0
    scene.cycles.samples=16
    scene.cycles.use_denoising=True
    scene.render.resolution_x=scene.render.resolution_y=512
    scene.render.resolution_percentage=100
    scene.view_settings.view_transform="Khronos PBR Neutral"
    scene.world=bpy.data.worlds.new("Softbox")
    scene.world.use_nodes=True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value=rgba("#F2DFCE")
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value=.48
    bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.0006))
    bpy.context.object.data.materials.append(material("Cyclorama","#E1BAA1",.95))
    for name,pos,energy,size,color in [
        ("Window",(-1.2,-1.8,2.8),80,1.55,(1,.91,.79)),
        ("Bounce",(1.6,-1.2,1.4),35,1.75,(.83,.91,1)),
        ("Edge",(1.05,1.5,2.2),95,1.1,(1,.86,.69))]:
        light=bpy.data.lights.new(name,"AREA")
        light.energy,light.shape,light.size,light.color=energy,"DISK",size,color
        obj=bpy.data.objects.new(name,light)
        scene.collection.objects.link(obj)
        obj.location=pos
        obj.rotation_euler=(Vector((0,0,.46))-obj.location).to_track_quat("-Z","Y").to_euler()
    data=bpy.data.cameras.new("Portrait")
    data.type="ORTHO"
    data.ortho_scale=1.15
    cam=bpy.data.objects.new("Portrait",data)
    scene.collection.objects.link(cam)
    scene.camera=cam
    return cam


def render(cam,file,angle,expression_name,elevation=.16):
    angle=math.radians(angle)
    target=Vector((0,0,.465))
    cam.location=target+Vector((2.8*math.sin(angle),-2.8*math.cos(angle),2.8*elevation))
    cam.rotation_euler=(target-cam.location).to_track_quat("-Z","Y").to_euler()
    set_face(expression_name)
    bpy.context.view_layer.update()
    scene.render.filepath=str(PREVIEWS/(file+".png"))
    bpy.ops.render.render(write_still=True)
    # Blender embeds timestamps and render timings in PNGs. Retain just the sRGB pixels.
    with Image.open(scene.render.filepath) as source:
        pixels = Image.frombytes("RGB", source.size, source.convert("RGB").tobytes())
    pixels.save(scene.render.filepath)


make_sheet()
cam=studio()
for b in rig.pose.bones:
    b.matrix_basis=Matrix.Identity(4)
for filename,angle in [("front",0),("three_quarter",32),("side",90),("back",180)]:
    render(cam,filename,angle,"content")
for name,(_,phase,face,angle) in CLIPS.items():
    pose(name,phase)
    render(cam,"pose_"+name,angle,face,.26)
pose("idle",.22)
# Twilight product views expose the difference between powered and unpowered glass.
for light in bpy.data.lights:
    light.energy *= .29
scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value=.15
for provider,mat in PROVIDERS.items():
    node=MATERIALS[mat].node_tree.nodes.get("Principled BSDF")
    node.inputs["Emission Color"].default_value=node.inputs["Base Color"].default_value
    node.inputs["Emission Strength"].default_value=.70
    render(cam,"glow_"+provider,14,"content")
    node.inputs["Emission Strength"].default_value=0


def contact_sheet(filename, tiles, columns, tile_size):
    caption_height = 31
    rows = math.ceil(len(tiles) / columns)
    sheet = Image.new("RGB", (columns * tile_size, rows * (tile_size + caption_height)), "#F3E3D0")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=16)
    for i, (source, caption) in enumerate(tiles):
        x = i % columns * tile_size
        y = i // columns * (tile_size + caption_height)
        with Image.open(PREVIEWS / (source + ".png")) as render_image:
            sheet.paste(render_image.resize((tile_size, tile_size), Image.Resampling.LANCZOS), (x, y))
        draw.text((x + tile_size / 2, y + tile_size + caption_height / 2),
                  caption, fill=SCREEN, font=font, anchor="mm")
    sheet.save(PREVIEWS / filename)


contact_sheet("poses.png", [("pose_" + name, name) for name in CLIPS], 5, 180)
contact_sheet("signals.png", [( "glow_" + key, label) for key, label in
                              [("claude","Claude"),("openai","OpenAI"),("gemini","Gemini")]], 3, 256)
