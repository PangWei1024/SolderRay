"""SolderRay A41 passive fixture. Assembly: X right, Y up, Z towards observer, mm."""
from pathlib import Path
from itertools import combinations
import json
import cadquery as cq
from cadquery import Vector as V
import trimesh

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'print'
OUT.mkdir(exist_ok=True)
RING_FIT = 54.8
PITCH = 20.0
M4 = 4.6
M3 = 3.5
PLATE = 7.
BARREL = 6.2
GAP = .6
LX, LY = -53., -10.
HEIGHT = 23.
HALF = 3.75
Z_AXIS = (0,0,1)


def box(x,y,z,w,d,h,r=0):
    q = cq.Workplane("XY").box(w,d,h,centered=False)
    if r:
        q = q.edges("|Z").fillet(r)
    return q.val().translate((x,y,z))


def cyl(center,diameter,h,axis=Z_AXIS):
    return cq.Solid.makeCylinder(diameter/2,h,V(*center),V(*axis))


def slot(x,y,z,length,d,h):
    return cq.Workplane("XY").center(x,y).slot2D(length,d,90).extrude(h).val().translate((0,0,z))


def drill_pattern(s):
    for x in (-PITCH/2,PITCH/2):
        for y in (-PITCH/2,PITCH/2):
            s=s.cut(cyl((x,y,-12),M4,20))
    return s


def backplate():
    body=box(-30,-33,-PLATE,60,66,PLATE,7)
    neck=box(-25,21,-PLATE,50,55,PLATE,6)
    s=drill_pattern(body.fuse(neck).clean())
    for x in (-12,12):
        s=s.cut(cyl((x,66,-10),M4,15))
    # Independent lanyard loop and two tie slots for low-voltage wiring.
    s=s.cut(cyl((0,66,-10),6,15))
    return s.cut(box(-13,36,-10,26,13,15,5)).clean()


def hanger():
    # Print on top flange. All sections shrink in the build direction.
    flange=cyl((0,108,13),68,5,(0,1,0))
    boss=cyl((0,78,13),RING_FIT,30,(0,1,0))
    lug=box(-19,54,0,38,24,22,3)
    s=flange.fuse(boss,lug).clean()
    for x in (-12,12):
        s=s.cut(cyl((x,66,-1),M4,26))
    s=s.cut(cyl((0,66,-1),6,26))
    return s.clean()


def clamp(lo,hi,groove=False):
    s=box(LX-HALF,LY-13,lo,2*HALF,26,hi-lo,1.6)
    for y in (LY-9, LY+9):
        s=s.cut(cyl((LX,y,lo-1),M3,hi-lo+2))
    if groove:
        s=s.cut(cyl((LX-8,LY,HEIGHT),BARREL,16,(1,0,0)))
    return s.clean()


def ring_gauge():
    return cyl((0,0,0),RING_FIT,4).cut(cyl((0,0,-1),RING_FIT-6,6))


def orientation(s,name):
    if name=='02_hanger':
        s=s.rotate((0,0,0),(1,0,0),-90)
    if name=='04_cap':
        s=s.rotate((0,0,0),(1,0,0),180)
    b=s.BoundingBox()
    return s.translate((-b.xmin,-b.ymin,-b.zmin))


def make():
    return {
        '01_plate':backplate(),
        '02_hanger':hanger(),
        '03_saddle':clamp(HEIGHT-19, HEIGHT-GAP/2, True),
        '04_cap':clamp(HEIGHT+GAP/2, HEIGHT+6, True),
        
    }


def proxy():
    # Conservative standalone clearance block for the A41; no inferred motor geometry.
    ring=cyl((0,86,13),64,22,(0,1,0)).cut(cyl((0,85,13),56,24,(0,1,0)))
    arm=cyl((32,97,13),12,130,(1,0,0))
    brass=cyl((LX-5,LY,HEIGHT),6,10,(1,0,0))
    pcb=box(LX-16,LY-3,HEIGHT-.75,11,6,1.5)
    return {'ring_ref':ring,'arm_ref':arm,'barrel_ref':brass,'pcb_ref':pcb,
            'A41_clearance':box(-45,-24,0,69,73,43)}


def bolt(x,y,z,d,length,head):
    return cyl((x,y,z),d,length).fuse(cyl((x,y,z-head),1.8*d,head))


def fasteners():
    hardware={}
    for i,x in enumerate((-12,12)):
        hardware[f'mount_bolt_{i}']=bolt(x,66,-PLATE,4,40,4)
        hardware[f'mount_nut_{i}']=cyl((x,66,22),8,4).cut(cyl((x,66,21),4,6))
    for i,y in enumerate((LY-9, LY+9)):
        hardware[f'clamp_bolt_{i}']=bolt(LX,y,-PLATE,3,45,3)
        hardware[f'clamp_nut_{i}']=cyl((LX,y,HEIGHT+6),6,3).cut(cyl((LX,y,HEIGHT+5),3,5))
    return hardware


def build():
    parts=make()
    optional={'T1_ring_gauge':ring_gauge(),
              'T2_hole_gauge':drill_pattern(box(-17,-17,-2,34,34,2,3))}
    data={}
    for name,shape in {**parts,**optional}.items():
        assert shape.isValid() and len(shape.Solids())==1, name
        target=OUT/(name+'.stl')
        orientation(shape,name).exportStl(str(target),tolerance=.02,angularTolerance=.08,relative=False)
        mesh=trimesh.load_mesh(target)
        assert mesh.is_volume and mesh.body_count==1, name
        data[name]={'size_mm':mesh.extents.round(2).tolist(),'solid_cm3':round(mesh.volume/1000,2)}
        print(name,data[name],flush=True)
    assembly=cq.Assembly(name='SolderRay_A41')
    colors=['#193B56','#308C96','#EB923E','#FFB755','#3B8D9D']
    fixture=cq.Assembly(name='Clamp_only')
    for (name,s),color in zip(list(parts.items())[2:4],colors[2:]):
        fixture.add(s,name=name,color=cq.Color(color))
    fixture.export(str(ROOT/'clamp-only.step'))
    for (name,s),color in zip(list(parts.items())[:2],colors):
        assembly.add(s,name=name,color=cq.Color(color))
    assembly.export(str(ROOT/'mount.step'))
    refs=proxy()
    refs={k:v for k,v in refs.items() if k not in ('barrel_ref','pcb_ref')}
    parts=dict(list(parts.items())[:2])
    hardware={k:v for k,v in fasteners().items() if k.startswith('mount_')}
    for name,shape in {**refs,**hardware}.items():
        assembly.add(shape,name=name,color=cq.Color(.85,.7,.3,.23) if name=='A41_clearance' else cq.Color('#9DA7B3'))
    assembly.export(str(ROOT/'fit-check.step'))
    for (a,x),(b,y) in combinations({**parts,**refs,**hardware}.items(),2):
        overlap=x.intersect(y).Volume()
        assert overlap<.001,(a,b,overlap)
    (ROOT/'dimensions.json').write_text(json.dumps(data,indent=2))
    print('Pass: STEP, closed meshes, nominal clearance check.')


if __name__=='__main__':
    build()
