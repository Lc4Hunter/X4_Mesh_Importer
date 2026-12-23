import bpy
import os
import xml.etree.ElementTree as ET
from struct import unpack
import math
import copy


INTERP_TYPE_BY_BYTES = {
    b'\x00\x00\x00\x00': "UNKNOWN",
    b'\x01\x00\x00\x00': "STEP",
    b'\x02\x00\x00\x00': "LINEAR",
    b'\x03\x00\x00\x00': "QUADRATIC",
    b'\x04\x00\x00\x00': "CUBIC",
    b'\x05\x00\x00\x00': "BEZIER",
    b'\x06\x00\x00\x00': "BEZIER_LINEARTIME",
    b'\x07\x00\x00\x00': "TCB",
}


def split_x4_anim_name(full_name):
    if "_" in full_name:
        seq_name, clip_name = full_name.split("_", 1)
    else:
        seq_name, clip_name = "generic", full_name
    if not clip_name:
        clip_name = "default"
    return seq_name, clip_name


def expand_animation_states(raw_states):
    work = [dict(st) for st in raw_states]
    sorted_work = sorted(
        work,
        key=lambda x: (x['orig_start'], x['orig_end'] - x['orig_start'], x['order_idx'])
    )

    running_offset = 0
    zero_len_events = []

    for st in sorted_work:
        orig_s = st['orig_start']
        orig_e = st['orig_end']
        exp_s = orig_s + running_offset
        exp_e = orig_e + running_offset
        was_zero_len = (orig_s == orig_e)

        if was_zero_len:
            exp_e = exp_s + 1
            zero_len_events.append({
                'orig_frame': orig_s,
                'exp_start': exp_s,
                'exp_end': exp_e,
            })
            running_offset += 1

        st['exp_start'] = exp_s
        st['exp_end'] = exp_e
        st['shift'] = exp_s - orig_s
        st['was_zero_len'] = was_zero_len

    expanded_in_xml_order = sorted(sorted_work, key=lambda x: x['order_idx'])

    def map_frame(f_orig):
        if not zero_len_events:
            return [f_orig]
        shift_before = sum(1 for ev in zero_len_events if ev['orig_frame'] < f_orig - 1e-6)
        at_events = [ev for ev in zero_len_events if abs(ev['orig_frame'] - f_orig) <= 1e-6]
        if not at_events:
            return [f_orig + shift_before]
        k = len(at_events)
        return [f_orig + shift_before, f_orig + shift_before + k]

    return expanded_in_xml_order, zero_len_events, map_frame


def extract_raw_states_from_anim_list(anim_list_node):
    if anim_list_node is None:
        return []
    raw_states = []
    seen = set()
    for anim in anim_list_node.findall("animation"):
        a_name = (anim.get("name") or "").strip()
        if not a_name:
            continue
        orig_s = int(anim.get("start", 0))
        orig_e = int(anim.get("end", 0))
        dedup_key = (a_name, orig_s, orig_e)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        seq_name, clip_name = split_x4_anim_name(a_name)
        raw_states.append({
            'full': a_name,
            'seq': seq_name,
            'clip': clip_name,
            'orig_start': orig_s,
            'orig_end': orig_e,
            'order_idx': len(raw_states),
        })
    return raw_states


