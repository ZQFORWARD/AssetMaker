"""Pure procedural geometry recipes, also usable by Blender's isolated Python."""
import math

def layout(spec):
    w, h, t, o = (float(spec[k]) for k in ("width", "height", "thickness", "opening"))
    kind = spec["kind"]
    boxes = []
    sockets = []
    def box(name, center, size, material="surface", collision=True):
        boxes.append(dict(name=name, center=list(center), size=list(size), material=material, collision=collision))
    def socket(name, position, normal, family="wall"):
        sockets.append(dict(name=name, position=list(position), normal=list(normal), family=family))
    if kind in ("wall", "door", "window"):
        if kind == "wall":
            box("Wall", (0, h/2, 0), (w, h, t))
        else:
            sill, oh = (0, 2.15) if kind == "door" else (.85, 1.4)
            jamb = (w-o)/2
            box("LeftJamb", (-(w+o)/4, h/2, 0), (jamb, h, t))
            box("RightJamb", ((w+o)/4, h/2, 0), (jamb, h, t))
            box("Lintel", (0, (sill+oh+h)/2, 0), (o, h-sill-oh, t))
            if sill:
                box("SillWall", (0, sill/2, 0), (o, sill, t))
            trim = .05
            box("TrimLeft", (-o/2-trim/2, sill+oh/2, 0), (trim, oh, t+.08), "trim", False)
            box("TrimRight", (o/2+trim/2, sill+oh/2, 0), (trim, oh, t+.08), "trim", False)
            box("TrimTop", (0, sill+oh+trim/2, 0), (o+2*trim, trim, t+.08), "trim", False)
            if sill:
                box("WindowSill", (0, sill-trim/2, 0), (o+2*trim, trim, t+.14), "trim", False)
        socket("A", (-w/2, 0, 0), (-1, 0, 0))
        socket("B", (w/2, 0, 0), (1, 0, 0))
    elif kind == "corner":
        box("BackWall", (0, h/2, -w/2+t/2), (w, h, t))
        box("SideWall", (-w/2+t/2, h/2, t/2), (t, h, w-t))
        socket("A", (w/2, 0, -w/2+t/2), (1, 0, 0))
        socket("B", (-w/2+t/2, 0, w/2), (0, 0, 1))
    elif kind == "floor":
        box("Floor", (0, -t/2, 0), (w, t, w))
        for name, p, n in [("A",(-w/2,0,0),(-1,0,0)),("B",(w/2,0,0),(1,0,0)),
                           ("C",(0,0,-w/2),(0,0,-1)),("D",(0,0,w/2),(0,0,1))]:
            socket(name, p, n, "floor")
    elif kind == "stairs":
        count = math.ceil(h/.18)
        for i in range(count):
            rise = h*(i+1)/count
            box("Step_%02d" % i, (0, rise/2, -w/2+(i+.5)*w/count), (1.4, rise, w/count))
        socket("A", (0, 0, -w/2), (0, 0, -1), "stair_bottom")
        socket("B", (0, h, w/2), (0, 0, 1), "stair_top")
    return boxes, sockets
