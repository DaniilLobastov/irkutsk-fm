"""Generate the Uno breadboard enclosure in millimeters using OpenCascade."""

import math
import os
import struct
from collections import Counter
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec


WIDTH, DEPTH, BASE_HEIGHT = 178, 134, 56
WALL, FLOOR, LID = 1.6, 2, 2
CLOSURE = [(6, 6), (172, 6), (82, DEPTH-6), (172, DEPTH-6)]
UNO_X, UNO_Y, UNO_Z = 3.8, 78, 8
UNO_HOLES = [(UNO_X+x, UNO_Y+y) for x,y in
             [(13.97,2.54), (15.24,50.80), (66.04,7.62), (66.04,35.56)]]
LCD_X, LCD_Y = 127, DEPTH-27
LCD_HOLES = [(LCD_X+dx, LCD_Y+dy) for dx in (-37.5,37.5) for dy in (-15.5,15.5)]
SPEAKER_X, SPEAKER_Y = 48, DEPTH-32
ANTENNA_X, ANTENNA_Y = 105, DEPTH-8
BUTTONS = [(109,77),(145,77)]
VOLUME_Y, VOLUME_Z, VOLUME_WALL = 100, 27, 2.8
OUT = Path(__file__).resolve().parent
os.chdir(OUT)


def box(x,y,z,w,d,h):
    return BRepPrimAPI_MakeBox(gp_Pnt(x,y,z),w,d,h).Shape()


def pin(x,y,z,r,h):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,z),gp_Dir(0,0,1)),r,h).Shape()


def volume_axis(inset,radius,length):
    axis = gp_Ax2(gp_Pnt(WIDTH-inset,VOLUME_Y,VOLUME_Z),gp_Dir(-1,0,0))
    return BRepPrimAPI_MakeCylinder(axis,radius,length).Shape()


def combine(operation,a,b):
    result = operation(a,b)
    assert result.IsDone()
    result.SimplifyResult()
    return result.Shape()


def add(a,b):
    return combine(BRepAlgoAPI_Fuse,a,b)


def cut(a,b):
    return combine(BRepAlgoAPI_Cut,a,b)


def rounded(x,y,z,w,d,h,r):
    shape = add(box(x+r,y,z,w-2*r,d,h),box(x,y+r,z,w,d-2*r,h))
    for cx in (x+r,x+w-r):
        for cy in (y+r,y+d-r):
            shape = add(shape,pin(cx,cy,z,r,h))
    return shape


def single_solid(shape):
    solids = TopExp_Explorer(shape,TopAbs_SOLID)
    assert solids.More() and BRepCheck_Analyzer(shape).IsValid()
    solids.Next()
    assert not solids.More()


def write_mesh(shape,name):
    single_solid(shape)
    BRepMesh_IncrementalMesh(shape,0.06,False,0.22,True).Perform()
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    temporary = Path('print-export.stl')
    assert writer.Write(shape,str(temporary))
    data = temporary.read_bytes()
    count, = struct.unpack_from('<I',data,80)
    assert len(data) == 84+count*50
    edges = Counter()
    for index in range(count):
        values = struct.unpack_from('<9f',data,96+index*50)
        vertices = [tuple(round(coord,4) for coord in values[i:i+3]) for i in (0,3,6)]
        for i in range(3):
            edges[tuple(sorted((vertices[i],vertices[(i+1)%3])))] += 1
    assert set(edges.values()) == {2}
    temporary.replace(OUT/name)
    print(name,count,'triangles, watertight')


def write_step(items,name):
    writer = STEPControl_Writer()
    for label,shape in items:
        single_solid(shape)
        Interface_Static.SetCVal_s('write.step.product.name',label)
        assert writer.Transfer(shape,STEPControl_AsIs) == IFSelect_RetDone
    temporary = Path('cad-export.step')
    assert writer.Write(str(temporary)) == IFSelect_RetDone
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(temporary)) == IFSelect_RetDone
    assert reader.TransferRoots() == len(items)
    for i in range(1,len(items)+1):
        single_solid(reader.Shape(i))
    temporary.replace(OUT/name)


base = cut(rounded(0,0,0,WIDTH,DEPTH,BASE_HEIGHT,6),
           rounded(WALL,WALL,FLOOR,WIDTH-2*WALL,DEPTH-2*WALL,BASE_HEIGHT,6-WALL))
# The USB cable overmold can enter the side opening to reach a recessed socket.
base = cut(base,box(-1,UNO_Y+26,4.5,4,23,19))
base = add(base,volume_axis(WALL-0.1,7,VOLUME_WALL-WALL+0.1))
base = cut(base,volume_axis(-1,3.7,VOLUME_WALL+2))
for x,y in CLOSURE:
    base = add(base,pin(x,y,0,5.2,BASE_HEIGHT))
    base = cut(base,pin(x,y,BASE_HEIGHT-7,2.05,8))
# Internal guides leave the breadboard removable and accept its adhesive backing.
for x in (18,146):
    for y in (8.9,66.5):
        base = add(base,box(x,y,0,10,2,5))
for x in (3.9,172):
    base = add(base,box(x,32,0,2,11,5))
for x,y in UNO_HOLES:
    base = add(base,pin(x,y,0,2.7,UNO_Z))
    base = cut(base,pin(x,y,UNO_Z-4.5,1.1,5.5))