def parse_xml_animation_context(xml_root):
    conn_by_name = {}
    conn_by_name_lower = {}
    part_to_conn = {}
    part_to_conn_lower = {}
    conn_to_part = {}
    conn_parents = {}
    conn_info = {}
    owner_conns = {}

    for conn in xml_root.findall(".//connection"):
        c_name = conn.get("name")
        if not c_name:
            continue
        conn_by_name[c_name] = conn
        conn_by_name_lower[c_name.lower()] = c_name

        p_attr = conn.get("parent")
        if p_attr:
            conn_parents[c_name] = p_attr

        p_node = conn.find("./parts/part")
        if p_node is None:
            p_node = conn.find(".//part")

        part_name = p_node.get("name") if p_node is not None else None
        is_ref = bool(p_node.get("ref")) if p_node is not None else False
        has_uv = (p_node.find(".//uv_animation") is not None) if p_node is not None else False
        has_light_anim = (conn.find(".//lightanimation") is not None)

        if part_name:
            part_to_conn[part_name] = c_name
            part_to_conn_lower[part_name.lower()] = c_name
            conn_to_part[c_name] = part_name

        raw_states = extract_raw_states_from_anim_list(conn.find("animations"))
        conn_info[c_name] = {
            'conn_name': c_name,
            'part_name': part_name,
            'is_ref': is_ref,
            'has_uv': has_uv,
            'has_light_anim': has_light_anim,
            'is_state_owner': bool(raw_states),
        }

        if raw_states:
            exp_states, zero_events, map_frame_fn = expand_animation_states(raw_states)
            by_full = {}
            by_full_lower = {}
            by_clip_generic = {}
            seq_order = []
            for st in exp_states:
                by_full[st['full']] = st
                by_full_lower[st['full'].lower()] = st
                if st['seq'] == "generic":
                    by_clip_generic[st['clip']] = st
                if st['seq'] not in seq_order:
                    seq_order.append(st['seq'])

            owner_conns[c_name] = {
                'conn_name': c_name,
                'part_name': part_name,
                'states': exp_states,
                'by_full': by_full,
                'by_full_lower': by_full_lower,
                'by_clip_generic': by_clip_generic,
                'seq_order': seq_order,
                'zero_len_events': zero_events,
                'map_frame': map_frame_fn,
            }

    def resolve_conn_ref(ref_name):
        if not ref_name:
            return None
        if ref_name in conn_by_name:
            return ref_name
        if ref_name in part_to_conn:
            return part_to_conn[ref_name]
        rl = ref_name.lower()
        if rl in conn_by_name_lower:
            return conn_by_name_lower[rl]
        if rl in part_to_conn_lower:
            return part_to_conn_lower[rl]
        return None

    def get_parent_conn(c_name):
        return resolve_conn_ref(conn_parents.get(c_name))

    def get_ancestor_owner_conns(c_name):
        owners = []
        curr = c_name
        visited = set()
        while curr and curr not in visited:
            visited.add(curr)
            if curr in owner_conns:
                owners.append(curr)
            curr = get_parent_conn(curr)
        return owners

    def get_governing_owner(c_name):
        owners = get_ancestor_owner_conns(c_name)
        return owner_conns[owners[0]] if owners else None

    def resolve_part_and_conn(raw_part_name):
        if not raw_part_name:
            return raw_part_name, None
        if raw_part_name in part_to_conn:
            c = part_to_conn[raw_part_name]
            return raw_part_name, c
        rl = raw_part_name.lower()
        if rl in part_to_conn_lower:
            c = part_to_conn_lower[rl]
            return conn_to_part.get(c, raw_part_name), c
        if raw_part_name in conn_by_name:
            return conn_to_part.get(raw_part_name, raw_part_name), raw_part_name
        if rl in conn_by_name_lower:
            c = conn_by_name_lower[rl]
            return conn_to_part.get(c, c), c
        return raw_part_name, None

    return {
        'conn_info': conn_info,
        'owner_conns': owner_conns,
        'part_to_conn': part_to_conn,
        'conn_to_part': conn_to_part,
        'resolve_conn_ref': resolve_conn_ref,
        'resolve_part_and_conn': resolve_part_and_conn,
        'get_parent_conn': get_parent_conn,
        'get_ancestor_owner_conns': get_ancestor_owner_conns,
        'get_governing_owner': get_governing_owner,
    }


def lookup_state_in_owner(owner_data, full_anim):
    if not owner_data:
        return None
    st = owner_data['by_full'].get(full_anim)
    if st:
        return st
    st = owner_data['by_full_lower'].get(full_anim.lower())
    if st:
        return st
    _, clip_name = split_x4_anim_name(full_anim)
    return owner_data['by_clip_generic'].get(clip_name)


