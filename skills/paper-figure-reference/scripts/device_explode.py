"""Illustrative assembly groups for separated views. All movements are rigid translations.

These offsets are for legibility. They do not describe a disassembly procedure.
The two components of a nozzle stay together. Insert cartridges, moving assemblies,
stacked plates and loose fasteners follow their own axes.
"""


def parallel(distance, z=0.):
    # Perpendicular to the horizontal component of the atlas exploded camera.
    return distance, .6*distance, z


def offset(key, name, role, center):
    x,y,z = center
    part = name[:-4] if name.endswith('_lip') else name
    sign = 1 if x > 0 else -1

    if key in ('fixed_bed','bubble','distill'):
        if key == 'fixed_bed' and name.startswith(('packing_layer_', 'inner_bed_', 'thermowell',
                                                 'probe_support','retainer_screen','bed_support')):
            lift = {'bed_support':-.19, 'retainer_screen':.16, 'thermowell':.22, 'probe_support':.22}
            return parallel(-1.71, lift.get(name,0.))
        if key == 'distill' and name.startswith(('tray_', 'downcomer_', 'bubble_cap_')):
            level = int(name.split('_')[2 if name.startswith('bubble_cap_') else 1])
            return parallel(1.82, .185*(level-2))
        if key == 'bubble' and name.startswith(('sparger_', 'liquid_phase', 'bubble_marker_')):
            return parallel(-1.98, -.22 if name.startswith('sparger_') else .26)
        if name.startswith('clamp_bolt_'):
            return 0,0,.75
        if name.startswith('inspection_'):
            return 0,(-.47 if 'cover' in name else -.19),0
        if part in ('pressure_tap','feed','overflow','gas_feed'):
            return .16*sign,0,0
        return 0,0,{'skirt':-.48,'lower_head':-.24,'bottom_product':-.85,
                    'cover_flange':.18,'upper_head':.40,'overhead':.69}.get(part,0.)

    if key == 'stirred':
        if name.startswith('jacket'):
            return parallel(-2.44, {'jacket_bottom':-.20,'jacket_top':.20}.get(name,0.))
        if name.startswith(('impeller_', 'drive_', 'shaft_', 'motor')):
            if name.startswith(('motor', 'drive_cap')):
                lift = .82
            else:
                lift = {'shaft_seal':.28, 'drive_pedestal':.45,'drive_flange':.63}.get(name,.05)
            return parallel(2.02,lift)
        if name.startswith('lid_stud_'):
            return 0,0,.71
        return 0,0,{'body_flange':.16,'removable_cover':.40,'charge':.57,
                    'bottom_head':-.28,'discharge':-.61}.get(part,0.)

    if key in ('plate_hx','flow_cell'):
        span = .88 if key=='plate_hx' else .70
        if name.startswith('tie_bolt_'):
            return 0, .38 if y>0 else -.38, .54 if z>1.2 else -.54
        if name.startswith('endplate_'):
            return sign*span,0,0
        if part.startswith('circuit_port_'):
            return span+.34,0,0
        if name.startswith(('layer_', 'gasket_', 'channel_indicator_')):
            level = int(name.split('_')[2 if name.startswith('channel_') else 1])
            # The gasket and channel features travel with the relevant plate.
            return ((level-4)*.145 if key=='plate_hx' else (level-2)*.22),0,0

    if key in ('shell_tube','tubular','tube_furnace'):
        if name.startswith('saddle_'):
            return -.18*sign,0,-.45
        if key=='shell_tube':
            if name.startswith('baffle_') or (name.startswith('tube_') and name[5:].isdigit()):
                return 0,1.05,1.92
            if part in ('shell_in','shell_out'):
                return 0,0,.18 if part=='shell_in' else -.24
            if part in ('tube_in','tube_out'):
                return sign*1.32,0,0
            if name.endswith('_channel_cover'):
                return sign*.84,0,0
            if name.endswith('_retaining_flange'):
                return sign*.37,0,0
        elif key=='tubular':
            if name=='reaction_tube':
                return 0,.75,1.20
            if name.startswith('jacket_ring_'):
                return sign*.41,0,0
            if part in ('reactant_inlet','product_outlet'):
                return sign*.55,0,0
            if part in ('jacket_supply','jacket_return'):
                return 0,0,-.21 if part=='jacket_supply' else .21
        else:
            if name=='base':
                return 0,0,-.71
            if name.startswith('outer_band_'):
                return sign*.44,0,0
            if name.startswith('tube_coupling_'):
                return sign*.96,0,0
            if part in ('gas_in','gas_out'):
                return sign*1.33,0,0
            if name=='insulating_sleeve':
                return .88,0,0
            if name.startswith(('refractory_liner','heater_turn_')):
                return 0,.98,1.79
            if name=='working_tube':
                return 1.30,.98,1.79
        return 0,0,0

    if key=='well_furnace':
        if name=='outer_casing':
            return parallel(-2.23)
        if name in ('hot_face_liner','chamber_floor') or name.startswith('heater_loop_'):
            return parallel(1.85, .79 if name=='hot_face_liner' else -.26)
        return 0,0,{'pedestal':-.61, 'base_insulation':-.28,'lid_seat':.23,
                    'removable_lid':.54,'lid_bushing':.67,'probe_entry':.84}.get(part,0.)

    if key=='graphite_cup':
        return 0,0,{'foot_ring':-.52,'solid_floor':-.27,'rim':.31}.get(name,0.)

    if key=='conductivity':
        if name.startswith(('electrode_', 'feedthrough_', 'sleeve_collar_',
                            'compression_seal_','terminal_', 'lead_')):
            lift = .20 if name.startswith(('terminal_', 'lead_')) else 0.
            return parallel(2.05, lift)
        if name.startswith(('mount_','standoff_','retainer_')):
            return .22*sign,0, .52 if name.startswith('retainer_') else 0.
        return 0,0,{'support_bridge':.28,'insulating_lip':.15,'lower_jacket':-.22,
                    'vessel_floor':-.42,'base':-.63}.get(name,0.)

    # Other optional templates use a simple spread, outside the curated atlas.
    return x*.50, y*.50, (z-.9)*.62+(.43 if role=='panel' else 0.)