# Print the lid outer face down. Transform it into installed coordinates for STEP.
lid = rounded(0,0,0,WIDTH,DEPTH,LID,6)
lid = cut(lid,rounded(LCD_X-36,DEPTH-LCD_Y-12.5,-1,72,25,4,1.25))
for i in range(-7,8):
    length = 20 - 0.14*i*i
    x = SPEAKER_X+3.8*i
    lid = cut(lid,rounded(x-1.1,DEPTH-SPEAKER_Y-length/2,-1,2.2,length,4,0.95))
for dx in (-32.5,32.5):
    for dy in (-17.5,17.5):
        x,y = SPEAKER_X+dx,DEPTH-(SPEAKER_Y+dy)
        slot = rounded(x-3.8,y-2.4,-1,7.6,4.8,4,2.2)
        tilt = gp_Trsf()
        tilt.SetRotation(gp_Ax1(gp_Pnt(x,y,0),gp_Dir(0,0,1)),
                         -math.copysign(math.pi/4,dx*dy))
        lid = cut(lid,BRepBuilderAPI_Transform(slot,tilt,True).Shape())
for x,y in BUTTONS:
    lid = cut(lid,pin(x,DEPTH-y,-1,6.1,4))
lid = add(lid,pin(ANTENNA_X,DEPTH-ANTENNA_Y,LID-0.1,6,5-LID+0.1))
lid = cut(lid,pin(ANTENNA_X,DEPTH-ANTENNA_Y,-1,1.5,7))
for x,y in CLOSURE:
    lid = cut(lid,pin(x,DEPTH-y,-1,1.7,4))
for x,y in LCD_HOLES:
    lid = cut(lid,rounded(x-2.4,DEPTH-y-1.7,-1,4.8,3.4,4,1.55))
for x in (27,143):
    for y in (WALL+0.35,DEPTH-WALL-2.35):
        lid = add(lid,box(x,y,LID-0.1,11,2,2.6))
rotation = gp_Trsf()
rotation.SetRotation(gp_Ax1(gp_Pnt(0,0,0),gp_Dir(1,0,0)),math.pi)
rotation.SetTranslationPart(gp_Vec(0,DEPTH,BASE_HEIGHT+LID))
closed_lid = BRepBuilderAPI_Transform(lid,rotation,True).Shape()

breadboard = box(6.45,11.5,FLOOR,165.1,54.6,8.5)
uno = box(UNO_X,UNO_Y,UNO_Z,68.6,53.4,1.6)
for x,y in UNO_HOLES:
    uno = cut(uno,pin(x,y,UNO_Z-1,1.6,4))
lcd = box(LCD_X-40,LCD_Y-18,BASE_HEIGHT-12,80,36,1.6)
for x,y in LCD_HOLES:
    lcd = cut(lcd,pin(x,y,BASE_HEIGHT-13,1.35,4))
shell = [('Base',base),('Lid',closed_lid)]
components = [
    ('Breadboard_830',breadboard),
    ('Uno_R3_PCB',uno),
    ('Uno_R3_USB_envelope',box(2.2,UNO_Y+32,9.6,16,12.5,11)),
    ('Breadboard_jumper_clearance',box(9,14,10.5,160,50,40)),
    ('Harness_corridor',box(9,69,2,160,8,32)),
    ('LCD1602_PCB',lcd),
    ('LCD1602_front_envelope',box(LCD_X-35,LCD_Y-12,BASE_HEIGHT-10.4,70,24,10.4)),
    ('PCF8574T_and_connector_clearance',box(88,LCD_Y+5,BASE_HEIGHT-28,54,12,16)),
    ('Speaker_frame_70x40',box(SPEAKER_X-35,SPEAKER_Y-20,BASE_HEIGHT-3,70,40,2)),
    ('Speaker_depth_allowance',box(SPEAKER_X-29,SPEAKER_Y-10,BASE_HEIGHT-21,58,20,18)),
    ('Stereo_amp_PCB',box(WIDTH-VOLUME_WALL-20,VOLUME_Y-6,19,20,27,1.6)),
    ('B50K_pot_body',box(WIDTH-VOLUME_WALL-16,VOLUME_Y-6,20.6,16,12,12.8)),
    ('Amp_470uF',pin(WIDTH-13,VOLUME_Y+10,20.6,3.3,8)),
    ('Volume_bushing',volume_axis(VOLUME_WALL-6,3.5,6)),
    ('Volume_shaft',volume_axis(VOLUME_WALL-16,3,10)),
]
for label,(x,y) in zip(('Previous','Next'),BUTTONS):
    components.append((label+'_button_inside',pin(x,y,BASE_HEIGHT-18,8,18)))
    components.append((label+'_button_head',pin(x,y,BASE_HEIGHT+LID,8,4)))
assembly = shell+components
for i,(label,shape) in enumerate(assembly):
    for other,other_shape in assembly[i+1:]:
        intersection = BRepAlgoAPI_Common(shape,other_shape).Shape()
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(intersection,props)
        assert props.Mass()<0.0001,(label,other,props.Mass())

write_mesh(base,'base.stl')
write_mesh(lid,'lid.stl')
write_step(shell,'enclosure.step')
write_step(assembly,'assembly.step')
