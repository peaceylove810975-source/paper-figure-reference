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
def build(key):
    if key not in INDEX:raise KeyError(key)
    a=Assembly();B=a.box;C=a.cyl; R=a.rod;P=a.port;S=a.shell;D=a.disk
    def column(rad=.76,top=3.7,m=ST):
        S('column_shell',rad,.33,top,m);C('skirt',rad+.10,.05,.34,PC,wall=.13)
        P('bottom_product',(0,0,.35),(0,0,-.14));P('overhead',(0,0,top),(0,0,top+.38))
        C('upper_head',rad,top,top+.22,m,r2=.23,role='panel')
    def vessel(r=1,h=2.3,m=ST):
        S('vessel_wall',r,.18,h,m);C('bottom_head',r*.76,.03,.18,m,r2=r)
        C('removable_cover',r+.05,h,h+.11,m,role='panel')
    def crossfeed(z=1,r=1):
        P('feed',(-r,0,z),(-r-.48,0,z));P('outlet',(r,0,z+.32),(r+.48,0,z+.32))
    def rxports(h):P('charge',(0.55,0,h),(.55,0,h+.5));P('discharge',(0,0,.08),(0,0,-.30))
    def cylinder_x(n,x1,x2,z,r,m=BS,role='structure',wall=0,y=0):R(n,(x1,y,z),(x2,y,z),r,m,role,wall=wall)
    def paddles(z,r=.65):
        for i in range(4):
            x,y=ring(4,r)[i];R('impeller_arm_'+str(i),(0,0,z),(x,y,z+.12),.095,BS,'internal')
    def stack(n=5):
        for i in range(n):B('lamella_'+str(i),(.10,1.4,1.85),((i-(n-1)/2)*.22,0,1.28),BS,'internal')
    def pipebody(z=1.1):
        cylinder_x('flow_body',-1.04,1.04,z,.37,BS,'shell',.10)
        P('inlet',(-1.04,0,z),(-1.43,0,z),.28);P('outlet',(1.04,0,z),(1.43,0,z),.28)
    def saddle():
        for i,x in enumerate((-.82,.82)):B('saddle_'+str(i),(.34,1,.52),(x,0,.30),PC)
    def blockcase(w=2,d=1.4,h=1.7):a.foot(w+.22,d+.22);a.case('enclosure',w,d,h,.08);a.display(0,h*.63,-d*.5-.05)
    if key=='stirred':
        vessel();rxports(2.3);S('jacket',1.14,.43,2.03,'brushed_steel');a.shaft(.36,2.88);C('motor',.36,2.66,3.18,PC);paddles(.61)
        for i,(x,y) in enumerate(ring(4,.84)):B('wall_baffle_'+str(i),(.11,.17,1.35),(x,y,1.25),AL,'internal')
    elif key=='fixed_bed':
        column(.68,3.6);D('bed_support',.57,.79);D('retainer_screen',.59,2.94);R('thermowell',(0,0,.95),(0,0,3.81),.049,'alumina','internal')
        for j,z in enumerate((1.,1.38,1.76,2.14,2.52)):a.bank('packing_layer_'+str(j)+'_',ring(6,.36),z,z+.30,.13,'alumina')
        P('pressure_tap',(.65,0,2.72),(1.09,0,2.72),.08)
    elif key=='tubular':
        cylinder_x('thermal_jacket',-1.52,1.52,1.03,.52,ST,'shell',.11);cylinder_x('reaction_tube',-1.84,1.84,1.03,.22,'quartz','internal',.045)
        for i,x in enumerate((-1.46,1.46)):cylinder_x('jacket_ring_'+str(i),x-.07,x+.07,1.03,.53,BS,'shell',.27)
        saddle();P('reactant_inlet',(-1.84,0,1.03),(-2.2,0,1.03),.17);P('product_outlet',(1.84,0,1.03),(2.2,0,1.03),.17);P('jacket_return',(1.1,0,1.49),(1.1,0,1.83),.13)
    elif key=='bubble':
        column(.8,3.68,'glass');P('gas_feed',(-1.35,0,.62),(0,0,.62),.13);D('sparger_plate',.68,.67,'alumina');C('liquid_phase',.69,.76,2.53,'water',role='internal')
        for i,(x,y) in enumerate(ring(8,.49)):C('bubble_marker_'+str(i),.06,.87+(i%4)*.48,1.+(i%4)*.48,'acrylic',(x,y),'internal')
        P('overflow',(.72,0,2.55),(1.13,0,2.55),.13)
    elif key=='electrolyzer':
        a.case('tank',2.3,1.35,1.65,0,'plastic');stack(6);B('positive_bus',(.15,1.52,.12),(-.51,0,1.97),'copper');B('negative_bus',(.15,1.52,.12),(.52,0,1.97),'copper');crossfeed(.45,1.15)
    elif key=='coil_reactor':
        a.foot();a.coil('coiled_reaction_path',.79,.42,2.63,4,.089,'copper');C('support_mandrel',.52,.25,2.82,'alumina');P('charge',(.79,0,.42),(1.29,0,.42),.095);P('product',(.79,0,2.63),(1.29,0,2.63),.095)
    elif key=='distill':
        column(.72,4.05);P('feed',(-.73,0,2.12),(-1.19,0,2.12))
        for i,z in enumerate((.85,1.52,2.19,2.86,3.53)):
            D('tray_'+str(i),.61,z);B('downcomer_'+str(i),(.19,.49,.49),((1 if i%2 else -1)*.45,0,z-.20),BS,'internal')
            for j in range(2):C('bubble_cap_'+str(i)+'_'+str(j),.085,z+.07,z+.14,AL,(0,(j-.5)*.36),'internal')
    elif key=='absorber':
        column(.72);P('absorbent',(.76,0,3.27),(1.16,0,3.27));P('gas_inlet',(-.72,0,.78),(-1.23,0,.78))
        for i,z in enumerate([1.,1.4,1.8,2.2,2.6]):a.bank('rings_'+str(i)+'_',ring(5,.34),z,z+.30,.16,'ceramic_adhesive',True)
        D('distributor',.62,3.08)
    elif key=='flash':
        vessel(.85,2.15);P('two_phase_feed',(-1.32,0,1.2),(-.73,0,1.2));P('vapour',(0,0,2.2),(0,0,2.68));P('liquid',(0,0,.03),(0,0,-.4));B('feed_deflector',(.14,.74,.45),(-.34,0,1.21),BS,'internal');D('demister',.72,1.89,'brushed_steel')
    elif key=='cyclone':
        S('separation_barrel',.84,1.78,2.92);C('conical_hopper',.19,.39,1.78,BS,r2=.84,role='shell',wall=.09);P('vortex_finder',(0,0,2.34),(0,0,3.30),.30);B('tangent_inlet',(1.04,.40,.38),(-.79,-.48,2.57),BS,'port');P('dust_outlet',(0,0,.39),(0,0,.04),.15)
    elif key=='membrane':
        S('pressure_housing',.63,.27,2.45);a.bank('fiber_',ring(7,.32)+[(0,0)],.47,2.28,.085,'ptfe',True);D('potted_header',.51,2.3,'ceramic_adhesive');rxports(2.45);P('permeate',(.61,0,1.38),(1.06,0,1.38),.12)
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
        a.foot(3.0,1.64);cylinder_x('drive_motor',.26,1.27,.81,.45,PC);cylinder_x('coupling',-.31,.32,.81,.134,BS)
        if key=='centrifugal_pump':
            cylinder_x('volute_housing',-.94,-.28,.82,.65,BS,'shell',.12);cylinder_x('impeller_hub',-.79,-.51,.82,.24,'copper','internal')
            for j,(y,z) in enumerate(ring(5,.39)):R('vane_'+str(j),(-.68,0,.82),(-.68,y,.82+z),.068,BS,'internal')
            P('axial_suction',(-.94,0,.82),(-1.48,0,.82),.22);P('tangent_discharge',(-.63,-.4,1.19),(-.63,-.4,1.68),.17)
        elif key=='metering':
            B('gearbox',(.77,.91,1.02),(-.29,0,.78),AL);cylinder_x('metering_head',-1.06,-.66,.79,.37,'ptfe');P('suction',(-.91,0,.50),(-.91,0,.14),.11);P('delivery',(-.91,0,1.12),(-.91,0,1.52),.11);C('stroke_dial',.18,1.27,1.47,'plastic',(-.27,0))
        elif key=='compressor':
            B('crankcase',(.91,1.03,.69),(-.51,0,.62),AL)
            for j,s in enumerate((-1,1)):R('compression_cylinder_'+str(j),(-.51,0,.88),(-.51,s*.47,1.63),.22,BS,'shell',wall=.06)
            P('discharge',(-.51,.47,1.6),(-.01,.47,1.6));P('intake',(-.51,-.47,1.6),(-1.02,-.47,1.6))
        else:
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
        for i in range(7):B('scale_'+str(i),(.13,.031,.025),(.14,-.29,.67+.22*i),'graphite','mark')
    elif key=='pressure':
        R('gauge_case',(0,-.14,1.40),(0,.19,1.40),.68,BS,'shell',wall=.091);R('dial_face',(0,-.16,1.4),(0,-.13,1.4),.58,'alumina');R('pointer',(0,-.19,1.40),(.31,-.19,1.72),.023,'graphite');P('process_connection',(0,0,.76),(0,0,.24),.14)
    elif key=='temperature':
        C('sensor_sheath',.079,.08,2.02,BS);C('union',.21,1.91,2.16,BS);B('terminal_head',(.64,.46,.49),(0,0,2.40),PC);P('cable_gland',(.31,0,2.41),(.66,0,2.41),.088)
    elif key=='mass_flow':
        B('flow_block',(1.75,.69,.41),(0,0,.43),BS);B('electronic_head',(1.03,.61,1.12),(0,0,1.16),PC);crossfeed(.41,.88);B('signal_socket',(.42,.28,.16),(0,0,1.78),'plastic','port')
    elif key=='gas_bottle':
        S('cylinder_body',.55,.18,2.52);C('shoulder',.55,2.52,2.82,BS,r2=.19);C('valve_body',.16,2.82,3.12,'copper');S('valve_wheel',.27,3.14,3.23,PC,w=.065);P('gas_out',(.13,0,3.0),(.40,0,3.0),.086)
    elif key=='sample_bottle':
        S('bottle_body',.60,.09,1.55,'glass',w=.055);C('shoulder',.60,1.55,1.84,'glass',r2=.28,role='shell',wall=.05);S('mouth',.28,1.84,2.08,'glass',w=.05);C('screw_cap',.32,2.01,2.19,'plastic',role='panel');D('base_disk',.60,.04,'glass')
    elif key=='thermostat':
        a.case('bath',2.28,1.43,1.33);B('fluid_surface',(1.88,1.02,.06),(0,0,1.09),'water','internal');B('circulator_head',(.78,.72,.67),(.59,.15,1.62),PC);C('immersion_probe',.10,.45,1.57,BS,(.56,.13),'internal');P('return_line',(.94,.13,1.6),(1.37,.13,1.6),.09)
    elif key=='analyzer':
        blockcase();P('sample_in',(-1,0,.49),(-1.36,0,.49),.10);P('sample_out',(1,0,.50),(1.36,0,.50),.10);B('optical_bench',(1.13,.47,.23),(0,0,.47),'aluminum','internal')
    elif key=='daq':
        blockcase(2.5,1.30,.93)
        for i in range(6):R('input_'+str(i),((i-2.5)*.32,-.56,.30),((i-2.5)*.32,-.74,.30),.084,'copper','port',wall=.038)
        B('logic_board',(1.58,.86,.065),(0,0,.37),'plastic','internal')
    elif key in ('box_furnace','vacuum_oven'):
        a.case('insulated_case',2.40,1.80,2.24);B('lining',(1.98,.12,1.80),(0,.71,1.19),'refractory_brick' if key=='box_furnace' else BS,'internal');B('view_window',(1.02,.10,.71),(0,-.94,1.28),'frosted_glass','panel');B('handle',(.13,.18,.55),(.84,-1.00,1.21),'rubber','control')
        if key=='box_furnace':
            for i in range(4):R('heater_bar_'+str(i),(-.82,.38,.55+i*.35),(.82,.38,.55+i*.35),.045,'tungsten','internal')
        else:a.plates('sample_shelf_',3,1.70,1.29,.60,1.68);P('vacuum_port',(1.18,0,1.74),(1.58,0,1.74),.12)
    elif key=='tube_furnace':
        a.foot(3.6,1.95);saddle();cylinder_x('outer_cladding',-1.26,1.26,1.14,.88,PC,'shell',.095);cylinder_x('insulating_sleeve',-1.22,1.22,1.14,.77,'insulation_wool','shell',.26);cylinder_x('refractory_liner',-1.21,1.21,1.14,.50,'refractory_brick','shell',.12)
        cylinder_x('working_tube',-1.84,1.84,1.14,.32,'quartz','internal',.07)
        for i,x in enumerate((-1.02,-.63,-.24,.15,.54,.93)):cylinder_x('heater_turn_'+str(i),x,x+.07,1.14,.535,'tungsten','shell',.044)
        P('gas_in',(-1.84,0,1.14),(-2.16,0,1.14),.22);P('gas_out',(1.84,0,1.14),(2.16,0,1.14),.22)
    elif key=='well_furnace':
        C('pedestal',1.09,.04,.29,PC);S('outer_casing',1.06,.29,2.64,PC,w=.12);S('thermal_insulation',.92,.36,2.54,'insulation_wool',w=.23);S('hot_face_liner',.68,.51,2.48,'refractory_brick',w=.16);D('chamber_floor',.56,.47,'alumina')
        for i,z in enumerate((.70,1.03,1.36,1.69,2.02,2.35)):S('heater_loop_'+str(i),.58,z,z+.073,'tungsten',w=.045)
        C('removable_lid',1.09,2.65,2.79,'alumina',role='panel');P('probe_entry',(.78,0,2.76),(.78,0,3.03),.11)
    elif key in ('graphite_cup','alumina_cup'):
        m='graphite' if key=='graphite_cup' else 'alumina';base=.62 if key=='graphite_cup' else .43
        C('tapered_wall',base,.15,1.72,m,r2=.87,role='shell',wall=.13);C('solid_floor',base,.04,.17,m);S('rim',.90,1.66,1.78,m,w=.16)
        if key=='graphite_cup':S('foot_ring',.58,.01,.09,m,w=.12);P('pouring_lip',(.79,0,1.68),(1.02,0,1.76),.15,m)
        else:B('rest',(.92,.92,.08),(0,0,0),'boron_nitride')
    elif key=='conductivity':
        a.foot();S('cell_vessel',.92,.12,1.82,'alumina',w=.11);D('vessel_floor',.91,.09,'alumina');C('schematic_electrolyte',.78,.18,1.05,'electrolyte',role='internal')
        # Generic parallel electrodes, intentionally not a reconstruction of any experiment.
        B('support_bridge',(2.14,.35,.13),(0,0,2.23),'boron_nitride')
        for i,x in enumerate((-.36,.36)):
            C('electrode_'+str(i),.084,.51,2.68,'platinum',(x,0),'internal');S('feedthrough_'+str(i),.15,1.79,2.28,'alumina',(x,0),.045);P('lead_'+str(i),(x,0,2.63),(x,.46,2.82),.068,'copper')
    elif key=='three_electrode':
        vessel(.83,1.51,'glass')
        for i,(x,m) in enumerate([(-.42,'graphite'),(0,'platinum'),(.42,'quartz')]):C('electrode_'+str(i),.10,.32,2.13,m,(x,0),'internal')
        P('purge',(.83,0,.46),(1.19,0,.46),.09)
    elif key=='h_cell':
        for i,x in enumerate((-.72,.72)):S('half_cell_'+str(i),.44,.20,1.62,'glass',(x,0),.065);D('cup_floor_'+str(i),.44,.14,'glass',(x,0));C('electrode_'+str(i),.079,.50,1.96,'graphite' if i==0 else 'platinum',(x,0),'internal')
        cylinder_x('ion_bridge',-.32,.32,.80,.17,'glass','structure',.043);cylinder_x('junction_membrane',-.043,.043,.80,.139,'ptfe','internal')
    elif key=='rde':
        a.foot();C('stand',.085,.1,3.27,BS,(.85,0));B('clamp',(1.22,.35,.19),(.42,0,2.91),PC);C('spindle_motor',.31,2.48,3.07,PC);a.shaft(.72,2.48);D('rotating_disk',.23,.65,'platinum');S('cell',.68,.13,1.44,'glass')
    elif key=='potentiostat':
        blockcase(2.44,1.41,1.41)
        for j,x in enumerate((-.56,0,.56)):R('electrode_socket_'+str(j),(x,-.66,.40),(x,-.83,.40),.09,['graphite','copper','aluminum'][j],'port',wall=.039)
        B('interface_board',(1.72,.9,.08),(0,0,.49),'plastic','internal')
    elif key=='ball_mill':
        a.foot(3,1.85);saddle();cylinder_x('mill_jar',-1.04,1.04,1.15,.64,ST,'shell',.11);cylinder_x('drive_belt',1.04,1.21,1.15,.67,'rubber','structure',.10)
        for i,(y,z) in enumerate(ring(5,.27)):cylinder_x('grinding_media_'+str(i),-.55+i*.24,-.39+i*.24,.98+z,.12,'alumina','internal',y=y)
    elif key=='centrifuge':
        a.foot();S('rotor_guard',.99,.14,1.33,PC);C('rotor',.62,.47,1.05,AL,r2=.83,role='internal')
        for i,(x,y) in enumerate(ring(6,.59)):R('sample_tube_'+str(i),(x*.72,y*.72,.56),(x,y,1.20),.10,'plastic','internal',wall=.025)
        C('safety_lid',1.03,1.34,1.48,'acrylic',role='panel')
    elif key=='ultrasonic':
        a.case('cleaning_bath',2.28,1.50,1.32,0,BS);B('perforated_basket',(1.85,1.15,.10),(0,0,.56),AL,'internal')
        for i,x in enumerate((-.66,0,.66)):C('transducer_'+str(i),.18,.13,.39,'alumina',(x,0),'internal')
        a.display(0,.66,-.80);P('drain',(1.12,0,.26),(1.53,0,.26),.085)
    elif key=='stir_plate':
        a.case('base_unit',2.05,1.54,.65);C('ceramic_top',.78,.64,.76,'alumina');R('stir_bar',(-.29,0,.83),(.29,0,.83),.072,'ptfe','internal');R('speed_knob',(.57,-.73,.32),(.57,-.92,.32),.15,'plastic','control');B('motor_magnet',(.79,.18,.13),(0,0,.43),'graphite','internal')
    elif key=='hydrothermal':
        vessel(.73,1.88);S('liner',.59,.25,1.71,'ptfe');C('compression_cap',.81,1.99,2.31,BS,role='panel')
        for i,(x,y) in enumerate(ring(4,.63)):C('cap_bolt_'+str(i),.085,2.22,2.4,ST,(x,y))
    elif key=='vacuum_filter':
        C('receiving_flask',.65,.12,1.12,'glass',r2=.31,role='shell',wall=.06);P('vacuum_arm',(.40,0,.91),(.88,0,1.18),.115,'glass');S('funnel_stem',.16,1.08,1.56,'alumina',w=.045);C('funnel_cone',.16,1.46,1.88,'alumina',r2=.68,role='shell',wall=.06);S('funnel_cup',.68,1.87,2.39,'alumina');D('filter_disc',.56,1.94,'ptfe')
    elif key=='battery':
        a.case('module_case',2.48,1.54,1.50);a.bank('cell_',[(x,y) for x in (-.82,-.27,.27,.82) for y in (-.28,.28)],.19,1.40,.23,'brushed_steel')
        for j,s in enumerate((-1,1)):B('busbar_'+str(j),(1.95,.17,.06),(0,s*.28,1.44),'copper','internal');C('terminal_'+str(j),.12,1.43,1.74,'copper',(s*.79,s*.28),'port')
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
        B('top_cover',(w,2*abs(y)+t,t),(0,0,z+h/2),PC,'panel')
    if key=='gas_bottle':C('base_cap',.55,.09,.20,BS)
    if key in ('static_mixer','check_valve'):C('service_boss',.14,1.39,1.60,BS,role='control')
    return a
