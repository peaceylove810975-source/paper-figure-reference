"""Illustrative Principled BSDF presets. Not measured optical or physical constants."""
# name: sRGB display swatch, metallic, roughness, transmission, IOR, coat,
# procedural texture family, spatial frequency (generated coordinates), bump strength
SPEC = {
'stainless_steel': ('abb8c0',.90,.25,0,1.46,.18,'grain',110,.045),
'brushed_steel': ('8598a5',.90,.32,0,1.45,.10,'brush',140,.14),
'aluminum': ('c4c9ce',.91,.36,0,1.44,.05,'grain',80,.05),
'copper': ('bc7759',.90,.28,0,1.46,.14,'grain',96,.07),
'tungsten': ('646972',.89,.39,0,1.47,.10,'brush',95,.09),
'platinum': ('b2aba6',.95,.22,0,1.46,.20,'grain',130,.03),
'graphite': ('444a50',.14,.66,0,1.46,0,'grain',100,.23),
'alumina': ('e7ded2',0,.43,0,1.55,.09,'grain',125,.06),
'boron_nitride': ('eee8db',0,.57,0,1.49,0,'grain',105,.08),
'quartz': ('cfdef1',0,.09,.93,1.46,.12,'smooth',0,0),
'refractory_brick': ('bb8c6c',0,.88,0,1.49,0,'porous',35,.32),
'insulation_wool': ('efdfbb',0,.95,0,1.43,0,'fibrous',85,.50),
'glass': ('c4e1e9',0,.06,.98,1.47,.08,'smooth',0,0),
'frosted_glass': ('b9d1d8',0,.38,.82,1.46,.08,'grain',160,.09),
'acrylic': ('b3dbe6',0,.13,.81,1.49,.20,'smooth',0,0),
'water': ('8cc5d5',0,.07,.89,1.33,.06,'smooth',0,0),
'molten_salt': ('d9a963',0,.19,.44,1.4,.17,'smooth',0,0),
'electrolyte': ('81b6b8',0,.16,.65,1.36,.10,'smooth',0,0),
'oil': ('c29656',0,.14,.62,1.46,.25,'smooth',0,0),
'rubber': ('38404a',0,.81,0,1.47,0,'grain',80,.13),
'plastic': ('4b7385',0,.39,0,1.46,.12,'grain',140,.035),
'ptfe': ('e5ecdf',0,.48,0,1.35,.05,'grain',106,.035),
'ceramic_adhesive': ('c7b9aa',0,.72,0,1.48,0,'porous',95,.20),
'powder_coated_metal': ('587b8e',.26,.47,0,1.45,.12,'porous',145,.09)}
ALIASES={'steel':'stainless_steel','ceramic':'alumina'}
def linear(hexcolor):
    rgb=[int(hexcolor[i:i+2],16)/255 for i in (0,2,4)]
    return tuple(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb)
def preset(name):
    h,m,r,t,i,c,*_=SPEC[ALIASES.get(name,name)]
    return linear(h),m,r,t,i,c
def texture(mat,name,bsdf):
    """Noise/wave surface normals; no image dependencies or copied textures."""
    spec=SPEC.get(ALIASES.get(name,name))
    if not spec or spec[6]=='smooth':return
    mode,scale,amp=spec[-3:]
    nodes,link=mat.node_tree.nodes,mat.node_tree.links.new
    co=nodes.new('ShaderNodeTexCoord')
    if mode in ('brush','fibrous'):
        n=nodes.new('ShaderNodeTexWave');n.wave_type='BANDS';n.bands_direction='X'
        n.inputs['Distortion'].default_value=1.7 if mode=='brush' else 7.5
        n.inputs['Detail'].default_value=3
    else:
        n=nodes.new('ShaderNodeTexNoise');n.inputs['Detail'].default_value=3.7 if mode=='porous' else 2
    n.inputs['Scale'].default_value=scale
    link(co.outputs['Generated'],n.inputs['Vector'])
    bump=nodes.new('ShaderNodeBump');bump.inputs['Strength'].default_value=amp
    bump.inputs['Distance'].default_value=.008 if mode!='fibrous' else .017
    link(n.outputs['Fac'],bump.inputs['Height']);link(bump.outputs['Normal'],bsdf.inputs['Normal'])
