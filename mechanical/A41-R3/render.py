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
    window.SetSize(900,750) if name.startswith('view') else window.SetSize(1500,1240)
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
    # Illustrative envelope only. Do not machine mating features from these proxies.
    frame=box(-14,-21,0,8,35,43).fuse(box(-14,6,0,35,8,43))
    rig=[(frame,'8B9AAA'),(cyl((-36,4,23),17,22,(1,0,0)),'A8B4C1'),
         (cyl((-41,4,23),14,5,(1,0,0)),'455464'),(cyl((7,14,30.5),17,22,(0,1,0)),'A8B4C1'),
         (cyl((7,36,30.5),14,5,(0,1,0)),'455464'),
         (cyl((7,0,30.5),7,6,(0,1,0)),'475E73'),
         (cyl((-6,4,23),7,6,(1,0,0)),'475E73')]
    mounted=main+stand+hardware+rig+laser
    def arrow(a,b):
        v=V(*b)-V(*a)
        u=v.normalized()
        return [(cyl(a,1.0,v.Length-4,u.toTuple()),'E13E32'),
                (cq.Solid.makeCone(1.8,0,4,V(*b)-u*4,u),'E13E32')]
    paths=arrow((LX,LY,DEPTH-1.25),(LX,LY,23))+arrow((7,-2,30.5),(7,-53,30.5))
    show('assembly.png',mounted+paths,(400,-235,500),(0,26,23),99)
    show('detail.png',mounted+paths,(285,-230,560),(5,-3,30),54)
    show('path.png',main[:4]+rig+laser+hardware[8:12]+paths,(600,-75,55),(0,-8,35),51)
    show('side.png',mounted+paths,(-600,-135,110),(0,0,32),62)
    show('exploded.png',[(s.translate(o),c) for (s,c),o in zip(main,[(0,0,0),(0,23,26),(0,0,60),(0,-24,60),(0,0,18)])],(340,215,510),(5,36,43),140)
    for i in range(24):
        a=i*np.pi/12
        show(f'view{i}.png',mounted+paths,(550*np.sin(a),-160,550*np.cos(a)),(0,28,23),105)

if __name__=='__main__':
    main()