class OBJECT_OT_x4_ani_parser(bpy.types.Operator):
    bl_idname = "object.x4_ani_parser"
    bl_label = "X4 ANI to ANIXML Parser"
    bl_options = {'REGISTER', 'UNDO'}

    def indent(self, elem, level=0):
        i = "\n" + level * "\t"
        if len(elem):
            if not elem.text or not elem.text.strip():
                elem.text = i + "\t"
            if not elem.tail or not elem.tail.strip():
                elem.tail = i
            for elem in elem:
                self.indent(elem, level + 1)
            if not elem.tail or not elem.tail.strip():
                elem.tail = i
        else:
            if level and (not elem.tail or not elem.tail.strip()):
                elem.tail = i

    def clean_str(self, byte_str):
        s = byte_str.decode('utf-8', errors='ignore').split('\x00')[0]
        return "".join(c for c in s if c.isprintable())

    def shift_key_handles(self, v_data, delta_f):
        vd = list(v_data)
        vd[3] += delta_f
        vd[5] += delta_f
        vd[7] += delta_f
        vd[9] += delta_f
        vd[11] += delta_f
        vd[13] += delta_f
        return vd

    def interpolate_key(self, keys_dict, target_f, k_type):
        frames = sorted([f for f, d in keys_dict.items() if k_type in d])
        if not frames:
            return None
        if target_f in frames:
            return list(keys_dict[target_f][k_type])

        prev_f = [f for f in frames if f < target_f]
        next_f = [f for f in frames if f > target_f]

        if not prev_f:
            return self.shift_key_handles(keys_dict[next_f[0]][k_type], target_f - next_f[0])
        if not next_f:
            return self.shift_key_handles(keys_dict[prev_f[-1]][k_type], target_f - prev_f[-1])

        f1, f2 = prev_f[-1], next_f[0]
        if f1 == f2:
            return list(keys_dict[f1][k_type])

        t = (target_f - f1) / float(f2 - f1)
        v1, v2 = keys_dict[f1][k_type], keys_dict[f2][k_type]

        interp_xyz = [a + (b - a) * t for a, b in zip(v1[0:3], v2[0:3])]
        neutral_handles = [
            float(target_f), interp_xyz[0], float(target_f), interp_xyz[0],
            float(target_f), interp_xyz[1], float(target_f), interp_xyz[1],
            float(target_f), interp_xyz[2], float(target_f), interp_xyz[2],
        ]
        return interp_xyz + neutral_handles + list(v1[15:18])

    def has_non_identity_or_moving_keys(self, clips_iter):
        vals = {
            'pos_x': [], 'pos_y': [], 'pos_z': [],
            'rot_x': [], 'rot_y': [], 'rot_z': [],
            'sca_x': [], 'sca_y': [], 'sca_z': [],
        }
        for clip_data in clips_iter:
            for kd in clip_data['keys'].values():
                if 'pos' in kd:
                    vals['pos_x'].append(kd['pos'][0])
                    vals['pos_y'].append(kd['pos'][1])
                    vals['pos_z'].append(kd['pos'][2])
                if 'rot' in kd:
                    vals['rot_x'].append(kd['rot'][0])
                    vals['rot_y'].append(kd['rot'][1])
                    vals['rot_z'].append(kd['rot'][2])
                if 'sca' in kd:
                    vals['sca_x'].append(kd['sca'][0])
                    vals['sca_y'].append(kd['sca'][1])
                    vals['sca_z'].append(kd['sca'][2])

        for ch_name, arr in vals.items():
            if not arr:
                continue
            if (max(arr) - min(arr)) > 1e-5:
                return True
            default_val = 1.0 if ch_name.startswith('sca_') else 0.0
            if max(abs(v - default_val) for v in arr) > 1e-4:
                return True
        return False

    def resolve_clip_interps(self, keys_dict):
        resolved = {}
        for k_type in ('pos', 'rot', 'sca'):
            frames = sorted(f for f, kd in keys_dict.items() if k_type in kd)
            if not frames:
                continue
            last_f = frames[-1]
            prev_interps = ["LINEAR", "LINEAR", "LINEAR"]
            for idx, f in enumerate(frames):
                kd = keys_dict[f][k_type]
                raw_3 = [
                    INTERP_TYPE_BY_BYTES.get(kd[15], "LINEAR"),
                    INTERP_TYPE_BY_BYTES.get(kd[16], "LINEAR"),
                    INTERP_TYPE_BY_BYTES.get(kd[17], "LINEAR"),
                ]
                out_3 = []
                for axis_i, r_int in enumerate(raw_3):
                    if r_int == "UNKNOWN":
                        r_int = "LINEAR"
                    if f == last_f and r_int == "STEP":
                        r_int = prev_interps[axis_i] if idx > 0 else "LINEAR"
                    out_3.append(r_int)
                prev_interps = out_3
                resolved[(f, k_type)] = tuple(out_3)
        return resolved

    def execute(self, context):
        xml_path = getattr(context.scene, "x4_current_xml_path", "")
        root_path = getattr(context.scene, "x4_current_root_path", "")

        if not os.path.exists(xml_path):
            return {'CANCELLED'}

        tree = ET.parse(xml_path)
        xml_root = tree.getroot()
        source_node = xml_root.find(".//source[@geometry]")
        if source_node is None:
            return {'CANCELLED'}

        rel_geo_path = source_node.attrib['geometry']
        from . import x4_mod_paths
        geom_dir = x4_mod_paths.resolve_geometry_dir(
            rel_geo_path,
            xml_filepath=xml_path,
            root_path=root_path,
            context=context,
        )
        ani_path = os.path.normpath(geom_dir + "_DATA.ani")
        if not os.path.exists(ani_path):
            ani_path = os.path.normpath(geom_dir + ".ani")

        anim_ctx = parse_xml_animation_context(xml_root)
        conn_info = anim_ctx['conn_info']
        owner_conns = anim_ctx['owner_conns']
        resolve_part_and_conn = anim_ctx['resolve_part_and_conn']
        get_governing_owner = anim_ctx['get_governing_owner']

        has_non_uv_owners = any(
            not conn_info[c]['is_ref'] and not conn_info[c]['has_uv']
            for c in owner_conns
            if conn_info[c]['part_name']
        )

        if not os.path.exists(ani_path) and not has_non_uv_owners:
            return {'CANCELLED'}

        anixml_path = ani_path + "xml"
        raw_ani_entries = []

        if os.path.exists(ani_path):
            with open(ani_path, 'rb') as reader:
                h = unpack('IIII', reader.read(16))
                num_anims, key_offset = h[0], h[1]

                anim_descs = []
                for _ in range(num_anims):
                    d = unpack('64s64sIIIIIfII', reader.read(160))
                    anim_descs.append({
                        'part': self.clean_str(d[0]),
                        'full': self.clean_str(d[1]),
                        'nPos': d[2],
                        'nRot': d[3],
                        'nSca': d[4],
                        'nPre': d[5],
                        'nPost': d[6],
                        'dur': d[7],
                    })

                reader.seek(key_offset)

                for d in anim_descs:
                    raw_keys = {}

                    def read_ani_block(count, k_type):
                        if count == 0:
                            return
                        for _ in range(count):
                            c_pos = reader.tell()
                            kfData = unpack('fff4s4s4sfffffffffffff', reader.read(76))
                            reader.seek(c_pos + 128, 0)

                            valX, valY, valZ = kfData[0:3]
                            intX, intY, intZ = kfData[3:6]
                            time_sec = kfData[6]
                            time_mult = 30.0 if k_type == 'rot' else 1.0

                            hRXx, hRXy, hLXx, hLXy = kfData[7] * time_mult, kfData[8], kfData[9] * time_mult, kfData[10]
                            hRYx, hRYy, hLYx, hLYy = kfData[11] * time_mult, kfData[12], kfData[13] * time_mult, kfData[14]
                            hRZx, hRZy, hLZx, hLZy = kfData[15] * time_mult, kfData[16], kfData[17] * time_mult, kfData[18]

                            if k_type == 'rot':
                                valY = -valY
                                hRYy = -hRYy
                                hLYy = -hLYy

                            v_data = [
                                valX, valY, valZ,
                                hRXx, hRXy, hLXx, hLXy,
                                hRYx, hRYy, hLYx, hLYy,
                                hRZx, hRZy, hLZx, hLZy,
                                intX, intY, intZ,
                            ]

                            f = round(time_sec * 30)
                            if f not in raw_keys:
                                raw_keys[f] = {}
                            raw_keys[f][k_type] = v_data

                    read_ani_block(d['nPos'], 'pos')
                    read_ani_block(d['nRot'], 'rot')
                    read_ani_block(d['nSca'], 'sca')
                    reader.seek((d['nPre'] + d['nPost']) * 128, 1)

                    p_name, c_name = resolve_part_and_conn(d['part'])
                    raw_ani_entries.append({
                        'part': p_name,
                        'conn': c_name,
                        'full': d['full'],
                        'dur': d['dur'],
                        'raw_keys': raw_keys,
                        'is_legacy': (d['nPre'] > 0 or d['nPost'] > 0),
                    })

        entries_by_part = {}
        for entry in raw_ani_entries:
            entries_by_part.setdefault(entry['part'], []).append(entry)

        parts_processed = {}

        def build_clip_data(raw_keys, dur_sec, orig_start, orig_end, exp_start, exp_end, was_zero_len, order_idx, is_legacy):
            dur_f = round(dur_sec * 30)
            if orig_start < orig_end:
                clip_origin = orig_end - dur_f
            else:
                clip_origin = orig_start

            global_keys = {}
            for f_raw, data in raw_keys.items():
                f_xml = f_raw + clip_origin
                global_keys[f_xml] = {
                    k_type: self.shift_key_handles(v_data, clip_origin)
                    for k_type, v_data in data.items()
                }

            if orig_start == 1 and orig_end > 1 and dur_f == orig_end and 0 in global_keys and 1 not in global_keys:
                global_keys[1] = {
                    k_type: self.shift_key_handles(v_data, 1)
                    for k_type, v_data in global_keys.pop(0).items()
                }

            clip_xml_keys = {}
            all_props = set(k for data in global_keys.values() for k in data.keys())

            for f_xml, data in global_keys.items():
                if orig_start <= f_xml <= orig_end:
                    clip_xml_keys.setdefault(f_xml, {}).update(copy.deepcopy(data))

            if all_props and orig_start not in clip_xml_keys:
                clip_xml_keys[orig_start] = {}
                for prop in all_props:
                    val = self.interpolate_key(global_keys, orig_start, prop)
                    if val is not None:
                        clip_xml_keys[orig_start][prop] = val

            if all_props and orig_start != orig_end and orig_end not in clip_xml_keys:
                clip_xml_keys[orig_end] = {}
                for prop in all_props:
                    val = self.interpolate_key(global_keys, orig_end, prop)
                    if val is not None:
                        clip_xml_keys[orig_end][prop] = val

            shift = exp_start - orig_start
            shifted_keys = {}
            for f_xml in sorted(clip_xml_keys.keys()):
                f_exp = f_xml + shift
                shifted_keys[f_exp] = {
                    k_type: self.shift_key_handles(v_data, shift)
                    for k_type, v_data in clip_xml_keys[f_xml].items()
                }

            if was_zero_len and exp_start in shifted_keys:
                shifted_keys[exp_end] = {
                    k_type: self.shift_key_handles(v_data, exp_end - exp_start)
                    for k_type, v_data in shifted_keys[exp_start].items()
                }

            interps = self.resolve_clip_interps(shifted_keys)
            return {
                'keys': shifted_keys,
                'interps': interps,
                'start': exp_start,
                'end': exp_end,
                'order_idx': order_idx,
                'is_legacy': is_legacy,
            }

        def make_static_rest_clip(exp_start, exp_end, order_idx):
            zero_pos = [0.0, 0.0, 0.0, float(exp_start), 0.0, float(exp_start), 0.0, float(exp_start), 0.0, float(exp_start), 0.0, float(exp_start), 0.0, float(exp_start), 0.0, b'\x02\x00\x00\x00', b'\x02\x00\x00\x00', b'\x02\x00\x00\x00']
            zero_rot = list(zero_pos)
            zero_pos_end = self.shift_key_handles(zero_pos, exp_end - exp_start)
            zero_rot_end = self.shift_key_handles(zero_rot, exp_end - exp_start)
            keys = {
                exp_start: {'pos': zero_pos, 'rot': zero_rot},
                exp_end: {'pos': zero_pos_end, 'rot': zero_rot_end},
            }
            interps = {
                (exp_start, 'pos'): ("LINEAR", "LINEAR", "LINEAR"),
                (exp_start, 'rot'): ("LINEAR", "LINEAR", "LINEAR"),
                (exp_end, 'pos'): ("LINEAR", "LINEAR", "LINEAR"),
                (exp_end, 'rot'): ("LINEAR", "LINEAR", "LINEAR"),
            }
            return {
                'keys': keys,
                'interps': interps,
                'start': exp_start,
                'end': exp_end,
                'order_idx': order_idx,
                'is_legacy': False,
            }

        for c_name, owner_data in owner_conns.items():
            c_meta = conn_info[c_name]
            p_name = c_meta['part_name']
            if not p_name:
                continue
            if c_meta['is_ref']:
                continue

            part_entries = entries_by_part.get(p_name, [])
            entry_by_state_idx = {}
            for entry in part_entries:
                st = lookup_state_in_owner(owner_data, entry['full'])
                if st is not None:
                    entry_by_state_idx[st['order_idx']] = entry

            built_clips_by_idx = {}
            for st in owner_data['states']:
                entry = entry_by_state_idx.get(st['order_idx'])
                if entry is not None and entry['raw_keys']:
                    built_clips_by_idx[st['order_idx']] = build_clip_data(
                        entry['raw_keys'],
                        entry['dur'],
                        st['orig_start'],
                        st['orig_end'],
                        st['exp_start'],
                        st['exp_end'],
                        st['was_zero_len'],
                        st['order_idx'],
                        entry['is_legacy'],
                    )

            if c_meta['has_uv'] and not self.has_non_identity_or_moving_keys(built_clips_by_idx.values()):
                continue

            sequences = {seq_n: {} for seq_n in owner_data['seq_order']}
            for st in owner_data['states']:
                clip_data = built_clips_by_idx.get(st['order_idx'])
                if clip_data is None or not clip_data['keys']:
                    clip_data = make_static_rest_clip(st['exp_start'], st['exp_end'], st['order_idx'])
                sequences.setdefault(st['seq'], {})[st['clip']] = clip_data

            parts_processed[p_name] = {
                'mode': 'nla',
                'conn': c_name,
                'seq_order': owner_data['seq_order'],
                'sequences': sequences,
            }

        for p_name, part_entries in entries_by_part.items():
            c_name = part_entries[0]['conn']
            if c_name and c_name in owner_conns:
                continue
            if c_name and conn_info.get(c_name, {}).get('is_ref'):
                continue

            gov_owner = get_governing_owner(c_name) if c_name else None

            matched_entries = []
            if gov_owner is not None:
                for entry in part_entries:
                    st = lookup_state_in_owner(gov_owner, entry['full'])
                    if st is not None:
                        matched_entries.append((entry, st))

                if not matched_entries and c_name:
                    for anc_c in anim_ctx['get_ancestor_owner_conns'](c_name)[1:]:
                        anc_owner = owner_conns[anc_c]
                        for entry in part_entries:
                            st = lookup_state_in_owner(anc_owner, entry['full'])
                            if st is not None:
                                matched_entries.append((entry, st))
                        if matched_entries:
                            break

            built_clips = []
            if matched_entries:
                for entry, st in matched_entries:
                    if not entry['raw_keys']:
                        continue
                    built_clips.append(build_clip_data(
                        entry['raw_keys'],
                        entry['dur'],
                        st['orig_start'],
                        st['orig_end'],
                        st['exp_start'],
                        st['exp_end'],
                        st['was_zero_len'],
                        st['order_idx'],
                        entry['is_legacy'],
                    ))
            else:
                for idx, entry in enumerate(part_entries):
                    if not entry['raw_keys']:
                        continue
                    dur_f = max(1, round(entry['dur'] * 30))
                    built_clips.append(build_clip_data(
                        entry['raw_keys'],
                        entry['dur'],
                        0,
                        dur_f,
                        0,
                        dur_f,
                        False,
                        idx,
                        entry['is_legacy'],
                    ))

            if not built_clips or not self.has_non_identity_or_moving_keys(built_clips):
                continue

            built_clips.sort(key=lambda c: (c['start'], c['end'], c['order_idx']))

            merged_keys = {}
            merged_interps = {}
            is_legacy_any = any(c.get('is_legacy', False) for c in built_clips)

            for clip_data in built_clips:
                for f in sorted(clip_data['keys'].keys()):
                    kd = clip_data['keys'][f]
                    if f not in merged_keys:
                        merged_keys[f] = {}
                    for k_type, v_data in kd.items():
                        new_vd = list(v_data)
                        if k_type in merged_keys[f]:
                            prev_vd = merged_keys[f][k_type]
                            new_vd[5], new_vd[6] = prev_vd[5], prev_vd[6]
                            new_vd[9], new_vd[10] = prev_vd[9], prev_vd[10]
                            new_vd[13], new_vd[14] = prev_vd[13], prev_vd[14]
                        merged_keys[f][k_type] = new_vd
                        merged_interps[(f, k_type)] = clip_data['interps'].get(
                            (f, k_type), ("LINEAR", "LINEAR", "LINEAR")
                        )

            parts_processed[p_name] = {
                'mode': 'action',
                'conn': c_name,
                'is_legacy': is_legacy_any,
                'keys': merged_keys,
                'interps': merged_interps,
            }

        output_root = ET.Element("animations", file=os.path.basename(ani_path))
        parts_node = ET.SubElement(output_root, "parts")

        def add_xml_transform_node(parent, tag_name, kd_data, interp_xyz, is_rot=False):
            if is_rot:
                vx, vy, vz = [math.degrees(val) for val in kd_data[0:3]]
                sub = ET.SubElement(parent, tag_name, x=f"{vx:.3f}", y=f"{vy:.3f}", z=f"{vz:.3f}")
            else:
                sub = ET.SubElement(parent, tag_name, x=f"{kd_data[0]:.4f}", y=f"{kd_data[1]:.4f}", z=f"{kd_data[2]:.4f}")

            ET.SubElement(sub, "hx", rx=f"{kd_data[3]:.4f}", ry=f"{kd_data[4]:.4f}", lx=f"{kd_data[5]:.4f}", ly=f"{kd_data[6]:.4f}", interp=interp_xyz[0])
            ET.SubElement(sub, "hy", rx=f"{kd_data[7]:.4f}", ry=f"{kd_data[8]:.4f}", lx=f"{kd_data[9]:.4f}", ly=f"{kd_data[10]:.4f}", interp=interp_xyz[1])
            ET.SubElement(sub, "hz", rx=f"{kd_data[11]:.4f}", ry=f"{kd_data[12]:.4f}", lx=f"{kd_data[13]:.4f}", ly=f"{kd_data[14]:.4f}", interp=interp_xyz[2])

        for p_name in sorted(parts_processed.keys()):
            pdata = parts_processed[p_name]
            mode = pdata['mode']
            p_node = ET.Element("part", name=p_name, mode=mode)

            if mode == 'nla':
                seq_names = pdata.get('seq_order') or sorted(pdata['sequences'].keys())
                for s_name in seq_names:
                    clips_map = pdata['sequences'].get(s_name, {})
                    if not clips_map:
                        continue
                    is_legacy_seq = any(c.get('is_legacy', False) for c in clips_map.values())
                    s_node = ET.Element("sequence", name=s_name)
                    if is_legacy_seq:
                        s_node.set("legacy", "1")

                    sorted_clips = sorted(clips_map.items(), key=lambda x: (x[1]['start'], x[1]['end'], x[1]['order_idx']))
                    for c_name, cdata in sorted_clips:
                        if not cdata['keys']:
                            continue
                        c_node = ET.Element("clip", name=c_name, start=str(cdata['start']), end=str(cdata['end']))
                        for f in sorted(cdata['keys'].keys()):
                            kd = cdata['keys'][f]
                            if 'pos' in kd or 'rot' in kd or 'sca' in kd:
                                k_node = ET.SubElement(c_node, "key", frame=str(f))
                                if 'pos' in kd:
                                    add_xml_transform_node(k_node, "position", kd['pos'], cdata['interps'].get((f, 'pos'), ("LINEAR", "LINEAR", "LINEAR")))
                                if 'rot' in kd:
                                    add_xml_transform_node(k_node, "rotation", kd['rot'], cdata['interps'].get((f, 'rot'), ("LINEAR", "LINEAR", "LINEAR")), is_rot=True)
                                if 'sca' in kd:
                                    add_xml_transform_node(k_node, "scale", kd['sca'], cdata['interps'].get((f, 'sca'), ("LINEAR", "LINEAR", "LINEAR")))
                        if len(c_node):
                            s_node.append(c_node)

                    if len(s_node):
                        p_node.append(s_node)

            elif mode == 'action':
                act_node = ET.Element("action", name=f"{p_name}Action")
                if pdata.get('is_legacy'):
                    act_node.set("legacy", "1")
                for f in sorted(pdata['keys'].keys()):
                    kd = pdata['keys'][f]
                    if 'pos' in kd or 'rot' in kd or 'sca' in kd:
                        k_node = ET.SubElement(act_node, "key", frame=str(f))
                        if 'pos' in kd:
                            add_xml_transform_node(k_node, "position", kd['pos'], pdata['interps'].get((f, 'pos'), ("LINEAR", "LINEAR", "LINEAR")))
                        if 'rot' in kd:
                            add_xml_transform_node(k_node, "rotation", kd['rot'], pdata['interps'].get((f, 'rot'), ("LINEAR", "LINEAR", "LINEAR")), is_rot=True)
                        if 'sca' in kd:
                            add_xml_transform_node(k_node, "scale", kd['sca'], pdata['interps'].get((f, 'sca'), ("LINEAR", "LINEAR", "LINEAR")))
                if len(act_node):
                    p_node.append(act_node)

            if len(p_node):
                parts_node.append(p_node)

        self.indent(output_root)
        tree_out = ET.ElementTree(output_root)
        tree_out.write(anixml_path, encoding="utf-8", xml_declaration=True)
        print(f"DEBUG: Helper file for animations {os.path.basename(anixml_path)} created")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(OBJECT_OT_x4_ani_parser)


def unregister():
    bpy.utils.unregister_class(OBJECT_OT_x4_ani_parser)


if __name__ == "__main__":
    register()

