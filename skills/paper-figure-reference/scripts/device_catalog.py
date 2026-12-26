"""Original, illustrative equipment families (ten disciplines; six entries each).
Not engineering drawings, pressure ratings, measured setups, or manufacturing plans.
"""
from math import sin,cos,pi
from device_geometry import Assembly
GROUPS=[
('反应设备','stirred:搅拌反应釜 fixed_bed:固定床反应器 tubular:管式反应器 bubble:鼓泡塔 electrolyzer:电解槽 coil_reactor:盘管反应器'),
('分离设备','distill:精馏塔 absorber:吸收塔 flash:闪蒸罐 cyclone:旋风分离器 membrane:膜分离组件 adsorb:吸附柱'),
('换热与储存','shell_tube:管壳式换热器 plate_hx:板式换热器 condenser:冷凝器 reboiler:再沸器 vertical_tank:立式储罐 horizontal_tank:卧式储罐'),
('流体输送','centrifugal_pump:离心泵 metering:计量泵 compressor:压缩机 blower:鼓风机 static_mixer:静态混合器 filter:过滤器'),
('阀门与仪表','hand_valve:手动阀 control_valve:调节阀 check_valve:止回阀 rotameter:转子流量计 pressure:压力表 temperature:温度探头'),
('辅助设备','mass_flow:质量流量控制器 gas_bottle:气瓶 sample_bottle:取样瓶 thermostat:恒温槽 analyzer:在线分析仪 daq:数据采集器'),
('高温实验','box_furnace:箱式炉 tube_furnace:管式炉 well_furnace:井式炉 vacuum_oven:真空干燥箱 graphite_cup:石墨坩埚 alumina_cup:刚玉坩埚'),
('电化学实验','conductivity:高温电导池 three_electrode:三电极电解池 flow_cell:板式流动池 h_cell:H型电解池 rde:旋转圆盘电极 potentiostat:电化学工作站'),
('材料实验','ball_mill:球磨机 centrifuge:离心机 ultrasonic:超声清洗器 stir_plate:磁力搅拌器 hydrothermal:水热反应釜 vacuum_filter:真空抽滤装置'),
('能源与环保','fuel_cell:燃料电池 battery:电池模组 hydrogen:储氢罐 gas_liquid:气液分离器 scrubber:洗涤塔 baghouse:袋式除尘器')]
INDEX={s.split(':')[0]:(cat,s.split(':')[1]) for cat,row in GROUPS for s in row.split()}
PRIORITY={'well_furnace','tube_furnace','graphite_cup','conductivity','stirred','fixed_bed','tubular','bubble','flow_cell','shell_tube','plate_hx','distill'}
ST='stainless_steel';BS='brushed_steel';AL='aluminum';PC='powder_coated_metal'
def ring(n,r):return [(r*cos(i*2*pi/n),r*sin(i*2*pi/n)) for i in range(n)]
def finish_assembly(key, a):
    """Exposed closures and supports on the illustrative models, without scale values."""
    B, C, R = a.box, a.cyl, a.rod

    def end_ring(tag, x, direction, z, radius, bore, depth=.09, material=BS):
        R(tag, (x,0,z), (x+direction*depth,0,z), radius, material, 'panel',
          wall=radius-bore if bore else 0)

    if key == 'pressure':
        # Unnumbered graduations make clear that this is a dial, not measured data.
        R('dial_pivot', (0,-.155,1.4), (0,-.218,1.4), .057, BS, 'control')
        R('bezel', (0,-.134,1.4), (0,-.181,1.4), .635, AL, 'panel', wall=.088)
        R('back_plate', (0,.19,1.4), (0,.22,1.4), .68, BS, 'panel')
        for i in range(25):
            angle = (-135 + i*270/24)*pi/180
            inner = .406 if i % 4 == 0 else .461
            R('dial_division_'+str(i), (inner*sin(angle),-.163,1.4+inner*cos(angle)),
              (.503*sin(angle),-.163,1.4+.503*cos(angle)), .011 if i % 4 == 0 else .007,
              'graphite', 'mark')
    elif key == 'cyclone':
        C('annular_cover',.84,2.92,3.0,BS,role='panel',wall=.537)
        a.bank('cover_stud_',ring(8,.728),3.0,3.048,.033,AL)
    elif key in ('reboiler','shell_tube','ball_mill'):
        if key == 'reboiler':
            end_ring('feed_head',1.35,1,1.1,.827,0,.075)
            end_ring('tube_head',-1.35,-1,1.1,.827,0,.075)
            a.port('heater_supply',(-1.4,0,1.12),(-1.83,0,1.12),.122)
            a.port('heater_return',(-1.4,0,.71),(-1.83,0,.71),.122)
        elif key == 'ball_mill':
            end_ring('jar_lid',1.21,1,1.15,.63,0,.065,AL)
            end_ring('jar_end',-1.04,-1,1.15,.64,0,.065,AL)
            for i,s in enumerate((-1,1)):
                B('clasp_'+str(i),(.37,.11,.23),(1.105,s*.636,1.15),PC)
            end_ring('lid_grip',1.275,1,1.15,.19,0,.10,PC)
        else:
            for suffix,s in (('in',-1),('out',1)):
                end_ring(suffix+'_channel_cover',1.45*s,s,1.15,.72,.22,.11,BS)
                end_ring(suffix+'_retaining_flange',1.425*s,s,1.15,.755,.704,.09,AL)
    elif key == 'condenser':
        C('lower_seal',.746,.27,.33,BS,role='panel')
        C('upper_seal',.746,2.65,2.71,BS,role='panel')
    elif key in ('centrifugal_pump','metering','compressor','blower'):
        # All motors share feet and ribs. Individual process heads remain separate.
        for i,x in enumerate((.39,.52,.65,.78,.91,1.04,1.17)):
            R('cooling_fin_'+str(i),(x,0,.81),(x+.035,0,.81),.485,PC,wall=.052)
        R('motor_end',(1.27,0,.81),(1.37,0,.81),.443,PC,r2=.375)
        B('terminal_box',(.42,.41,.184),(.8,0,1.303),PC,'control')
        if key in ('centrifugal_pump','blower'):
            pump=key=='centrifugal_pump'
            end_ring('rear_cover',-.28 if pump else -.31,1,.82 if pump else .89,
                     .65 if pump else .79,.14,.07)
            end_ring('suction_cover',-.94 if pump else -1.08,-1,.82 if pump else .89,
                     .65 if pump else .79,.22 if pump else .35,.058,AL)
        if key=='compressor':
            for i,s in enumerate((-1,1)):
                R('cylinder_cap_'+str(i),(-.51,s*.47,1.63),(-.51,s*.515,1.702),.24,AL,'panel')
    elif key=='check_valve':
        for i,x in enumerate((-.32,.281)):
            R('body_ring_'+str(i),(x,0,1.1),(x+.039,0,1.1),.444,BS,wall=.083)
        C('bonnet',.253,1.36,1.52,BS)
        C('bonnet_flange',.29,1.52,1.566,AL)
    elif key in ('box_furnace','vacuum_oven'):
        B('door_surround',(1.94,.05,1.62),(0,-.922,1.305),BS,'panel')
        B('window_frame',(1.11,.048,.796),(0,-.957,1.28),'rubber','panel')
        for i,z in enumerate((.762,1.805)):
            C('hinge_'+str(i),.064,z,z+.20,BS,(-.976,-.93))
        B('controller_face',(1.78,.068,.261),(0,-.921,.29),'graphite','panel')
        B('controller_window',(.86,.026,.161),(-.32,-.96,.29),'acrylic','control')
        for i,x in enumerate((.305,.513,.721)):
            R('control_key_'+str(i),(x,-.95,.29),(x,-.99,.29),.057,BS,'control')
        if key == 'vacuum_oven':
            R('vent_knob',(0,.28,2.35),(0,.28,2.48),.115,BS,'control')
    elif key=='stir_plate':
        B('deck',(2.05,1.54,.06),(0,0,.68),PC,'panel')
        B('readout',(.7,.041,.23),(-.32,-.783,.31),'graphite','control')
        R('index_mark',(.57,-.924,.32),(.63,-.924,.412),.012,'alumina','mark')
    elif key=='centrifuge':
        C('hinge_post',.093,1.235,1.42,BS,(0,.973))
        B('control_module',(1.09,.23,.44),(0,-.873,.485),BS,'control')
        B('panel_window',(.537,.028,.227),(-.16,-.997,.485),'graphite','control')
        for i,x in enumerate((.219,.388)):
            R('key_'+str(i),(x,-.98,.485),(x,-1.028,.485),.063,PC,'control')
        B('latch',(.36,.135,.206),(0,-.995,1.299),BS,'control')
    elif key=='three_electrode':
        for i,x in enumerate((-.42,0,.42)):
            C('insulator_'+str(i),.157,1.62,1.79,'ptfe',(x,0),wall=.105)
            C('wire_terminal_'+str(i),.108,2.05,2.23,'copper',(x,0),role='port')
    elif key=='h_cell':
        for i,x in enumerate((-.72,.72)):
            C('support_cap_'+str(i),.458,1.62,1.709,'ptfe',(x,0),role='panel',wall=.377)
            C('terminal_'+str(i),.101,1.917,2.05,'copper',(x,0),role='port')
    elif key=='baghouse':
        for i,x in enumerate((-.96,.96)):
            for j,y in enumerate((-.666,.666)):
                B('support_%d_%d'%(i,j),(.122,.122,.89),(x,y,.445),PC)
        B('service_panel',(1.63,.059,1.28),(0,-.78,1.73),BS,'panel')
        for i,x in enumerate((-.71,.71)):
            for j,z in enumerate((1.2,2.26)):
                R('retainer_%d_%d'%(i,j),(x,-.804,z),(x,-.854,z),.045,PC)
        for i,z in enumerate((1.56,1.89)):
            R('handle_end_'+str(i),(.505,-.80,z),(.505,-.93,z),.042,BS)
        C('handle',.046,1.533,1.917,BS,(.505,-.93))
    elif key in ('gas_liquid','scrubber','absorber','adsorb','fixed_bed','distill'):
        rad,top={'gas_liquid':(.81,2.69),'scrubber':(.82,3.44),'absorber':(.72,3.7),
                 'adsorb':(.59,3.05),'fixed_bed':(.68,3.6),'distill':(.72,4.05)}[key]
        a.shell('column_flange',rad+.092,top-.092,top-.019,BS,w=.107)
        a.shell('cover_flange',rad+.092,top-.019,top+.026,AL,w=.16)
        for i,(x,y) in enumerate(ring(8,rad+.047)):
            C('clamp_bolt_'+str(i),.029,top+.026,top+.062,BS,(x,y),role='panel')
        if key in ('gas_liquid','scrubber'):
            for j,z in enumerate((.63,1.71)):
                R('level_end_'+str(j),(0,-rad+.03,z),(0,-rad-.197,z),.075,BS)
            C('sight_tube',.06,.655,1.675,'glass',(0,-rad-.142),wall=.019)
        if key in ('absorber','distill'):
            for i,z in enumerate((.85,2.74)):
                R('inspection_neck_'+str(i),(0,-rad+.06,z),(0,-rad-.095,z),.163,BS)
                R('inspection_cover_'+str(i),(0,-rad-.095,z),(0,-rad-.158,z),.199,AL,'panel')

