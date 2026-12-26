"""Deterministic studio bands and short-range ray occlusion for technical illustrations.

The BSDF studio remains available for new physical-material renders. This alternate
Cycles shader emphasizes curvature, joints and cut faces under a white page.
Display tints and transparency are graphic conventions, not measured properties.
"""
from mathutils import Vector
from device_materials import preset


def configure(sc, cfg):
    basis = sc.camera.matrix_world.to_3x3()
    extent = sc.camera.data.ortho_scale
    for part in cfg["parts"]:
        obj = sc.objects[part["id"]]
        mat = obj.data.materials[0]
        if mat.get("illustration_studio"):
            continue
        mat["illustration_studio"] = True
        key = part["material"]
        color, metal, rough, trans, _, coat = preset(key)
        if cfg["render"].get("material_colors", {}).get(key):
            from device_materials import linear
            color = linear(cfg["render"]["material_colors"][key])
        tree = mat.node_tree
        tree.nodes.clear()
        cursor = [0]

        def node(kind):
            n = tree.nodes.new("ShaderNode"+kind)
            n.location = ((cursor[0]//6)*230, -(cursor[0]%6)*270)
            cursor[0] += 1
            return n

        def put(n, slot, value):
            if hasattr(value, "is_output"):
                tree.links.new(value, n.inputs[slot])
            else:
                n.inputs[slot].default_value = value
            return n

        def scalar(op,a,b):
            n=node("Math")
            n.operation=op
            return put(put(n,0,a),1,b).outputs[0]

        def vec(op,a,b):
            n=node("VectorMath")
            n.operation=op
            put(put(n,0,a),"Scale" if op == "SCALE" else 1,b)
            return n.outputs["Value" if op == "DOT_PRODUCT" else "Vector"]

        def axis(x,y,z):
            return basis @ Vector((x,y,z)).normalized()

        def dot(direction):
            return vec("DOT_PRODUCT", normal, direction)

        def highlight(direction, strength, power):
            cosine=scalar("MAXIMUM",dot(direction),0.)
            return scalar("MULTIPLY",scalar("POWER",cosine,power),strength)

        normal=node("NewGeometry").outputs["Normal"]
        # Broad upper-left key, soft frontal fill and a lower right bounce.
        key_light=dot(axis(-.67,.82,.63))
        brightness=scalar("ADD", .62, scalar("MULTIPLY", key_light, .40))
        brightness=scalar("ADD",brightness,highlight(axis(.96,.22,.30),.14,3.))
        if metal > .5:
            # Vertical strips like a cylindrical object photographed in a light tent.
            x=scalar("ADD",.5,scalar("MULTIPLY",.5,dot(axis(1,0,0))))
            ramp=node("ValToRGB")
            ramp.color_ramp.interpolation="B_SPLINE"
            values=[(0.,.6),(.08,.17),(.17,.52),(.24,1.24),(.315,1.49),
                    (.395,.72),(.49,.24),(.59,.5),(.69,1.16),(.745,.56),(.84,.16),(.98,.40),(1.,.85)]
            for j,(pos,rad) in enumerate(values):
                if j == 0 or j == len(values)-1:
                    e=ramp.color_ramp.elements[0 if j==0 else -1]
                else:
                    e=ramp.color_ramp.elements.new(pos)
                v=rad*(1-rough*.55)+.38*rough
                e.color=(v,v,v,1.)
            put(ramp,0,x)
            brightness=scalar("ADD",scalar("MULTIPLY",brightness,.48),
                              scalar("MULTIPLY",ramp.outputs["Color"],.83))
        shade=vec("SCALE",color,brightness)
        spec=highlight(axis(-.33,.39,1),.10+.21*metal+.14*trans,26.+48.*(1.-rough))
        rim=highlight(axis(.85,.2,.26),.15+.28*metal+.12*trans,9.)
        spec=scalar("ADD",spec,rim)
        if trans or metal:
            spec=scalar("ADD",spec,highlight(axis(-.85,.22,.15),.23,10.))
        tint=vec("ADD",shade,vec("SCALE",(.93,.98,1.),spec))
        # Small-radius contact shadows make the assembly order readable.
        ao=node("AmbientOcclusion")
        ao.samples=5
        put(ao,"Distance",extent*.092)
        occlusion=scalar("ADD",.43,scalar("MULTIPLY",ao.outputs["AO"],.57))
        emission=put(node("Emission"),"Color",vec("SCALE",tint,occlusion))
        shader=emission.outputs[0]
        opacity=part.get("opacity",1.)
        if key in ("glass","quartz","acrylic","frosted_glass"):
            opacity=min(opacity, .48 if key!="frosted_glass" else .69)
        if opacity < 1:
            mix=node("MixShader")
            put(mix,0,opacity)
            put(mix,1,node("BsdfTransparent").outputs[0])
            put(mix,2,shader)
            shader=mix.outputs[0]
        put(node("OutputMaterial"),"Surface",shader)
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    sc.render.use_compositing = False
    sc.cycles.use_denoising = False
    sc.cycles.max_bounces = 1
    sc.cycles.transparent_max_bounces = 12
    sc["illustration_studio"] = "Graphic material colours, studio reflections and local occlusion"
