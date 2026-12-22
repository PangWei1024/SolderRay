"""CAD preview of passive fixture. A41 and stand shown schematically."""
from mount import *
import vtk
from vtk.util.colors import *
from vtk.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
import numpy as np

def color(s):
    return tuple(int(s[i:i+2],16)/255 for i in (0,2,4))

def show(name,items,eye,center,scale):
    renderer=vtk.vtkRenderer()
    renderer.SetBackground(*color("EDF2F6"))
    window=vtk.vtkRenderWindow()
    window.SetOffScreenRendering(1)
    window.SetMultiSamples(8)
    window.AddRenderer(renderer)
    window.SetSize(1500,1240)
    for shape,tint in items:
        vertices,faces=shape.tessellate(.025,.12)
        pts=vtk.vtkPoints()
        pts.SetData(numpy_to_vtk(np.array([v.toTuple() for v in vertices]),deep=True))
        cells=vtk.vtkCellArray()
        cells.ImportLegacyFormat(numpy_to_vtkIdTypeArray(np.column_stack([np.full(len(faces),3),faces]).astype(np.int64).ravel(),deep=True))
        mesh=vtk.vtkPolyData()
        mesh.SetPoints(pts)
        mesh.SetPolys(cells)
        normals=vtk.vtkPolyDataNormals()
        normals.SetInputData(mesh)
        normals.SetFeatureAngle(35)
        mapper=vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(normals.GetOutputPort())
        actor=vtk.vtkActor()
        actor.SetMapper(mapper)
        mat=actor.GetProperty()
        mat.SetColor(*color(tint))
        mat.SetAmbient(.27)
        mat.SetDiffuse(.80)
        mat.SetSpecular(.2)
        mat.SetSpecularPower(30)
        renderer.AddActor(actor)
    renderer.AutomaticLightCreationOff()
    for pos,brightness in [((-350,580,400),.92),((420,80,260),.55),((140,350,-300),.65)]:
        light=vtk.vtkLight()
        light.SetPosition(*pos)
        light.SetFocalPoint(*center)
        light.SetIntensity(brightness)
        renderer.AddLight(light)
    camera=renderer.GetActiveCamera()
    camera.ParallelProjectionOn()
    camera.SetFocalPoint(*center)
    camera.SetPosition(*(np.array(center)+np.array(eye)))
    camera.SetViewUp(0,1,0)
    camera.SetParallelScale(scale)
    renderer.ResetCameraClippingRange()
    window.Render()
    grab=vtk.vtkWindowToImageFilter()
    grab.SetInput(window)
    grab.Update()
    out=vtk.vtkPNGWriter()
    out.SetFileName(str(ROOT/name))
    out.SetInputConnection(grab.GetOutputPort())
    out.Write()
    window.Finalize()

def main():
    parts=make()
    refs=proxy()
    colors=['234563','15998F','EC8630','FFAE47','49B5B8']
    main=[(s,c) for s,c in zip(parts.values(),colors)]
    hardware=[(s,'8997A4') for s in fasteners().values()]
    hardware+=[(bolt(x,y,-7,4,10,4),'8192A4') for x,y in [(-10,-10),(10,10)]]
    stand=[(refs['ring_ref'],'374754'),(cyl((31,97,13),12,64,(1,0,0)),'A5B3C1'),
           (cyl((-43,97,13),4,17,(1,0,0)),'8293A7'),(cyl((-49,97,13),9,9,(1,0,0)),'354353')]
    laser=[(refs['barrel_ref'],'EEB545'),(refs['pcb_ref'],'087E59')]
    for y,c in [(LY+1,'BA3A2A'),(LY-1,'162738')]:
        laser.append((cyl((LX-32,y,HEIGHT),1,16,(1,0,0)),c))
    # Illustrative envelope only. Do not machine mating features from these proxies.
    frame=box(-14,-21,0,8,35,43).fuse(box(-14,6,0,35,8,43))
    frame=frame.cut(cyl((-20,-10,23),9.5,18,(1,0,0)))
    rig=[(frame,'8B9AAA'),(cyl((-36,4,23),17,22,(1,0,0)),'A8B4C1'),
         (cyl((-41,4,23),14,5,(1,0,0)),'455464'),(cyl((7,14,30.5),17,22,(0,1,0)),'A8B4C1'),
         (cyl((7,36,30.5),14,5,(0,1,0)),'455464'),
         (cyl((7,0,30.5),7,6,(0,1,0)),'475E73'),
         (cyl((-6,4,23),7,6,(1,0,0)),'475E73')]
    show('assembly.png',main+stand+hardware+laser+rig,(-280,205,530),(0,39,12),101)
    show('rear.png',main+stand+hardware+laser+rig,(220,145,-530),(0,40,10),101)
    offsets=[(0,0,0),(0,29,33),(-4,0,37),(-4,0,77),(-4,0,16)]
    exploded=[(s.translate(o),c) for (s,c),o in zip(main,offsets)]
    exploded.extend([(s.translate((-4,0,57)),c) for s,c in laser[:2]])
    show('exploded.png',exploded,(-410,240,410),(-19,31,33),133)
    show('clamp.png',[(s,c) for s,c in (main+hardware+laser) if s.BoundingBox().xmax < -30],
         (-300,280,500),(-60,-10,15),33)

if __name__=='__main__':
    main()