def build(key):
    if key not in INDEX:raise KeyError(key)
    a=Assembly();B=a.box;C=a.cyl; R=a.rod;P=a.port;S=a.shell;D=a.disk
    def column(rad=.76,top=3.7,m=ST):
        S('column_shell',rad,.33,top,m)
        if key in ('fixed_bed','bubble','distill'):
            # Keep the ends and bores attached in a cutaway, including the
            # lower reducer behind the skirt and the neck of the head.
            C('skirt',rad+.10,.05,.34,PC,role='shell',wall=.13)
            C('lower_head',.214,.105,.33,BS,r2=rad,role='shell',wall=.086)
            C('upper_head',rad,top,top+.218,m,r2=.216,role='shell',wall=.086)
            P('bottom_product',(0,0,.114),(0,0,-.192))
            P('overhead',(0,0,top+.209),(0,0,top+.559))
            return
        C('skirt',rad+.10,.05,.34,PC,wall=.13)
        P('bottom_product',(0,0,.35),(0,0,-.14));P('overhead',(0,0,top),(0,0,top+.38))
        C('upper_head',rad,top,top+.22,m,r2=.23,role='panel')
    def vessel(r=1,h=2.3,m=ST):
        S('vessel_wall',r,.18,h,m);C('bottom_head',r*.76,.03,.18,m,r2=r)
        C('removable_cover',r+.05,h,h+.11,m,role='panel')
    def crossfeed(z=1,r=1):
        P('feed',(-r,0,z),(-r-.48,0,z));P('outlet',(r,0,z+.32),(r+.48,0,z+.32))
    def jacketed_stirrer():
        # The drive is seated on the centre gland. The lid and jackets are
        # annuli so their retained halves also support the visible ports.
        S('vessel_wall',1.,.18,2.217,ST)
        C('bottom_head',.76,.03,.18,ST,r2=1.)
        S('body_flange',1.063,2.217,2.30,BS,w=.163)
        S('removable_cover',1.063,2.30,2.402,ST,w=.961)
        for i,xy in enumerate(ring(8,.978)):
            C('lid_stud_'+str(i),.040,2.40,2.45,BS,xy)
        P('charge',(.615,.106,2.35),(.615,.106,2.844),.134)
        P('discharge',(0,0,.08),(0,0,-.30))
        S('jacket',1.14,.49,1.966,BS)
        S('jacket_bottom',1.147,.426,.49,ST,w=.147)
        S('jacket_top',1.147,1.966,2.026,ST,w=.147)
        P('jacket_inlet',(-1.082,0,.704),(-1.475,0,.704),.115)
        P('jacket_outlet',(1.082,0,1.762),(1.475,0,1.762),.115)
        C('shaft_seal',.219,2.398,2.469,'graphite',wall=.124)
        C('drive_pedestal',.188,2.469,2.632,BS,wall=.094)
        C('drive_flange',.352,2.632,2.705,BS,wall=.253)
        C('motor',.316,2.705,3.142,PC)
        C('drive_cap',.327,3.142,3.224,PC,r2=.275)
        for i,xy in enumerate(ring(16,.318)):
            C('motor_rib_'+str(i),.016,2.724,3.122,PC,xy)
        a.shaft(.438,2.78)
        C('impeller_hub',.157,.524,.835,BS,role='internal',wall=.068)
        for i,(x,y) in enumerate(ring(4,1)):
            # A flat paddle meets the hub and clears the full swept radius
            # of every baffle, even when the paddle rotates past the wall.
            dims=(.503,.059,.218) if i%2==0 else (.059,.503,.218)
            B('impeller_arm_'+str(i),dims,(.396*x,.396*y,.676),BS,'internal')
            dims=(.158,.045,1.542) if i%2==0 else (.045,.158,1.542)
            B('wall_baffle_'+str(i),dims,(.834*x,.834*y,1.267),AL,'internal')
    def cylinder_x(n,x1,x2,z,r,m=BS,role='structure',wall=0,y=0):R(n,(x1,y,z),(x2,y,z),r,m,role,wall=wall)
    # Rectangular stack layers are separate editable parts.
    def stack(n=5):
        for i in range(n):B('lamella_'+str(i),(.10,1.03,1.85),((i-(n-1)/2)*.22,0,1.28),BS,'internal')
    def pipebody(z=1.1):
        cylinder_x('flow_body',-1.04,1.04,z,.37,BS,'shell',.10)
        P('inlet',(-1.04,0,z),(-1.43,0,z),.28);P('outlet',(1.04,0,z),(1.43,0,z),.28)
    def saddle():
        for i,x in enumerate((-.82,.82)):B('saddle_'+str(i),(.34,1,.52),(x,0,.30),PC)
    def blockcase(w=2,d=1.4,h=1.7):a.foot(w+.22,d+.22);a.case('enclosure',w,d,h,.08);a.display(0,h*.63,-d*.5-.05)
    if key=='stirred':
        jacketed_stirrer()
    elif key=='fixed_bed':
        column(.68,3.6)
        D('bed_support',.588,.79)
        C('retainer_screen',.588,2.94,3.01,BS,role='internal',wall=.532)
        R('thermowell',(0,0,.95),(0,0,3.327),.049,'alumina','internal')
        R('probe_support',(0,0,3.293),(-.607,0,3.293),.067,BS,'internal')
        # Stagger adjacent rows. The first rests on the support disk,
        # the others on neighbouring pellets, with a bore for the probe.
        for j in range(7):
            z=.86+j*2.08/7
            angle=(j%2)*pi/8
            centers=[(.405*cos(i*pi/4+angle),.405*sin(i*pi/4+angle)) for i in range(8)]
            a.bank('packing_layer_'+str(j)+'_',centers,z,z+2.08/7,.148,'alumina')
            a.bank('inner_bed_'+str(j)+'_',ring(4,.165),z,z+2.08/7,.078,'alumina')
        P('pressure_tap',(.65,0,2.72),(1.09,0,2.72),.08)
    elif key=='tubular':
        cylinder_x('thermal_jacket',-1.39,1.39,1.03,.52,ST,'shell',.11)
        cylinder_x('reaction_tube',-1.84,1.84,1.03,.22,'quartz','internal',.045)
        for i,x in enumerate((-1.46,1.46)):
            cylinder_x('jacket_ring_'+str(i),x-.07,x+.07,1.03,.53,BS,'shell',.31)
        saddle()
        P('reactant_inlet',(-1.84,0,1.03),(-2.2,0,1.03),.17)
        P('product_outlet',(1.84,0,1.03),(2.2,0,1.03),.17)
        P('jacket_supply',(-1.195,0,.559),(-1.195,0,.152),.123)
        P('jacket_return',(1.1,0,1.49),(1.1,0,1.83),.13)
    elif key=='bubble':
        column(.8,3.68,'glass')
        P('gas_feed',(0,0,.538),(-1.35,0,.538),.11)
        C('sparger_stem',.095,.536,.677,BS,role='internal',wall=.030)
        D('sparger_plate',.705,.67,'alumina')
        C('liquid_phase',.699,.74,2.53,'water',role='internal')
        # Schematic rising bubbles with different sizes, not measured data.
        plumes=[(-.38,-.275,5),(.015,-.490,6),(.38,-.18,5),(-.15,.14,4)]
        i=0
        for j,(x,y,n) in enumerate(plumes):
            for k in range(n):
                r=.037+.008*((3*k+j)%5)
                center=(x+.047*sin(2*i),y+.041*cos(i*3),.847+j*.025+k*1.47/(n-1))
                a.push('bubble_marker_'+str(i),'acrylic',
                       ('ellipsoid',center,(r,r,.91*r)),'internal')
                i+=1
        P('overflow',(.72,0,2.55),(1.13,0,2.55),.13)
    elif key=='electrolyzer':
        for i,y in enumerate((-.515,.515)):
            B('insulating_rail_'+str(i),(2.15,.115,.13),(0,y,1.58),'ptfe','internal')
        a.case('tank',2.3,1.35,1.65,0,'plastic');stack(6);B('positive_bus',(.15,1.26,.12),(-.55,0,1.97),'copper');B('negative_bus',(.15,1.26,.12),(.55,0,1.97),'copper');crossfeed(.45,1.15)
    elif key=='coil_reactor':
        a.foot();a.coil('coiled_reaction_path',.79,.42,2.63,4,.089,'copper');C('support_mandrel',.702,.08,2.82,'alumina');P('charge',(.79,0,.42),(1.29,0,.42),.095);P('product',(.79,0,2.63),(1.29,0,2.63),.095)
    elif key=='distill':
        column(.72,4.05);P('feed',(-.73,0,2.12),(-1.19,0,2.12))
        for i,z in enumerate((.85,1.52,2.19,2.86,3.53)):
            D('tray_'+str(i),.626,z);B('downcomer_'+str(i),(.19,.49,.49),((1 if i%2 else -1)*.45,0,z-.20),BS,'internal')
            for j in range(2):C('bubble_cap_'+str(i)+'_'+str(j),.085,z+.07,z+.14,AL,(0,(j-.5)*.36),'internal')
    elif key=='absorber':
        column(.72);P('absorbent',(.705,0,3.27),(1.16,0,3.27));P('gas_inlet',(-.72,0,.78),(-1.23,0,.78))
        for i,z in enumerate([1.,1.4,1.8,2.2,2.6]):a.bank('rings_'+str(i)+'_',ring(5,.34),z,z+.30,.16,'ceramic_adhesive',True)
        D('distributor',.62,3.08)
    elif key=='flash':
        vessel(.85,2.15);P('two_phase_feed',(-1.32,0,1.2),(-.73,0,1.2));P('vapour',(0,0,2.2),(0,0,2.68));P('liquid',(0,0,.03),(0,0,-.4));B('feed_deflector',(.14,.74,.45),(-.34,0,1.21),BS,'internal');D('demister',.72,1.89,'brushed_steel')
    elif key=='cyclone':
        S('separation_barrel',.84,1.78,2.92);C('conical_hopper',.19,.39,1.78,BS,r2=.84,role='shell',wall=.09);P('vortex_finder',(0,0,2.34),(0,0,3.30),.30);B('tangent_inlet',(1.04,.40,.38),(-.79,-.48,2.57),BS,'port');P('dust_outlet',(0,0,.39),(0,0,.04),.15)
    elif key=='membrane':
        S('pressure_housing',.63,.27,2.45);a.bank('fiber_',ring(7,.32)+[(0,0)],.47,2.28,.085,'ptfe',True);D('potted_header',.51,2.3,'ceramic_adhesive');C('bottom_end',.63,.11,.27,BS);C('upper_end',.63,2.45,2.56,BS)
        P('charge',(.32,0,2.56),(.32,0,2.96));P('discharge',(0,0,.11),(0,0,-.3));P('permeate',(.61,0,1.38),(1.06,0,1.38),.12)
    elif key=='adsorb':
        column(.59,3.05);C('sorbent_bed',.46,.68,2.57,'graphite',role='internal');D('bed_screen',.50,.59);P('sample',(.53,0,1.62),(.95,0,1.62),.08)
    elif key=='shell_tube':
        cylinder_x('shell',-1.45,1.45,1.15,.72,BS,'shell',.095);saddle()
        for i,(dy,dz) in enumerate(ring(7,.34)+[(0,0)]):cylinder_x('tube_'+str(i),-1.42,1.42,1.15+dz,.090,'copper','internal',.022,dy)
        for i,x in enumerate((-1.37,-.64,.12,.84,1.37)):cylinder_x('baffle_'+str(i),x-.038,x+.038,1.15,.55,ST,'internal',.41)
        P('tube_in',(-1.46,0,1.15),(-1.96,0,1.15),.22);P('tube_out',(1.46,0,1.15),(1.96,0,1.15),.22);P('shell_in',(-1.07,0,1.79),(-1.07,0,2.16));P('shell_out',(1.06,0,.50),(1.06,0,.17))
    elif key in ('plate_hx','flow_cell','fuel_cell'):
        count={'plate_hx':9,'flow_cell':5,'fuel_cell':7}[key];pitch=.145
        for i in range(count):
            x=(i-(count-1)/2)*pitch;mat=({'plate_hx':['brushed_steel'],'flow_cell':['acrylic','graphite','ptfe','graphite','acrylic'],'fuel_cell':['graphite','platinum','ptfe']}[key]);m=mat[i%len(mat)]
            B('layer_'+str(i),(.105,1.35,1.82),(x,0,1.2),m,'internal')
            if key=='plate_hx':B('gasket_'+str(i),(.016,1.26,1.66),(x+.067,0,1.2),'rubber','internal')
            if key=='flow_cell' and i in (1,3):
                for j in range(4):B('channel_indicator_'+str(i)+'_'+str(j),(.015,.71,.044),(x+.056,0,.80+j*.22),'electrolyte','internal')
        half=(count-1)*pitch/2+.20
        for s in (-1,1):B('endplate_'+('rear' if s<0 else 'front'),(.17,1.55,2.02),(s*half,0,1.2),PC,'panel' if s>0 else 'structure')
        for j,(y,z) in enumerate([(-.62,.37),(.62,.37),(-.62,2.02),(.62,2.02)]):R('tie_bolt_'+str(j),(-half-.16,y,z),(half+.16,y,z),.054,BS)
        for j,(y,z) in enumerate([(-.41,.64),(.41,.64),(-.41,1.76),(.41,1.76)]):P('circuit_port_'+str(j),(half,y,z),(half+.38,y,z),.113)
        if key=='fuel_cell':
            for j,s in enumerate((-1,1)):B('current_tab_'+str(j),(.10,.39,.37),(s*(half-.15),0,2.2),'copper')
    elif key=='condenser':
        S('jacket',.73,.33,2.65,'glass');a.coil('condensing_coil',.42,.50,2.47,4,.091,'copper');P('vapour_in',(.42,0,2.47),(.42,0,2.95));P('condensate',(.42,0,.50),(.42,0,-.02));crossfeed(.68,.72)
    elif key=='reboiler':
        cylinder_x('kettle_shell',-1.35,1.35,1.10,.82,ST,'shell',.09);saddle();cylinder_x('heater_bundle',-1.25,.95,.84,.38,'copper','internal',.12);P('return_vapour',(0,0,1.84),(0,0,2.35),.29);P('liquid_feed',(1.25,0,.82),(1.73,0,.82))
    elif key=='vertical_tank':
        vessel(1.05,2.49);C('conical_roof',1.09,2.59,2.88,BS,r2=.08);P('roof_vent',(0,0,2.88),(0,0,3.11),.11);P('drain',(.95,0,.26),(1.45,0,.26))
    elif key=='horizontal_tank':
        cylinder_x('storage_barrel',-1.42,1.42,1.11,.81,ST,'shell',.11);saddle()
        for j,s in enumerate((-1,1)):R('dished_head_'+str(j),(s*1.42,0,1.11),(s*1.66,0,1.11),.81,BS,'panel',r2=.28)
        P('manway',(0,0,1.89),(0,0,2.18),.26);P('delivery',(1.49,0,.74),(1.86,0,.74))
    elif key in ('centrifugal_pump','metering','compressor','blower'):
        a.foot(3.0,1.64);cylinder_x('drive_motor',.26,1.27,.81,.45,PC);cylinder_x('coupling',-.32,.32,.81,.134,BS)
        for i,x in enumerate((.44,1.09)):
            B('motor_foot_'+str(i),(.17,.79,.36),(x,0,.26),PC)
        if key=='centrifugal_pump':
            B('pump_foot',(.42,.68,.18),(-.62,0,.17),PC)
            cylinder_x('volute_housing',-.94,-.28,.82,.65,BS,'shell',.12);cylinder_x('impeller_hub',-.79,-.51,.82,.24,'copper','internal')
            for j,(y,z) in enumerate(ring(5,.39)):R('vane_'+str(j),(-.68,0,.82),(-.68,y,.82+z),.068,BS,'internal')
            P('axial_suction',(-.94,0,.82),(-1.48,0,.82),.22);P('tangent_discharge',(-.63,-.4,1.19),(-.63,-.4,1.68),.17)
        elif key=='metering':
            B('gearbox_foot',(.64,.81,.19),(-.29,0,.175),PC)
            B('gearbox',(.77,.91,1.02),(-.29,0,.78),AL);cylinder_x('metering_head',-1.06,-.66,.79,.37,'ptfe');P('suction',(-.91,0,.50),(-.91,0,.14),.11);P('delivery',(-.91,0,1.12),(-.91,0,1.52),.11);C('stroke_dial',.18,1.27,1.47,'plastic',(-.27,0))
        elif key=='compressor':
            B('compressor_foot',(.79,.89,.195),(-.51,0,.1775),PC)
            B('crankcase',(.91,1.03,.69),(-.51,0,.62),AL)
            for j,s in enumerate((-1,1)):R('compression_cylinder_'+str(j),(-.51,0,.88),(-.51,s*.47,1.63),.22,BS,'shell',wall=.06)
            P('discharge',(-.51,.47,1.6),(-.01,.47,1.6));P('intake',(-.51,-.47,1.6),(-1.02,-.47,1.6))
        else:
            B('fan_foot',(.59,.84,.125),(-.7,0,.1425),PC)
            cylinder_x('fan_hub',-.8,-.31,.89,.205,BS,'internal')
            cylinder_x('fan_housing',-1.08,-.31,.89,.79,AL,'shell',.11)
            for j,(y,z) in enumerate(ring(9,.53)):R('fan_blade_'+str(j),(-.73,y*.35,.89+z*.35),(-.68,y,.89+z),.08,AL,'internal')
            B('rectangular_outlet',(.62,.74,.51),(-.69,-.57,1.47),PC,'port');P('air_inlet',(-1.08,0,.89),(-1.41,0,.89),.35)
    elif key=='static_mixer':
        pipebody();a.coil('helical_insert',.21,.25,1.88,3,.085,'ptfe');# helical insert is re-oriented into the pipe
        nm,mt,(kind,pts,r),role=a.parts[-1];a.parts[-1]=(nm,mt,(kind,[(z-1.08,y,1.1+x) for x,y,z in pts],r),role)
    elif key=='filter':
        vessel(.64,1.89);S('pleated_cartridge',.34,.37,1.72,'ptfe',w=.07);crossfeed(1.53,.64);P('blowdown',(0,0,.07),(0,0,-.26),.10)
    elif key in ('hand_valve','control_valve','check_valve'):
        pipebody()
        if key=='hand_valve':
            C('bonnet',.27,1.28,1.67,BS,r2=.16);C('stem',.075,1.61,2.17,BS);S('handwheel',.49,2.12,2.20,PC,w=.08)
            for i,(x,y) in enumerate(ring(3,.42)):R('spoke_'+str(i),(0,0,2.16),(x,y,2.16),.045,PC)
        elif key=='control_valve':
            C('control_stem',.075,1.21,2.1,BS);C('diaphragm_can',.48,2.02,2.29,PC,r2=.36);a.bank('yoke_',[(.21,0),(-.21,0)],1.39,2.1,.055);P('air_signal',(.42,0,2.13),(.71,0,2.13),.065)
        else:R('hinge_pin',(0,-.28,1.32),(0,.28,1.32),.063,BS,'internal');R('swing_disc',(-.08,0,.98),(.03,0,1.06),.27,'copper','internal')
    elif key=='rotameter':
        C('tapered_flow_tube',.26,.29,2.58,'glass',r2=.43,role='shell',wall=.055);C('float',.16,1.04,1.31,BS,r2=.27,role='internal')
        for j,z in enumerate((.34,2.60)):C('end_block_'+str(j),.46,z-.09,z+.09,PC);P('axial_port_'+str(j),(0,0,z),(0,0,z+(-.37 if j==0 else .37)),.12)
        for i in range(11):
            z=.56+.18*i
            radius=.26+.17*(z-.29)/2.29
            B('scale_'+str(i),(.135 if i%2==0 else .076,.016,.018),(0,-radius,z),'graphite','mark')
    elif key=='pressure':
        R('gauge_case',(0,-.14,1.40),(0,.19,1.40),.68,BS,'shell',wall=.091);R('dial_face',(0,-.16,1.4),(0,-.13,1.4),.58,'alumina');R('pointer',(0,-.19,1.40),(.31,-.19,1.72),.023,'graphite');P('process_connection',(0,0,.76),(0,0,.24),.14)
    elif key=='temperature':
        C('sensor_sheath',.079,.08,2.02,BS);C('union',.21,1.91,2.16,BS);B('terminal_head',(.64,.46,.49),(0,0,2.40),PC);P('cable_gland',(.31,0,2.41),(.66,0,2.41),.088)
    elif key=='mass_flow':
        B('flow_block',(1.75,.72,.47),(0,0,.43),BS)
        B('electronic_head',(1.07,.62,1.05),(0,0,1.20),PC)
        B('mounting_pad',(1.15,.66,.08),(0,0,.68),'graphite')
        B('head_cover',(1.075,.625,.058),(0,0,1.73),'plastic')
        B('signal_socket',(.42,.28,.16),(0,0,1.825),'graphite','port')
        B('display_bezel',(.82,.037,.38),(0,-.317,1.36),'rubber','control')
        B('display_glass',(.71,.023,.28),(0,-.341,1.36),'plastic','control')
        for i,x in enumerate((-.21,0,.21)):
            R('key_'+str(i),(x,-.30,.98),(x,-.337,.98),.053,AL,'control')
        for i,(name,s) in enumerate((('feed',-1),('outlet',1))):
            P(name,(s*.87,0,.43),(s*1.43,0,.43),.132)
            R('union_'+str(i),(s*.875,0,.43),(s*1.035,0,.43),.193,ST,wall=.09)
            for j,y in enumerate((-.225,.225)):
                C('mounting_bolt_'+str(i)+'_'+str(j),.062,.655,.701,ST,(s*.704,y))
    elif key=='gas_bottle':
        S('cylinder_body',.55,.18,2.52);C('shoulder',.55,2.52,2.82,BS,r2=.19);C('valve_body',.16,2.82,3.12,'copper');C('wheel_hub',.10,3.12,3.22,BS)
        for i,(x,y) in enumerate(ring(3,.22)):R('wheel_spoke_'+str(i),(0,0,3.185),(x,y,3.185),.032,PC)
        S('valve_wheel',.27,3.14,3.23,PC,w=.065);P('gas_out',(.13,0,3.0),(.40,0,3.0),.086)
    elif key=='sample_bottle':
        S('bottle_body',.60,.09,1.55,'glass',w=.055);C('shoulder',.60,1.55,1.84,'glass',r2=.28,role='shell',wall=.05);S('mouth',.28,1.84,2.08,'glass',w=.05);C('screw_cap',.32,2.01,2.19,'plastic',role='panel');D('base_disk',.60,.04,'glass')
    elif key=='thermostat':
        a.case('bath',2.28,1.43,1.33);B('fluid_surface',(1.88,1.02,.06),(0,0,1.09),'water','internal');B('bath_mount',(.92,.96,.08),(.62,.21,1.37),BS);B('circulator_head',(.78,.72,.67),(.59,.15,1.62),PC);C('immersion_probe',.10,.45,1.57,BS,(.56,.13),'internal');P('return_line',(.94,.13,1.6),(1.37,.13,1.6),.09)
    elif key=='analyzer':
        blockcase();P('sample_in',(-1,0,.49),(-1.58,0,.49),.10);P('sample_out',(1,0,.50),(1.58,0,.50),.10);B('optical_bench',(1.13,.47,.23),(0,0,.47),'aluminum','internal')
        for x in (-.43,.43):C('bench_foot_'+('l' if x<0 else 'r'),.076,.171,.355,BS,(x,0),'internal')
        for i,(s,z) in enumerate(((-1,.49),(1,.50))):
            R('sample_fitting_'+str(i),(s*.985,0,z),(s*1.105,0,z),.145,BS,wall=.067)
        for i,x in enumerate((-.30,-.10,.10,.30)):
            R('softkey_'+str(i),(x,-.69,.685),(x,-.748,.685),.051,AL,'control')
        for i in range(6):
            B('vent_'+str(i),(.018,.68,.028),(.999,0,.87+i*.092),'graphite','mark')
        R('selector',( .70,-.69,.975),(.70,-.83,.975),.143,BS,'control')
        R('selector_cap',(.70,-.83,.975),(.70,-.84,.975),.115,'rubber','control')
    elif key=='daq':
        blockcase(2.5,1.30,.93)
        for i in range(6):R('input_'+str(i),((i-2.5)*.32,-.56,.247),((i-2.5)*.32,-.74,.247),.084,'copper','port',wall=.038)
        a.bank('board_post_',[(x,y) for x in (-.7,.7) for y in (-.36,.36)],.14045,.3375,.039,BS)
        B('logic_board',(1.58,.86,.065),(0,0,.37),'plastic','internal')
    elif key in ('box_furnace','vacuum_oven'):
        a.case('insulated_case',2.40,1.80,2.24);B('lining',(1.98,.12,1.80),(0,.723,1.19),'refractory_brick' if key=='box_furnace' else BS,'internal');B('view_window',(1.02,.10,.71),(0,-.94,1.28),'frosted_glass','panel');B('handle',(.13,.18,.55),(.84,-1.00,1.21),'rubber','control')
        if key=='box_furnace':
            for x in (-.79,.79):B('heater_support_'+('l' if x<0 else 'r'),(.12,.32,1.42),(x,.505,1.09),'alumina','internal')
            for i in range(4):R('heater_bar_'+str(i),(-.82,.38,.55+i*.35),(.82,.38,.55+i*.35),.045,'tungsten','internal')
        else:a.plates('sample_shelf_',3,1.70,1.34,.60,1.68);P('vacuum_port',(1.18,0,1.74),(1.58,0,1.74),.12)
    elif key=='tube_furnace':
        a.foot(3.6,1.95);saddle();cylinder_x('outer_cladding',-1.26,1.26,1.14,.88,PC,'shell',.095);cylinder_x('insulating_sleeve',-1.22,1.22,1.14,.77,'insulation_wool','shell',.26);cylinder_x('refractory_liner',-1.21,1.21,1.14,.50,'refractory_brick','shell',.12)
        cylinder_x('working_tube',-1.84,1.84,1.14,.32,'quartz','internal',.07)
        for i,x in enumerate((-1.02,-.63,-.24,.15,.54,.93)):cylinder_x('heater_turn_'+str(i),x,x+.07,1.14,.535,'tungsten','shell',.044)
        P('gas_in',(-1.84,0,1.14),(-2.16,0,1.14),.22);P('gas_out',(1.84,0,1.14),(2.16,0,1.14),.22)
        for i,s in enumerate((-1,1)):
            R('tube_coupling_'+str(i),(s*1.72,0,1.14),(s*1.89,0,1.14),.354,BS,wall=.135)
            R('outer_band_'+str(i),(s*1.183,0,1.14),(s*1.258,0,1.14),.907,ST,'shell',wall=.038)
    elif key=='well_furnace':
        C('pedestal',1.09,.04,.29,PC)
        S('outer_casing',1.06,.29,2.54,PC,w=.12)
        C('base_insulation',.946,.29,.464,'insulation_wool')
        S('thermal_insulation',.94,.464,2.54,'insulation_wool',w=.255)
        S('hot_face_liner',.685,.525,2.48,'refractory_brick',w=.165)
        D('chamber_floor',.689,.464,'alumina')
        for i,z in enumerate((.70,1.03,1.36,1.69,2.02,2.35)):
            S('heater_loop_'+str(i),.542,z,z+.073,'tungsten',w=.049)
        S('lid_seat',1.069,2.54,2.64,BS,w=.186)
        S('removable_lid',1.09,2.64,2.79,'alumina',w=.998)
        C('lid_bushing',.145,2.782,2.826,BS,(.78,0),wall=.067)
        P('probe_entry',(.78,0,2.804),(.78,0,3.062),.11)
    elif key in ('graphite_cup','alumina_cup'):
        m='graphite' if key=='graphite_cup' else 'alumina';base=.62 if key=='graphite_cup' else .43
        C('tapered_wall',base,.15,1.66 if key=='graphite_cup' else 1.72,m,r2=.87,role='shell',wall=.13)
        C('solid_floor',base,.04,.17,m)
        if key=='graphite_cup':
            a.push('rim',m,('pour_rim',1.66,1.78,.90,.16),'shell')
            S('foot_ring',.58,.01,.09,m,w=.12)
        else:
            S('rim',.90,1.66,1.78,m,w=.16)
            B('rest',(.92,.92,.08),(0,0,0),'boron_nitride')
    elif key=='conductivity':
        a.foot();S('cell_vessel',.92,.12,1.82,'alumina',w=.11);D('vessel_floor',.91,.09,'alumina');C('schematic_electrolyte',.78,.18,1.05,'electrolyte',role='internal')
        # Generic parallel electrodes, intentionally not a reconstruction of any experiment.
        B('support_bridge',(2.14,.35,.13),(0,0,2.23),'boron_nitride')
        S('insulating_lip',.953,1.75,1.836,'alumina',w=.147)
        S('lower_jacket',.956,.12,.32,'graphite',w=.050)
        for i,x in enumerate((-.995,.995)):
            C('standoff_'+str(i),.078,.08,2.165,BS,(x,0))
            C('mount_'+str(i),.133,.074,.181,ST,(x,0))
            C('retainer_'+str(i),.070,2.295,2.372,ST,(x,0))
        for i,x in enumerate((-.36,.36)):
            C('compression_seal_'+str(i),.189,2.299,2.359,'graphite',(x,0),wall=.084)
            C('terminal_'+str(i),.121,2.405,2.555,BS,(x,0),wall=.039)
            C('electrode_'+str(i),.084,.51,2.68,'platinum',(x,0),'internal')
            C('feedthrough_'+str(i),.147,1.77,2.17,'alumina',(x,0),wall=.053)
            C('sleeve_collar_'+str(i),.175,2.084,2.164,'alumina',(x,0),wall=.078)
            P('lead_'+str(i),(x,0,2.63),(x,.46,2.82),.068,'copper')
    elif key=='three_electrode':
        vessel(.83,1.51,'glass')
        for i,(x,m) in enumerate([(-.42,'graphite'),(0,'platinum'),(.42,'quartz')]):C('electrode_'+str(i),.10,.32,2.13,m,(x,0),'internal')
        P('purge',(.83,0,.46),(1.19,0,.46),.09)
    elif key=='h_cell':
        for i,x in enumerate((-.72,.72)):S('half_cell_'+str(i),.44,.20,1.62,'glass',(x,0),.065);D('cup_floor_'+str(i),.44,.14,'glass',(x,0));C('electrode_'+str(i),.079,.50,1.96,'graphite' if i==0 else 'platinum',(x,0),'internal')
        cylinder_x('ion_bridge',-.32,.32,.80,.17,'glass','structure',.043);cylinder_x('junction_membrane',-.043,.043,.80,.139,'ptfe','internal')
    elif key=='rde':
        a.foot();C('stand',.085,.08,3.27,BS,(.85,0));B('clamp',(1.22,.35,.19),(.42,0,2.91),PC);C('spindle_motor',.31,2.48,3.07,PC);a.shaft(.72,2.48);D('rotating_disk',.23,.65,'platinum');S('cell',.68,.13,1.44,'glass');C('cell_floor',.68,.08,.13,'glass')
    elif key=='potentiostat':
        blockcase(2.44,1.41,1.41)
        for j,x in enumerate((-.56,0,.56)):R('electrode_socket_'+str(j),(x,-.66,.40),(x,-.83,.40),.09,['graphite','copper','aluminum'][j],'port',wall=.039)
        a.bank('board_post_',[(x,y) for x in (-.76,.76) for y in (-.35,.35)],.17165,.45,.039,BS)
        B('interface_board',(1.72,.9,.08),(0,0,.49),'plastic','internal')
    elif key=='ball_mill':
        a.foot(3,1.85);saddle();cylinder_x('mill_jar',-1.04,1.04,1.15,.64,ST,'shell',.11);cylinder_x('drive_belt',1.04,1.21,1.15,.67,'rubber','structure',.10)
        for i,(y,z) in enumerate(ring(5,.27)):cylinder_x('grinding_media_'+str(i),-.55+i*.24,-.39+i*.24,.98+z,.12,'alumina','internal',y=y)
    elif key=='centrifuge':
        a.foot();C('bearing_base',.99,.08,.14,PC);C('central_spindle',.14,.14,.47,BS,role='internal');S('rotor_guard',.99,.14,1.33,PC);C('rotor',.62,.47,1.05,AL,r2=.83,role='internal')
        for i,(x,y) in enumerate(ring(6,.59)):R('sample_tube_'+str(i),(x*.72,y*.72,.56),(x,y,1.20),.10,'plastic','internal',wall=.025)
        C('safety_lid',1.03,1.33,1.48,'acrylic',role='panel')
    elif key=='ultrasonic':
        a.case('cleaning_bath',2.28,1.50,1.32,0,BS);B('perforated_basket',(1.85,1.15,.10),(0,0,.56),AL,'internal')
        for x in (-.84,.84):B('basket_foot_'+('l' if x<0 else 'r'),(.08,.84,.4125),(x,0,.30375),BS,'internal')
        for i,x in enumerate((-.66,0,.66)):C('transducer_'+str(i),.18,.0975,.39,'alumina',(x,0),'internal')
        a.display(0,.66,-.80);P('drain',(1.12,0,.26),(1.53,0,.26),.085)
    elif key=='stir_plate':
        a.case('base_unit',2.05,1.54,.65);C('ceramic_top',.78,.71,.82,'alumina');R('stir_bar',(-.29,0,.89),(.29,0,.89),.072,'ptfe','internal');R('speed_knob',(.57,-.73,.32),(.57,-.92,.32),.15,'plastic','control');C('spindle',.075,.04225,.365,BS,role='internal');B('motor_magnet',(.79,.18,.13),(0,0,.43),'graphite','internal')
    elif key=='hydrothermal':
        vessel(.73,1.88);S('liner',.59,.25,1.71,'ptfe');C('compression_cap',.81,1.99,2.31,BS,role='panel')
        for i,(x,y) in enumerate(ring(4,.63)):C('cap_bolt_'+str(i),.085,2.22,2.4,ST,(x,y))
    elif key=='vacuum_filter':
        C('receiving_flask',.65,.12,1.12,'glass',r2=.31,role='shell',wall=.06);P('vacuum_arm',(.40,0,.91),(.88,0,1.18),.115,'glass');S('funnel_stem',.16,1.08,1.56,'alumina',w=.045);C('funnel_cone',.16,1.46,1.88,'alumina',r2=.68,role='shell',wall=.06);S('funnel_cup',.68,1.87,2.39,'alumina');D('filter_disc',.56,1.94,'ptfe')
    elif key=='battery':
        a.case('module_case',2.48,1.54,1.50);B('cell_carrier',(2.21,1.26,.0925),(0,0,.14375),'plastic','internal');a.bank('cell_',[(x,y) for x in (-.82,-.27,.27,.82) for y in (-.28,.28)],.19,1.40,.23,'brushed_steel')
        for j,s in enumerate((-1,1)):B('busbar_'+str(j),(1.95,.17,.06),(0,s*.28,1.43),'copper','internal');C('terminal_'+str(j),.12,1.43,1.74,'copper',(s*.79,s*.28),'port')
    elif key=='hydrogen':
        cylinder_x('cylinder_liner',-1.49,1.49,.91,.55,AL,'shell',.076);saddle()
        for i,s in enumerate((-1,1)):R('end_dome_'+str(i),(s*1.49,0,.91),(s*1.80,0,.91),.55,BS,'structure',r2=.12)
        for i,x in enumerate((-.88,.88)):cylinder_x('retaining_band_'+str(i),x-.07,x+.07,.91,.60,'rubber','structure',.059)
        P('service_valve',(1.76,0,.91),(2.09,0,.91),.136)
    elif key=='gas_liquid':
        column(.81,2.69);P('wet_gas',(-.81,0,1.41),(-1.36,0,1.41));D('mist_pad',.70,2.20,'brushed_steel');B('inlet_vane',(.14,.95,.58),(-.29,0,1.38),AL,'internal');P('level_gauge',(.81,0,.57),(1.13,0,.57),.09)
    elif key=='scrubber':
        column(.82,3.44,'plastic');P('dirty_gas',(-.79,0,.77),(-1.30,0,.77));P('wash_feed',(.79,0,2.88),(1.22,0,2.88))
        for i,z in enumerate((1.58,2.28,2.83)):R('spray_header_'+str(i),(-.55,0,z),(.55,0,z),.07,'ptfe','internal')
        D('mist_eliminator',.7,3.14,'ptfe')
    elif key=='baghouse':
        a.case('filter_housing',2.12,1.53,1.74,.89,PC);C('dust_hopper',.20,.20,.92,BS,r2=.80,role='shell',wall=.07);a.bank('filter_bag_',[(x,y) for x in (-.56,0,.56) for y in (-.29,.29)],1.05,2.39,.18,'insulation_wool',True)
        B('tube_sheet',(1.92,1.3,.1),(0,0,2.4),BS,'internal');P('clean_air',(1.05,0,2.45),(1.47,0,2.45));P('dirty_air',(-1.05,0,1.31),(-1.48,0,1.31))
    else:raise NotImplementedError(key)
    if key in ('analyzer','daq','potentiostat','box_furnace','vacuum_oven','baghouse'):
        front=next(geom for name,_,geom,_ in a.parts if name.endswith('_front'))
        _,(x,y,z),(w,t,h)=front
        B('top_cover',(w,2*abs(y)+t,t),(0,0,z+(h+t)/2),PC,'panel')
    if key=='gas_bottle':C('base_cap',.55,.09,.20,BS)
    if key in ('static_mixer','check_valve'):C('service_boss',.14,1.39,1.60,BS,role='control')
    finish_assembly(key,a)
    return a
