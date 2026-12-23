import math
import os
import re
import struct
import tempfile
import time
import zlib

import bpy
import bpy.utils.previews
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)
from mathutils import Euler, Vector
from .. import x4_mod_paths

UI_CATEGORY = x4_mod_paths.MESH_UI_CATEGORY
PREVIEW_IMAGE_NAME = "X4_Icon_Preview"

DEFAULT_CAM_RX_DEG = 55.0
DEFAULT_CAM_RY_DEG = 0.0
DEFAULT_CAM_RZ_DEG = -145.0
DEFAULT_CAM_LENS_MM = 50.0
DEFAULT_MARGIN_PCT = 11.5

_RE_HIGHER_LOD = re.compile(r"(?:^|[.\-_xX])lod[1-9]\d*(?=$|[.\-_])", re.IGNORECASE)
_RE_WRECK = re.compile(r"(?:^|[.\-_xX])wreck(?=$|[.\-_0-9])", re.IGNORECASE)
_RE_COLLISION = re.compile(r"(?:^|[.\-_xX])(col|collision)(?=$|[.\-_0-9])", re.IGNORECASE)

_EXCLUDED_COLLECTIONS = {"collisions", "hulls", "waypoints"}

_SKIP_DEFAULT_NAME_TOKENS = (
    "fx_logo",
    "fx_licence",
    "fx_license",
    "anim_poslights",
    "poslights",
    "engineflame",
    "anim_flame",
    "fx_exhaust",
    "flame_inner",
    "flame_outer",
    "fx_engine",
    "dummy",
    "inside",
)

_SKIP_DEFAULT_MAT_TOKENS = (
    "paint_logo",
    "pnt_p2_logo",
    "paint_idcode",
    "pnt_p2_tailnumber",
    "tailnumber",
    "lightcone",
    "fx_p2_thruster",
    "cockpitglassinside",
    "cockpit_glass_inside",
)


def downsample_2x_premult(rgba_u8):
    h, w, _ = rgba_u8.shape
    nh = max(1, h // 2)
    nw = max(1, w // 2)

    if h >= 2 and w >= 2:
        f = rgba_u8[: nh * 2, : nw * 2, :].astype(np.float32).reshape((nh, 2, nw, 2, 4))
        a = f[..., 3:4]
        a_sum = a.sum(axis=(1, 3))
        rgb_premult = (f[..., :3] * a).sum(axis=(1, 3))
        rgb_plain = f[..., :3].mean(axis=(1, 3))
        rgb_out = np.where(a_sum > 1e-3, rgb_premult / np.maximum(a_sum, 1e-3), rgb_plain)
        a_out = a.mean(axis=(1, 3))
        out = np.concatenate([rgb_out, a_out], axis=-1)
        return np.clip(np.rint(out), 0, 255).astype(np.uint8)

    f = rgba_u8.astype(np.float32)
    a = f[..., 3:4]
    a_sum = a.sum(axis=(0, 1), keepdims=True)
    rgb_premult = (f[..., :3] * a).sum(axis=(0, 1), keepdims=True)
    rgb_plain = f[..., :3].mean(axis=(0, 1), keepdims=True)
    rgb_out = np.where(a_sum > 1e-3, rgb_premult / np.maximum(a_sum, 1e-3), rgb_plain)
    a_out = a.mean(axis=(0, 1), keepdims=True)
    out = np.concatenate([rgb_out, a_out], axis=-1)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


_BC7_W2 = np.array([0, 21, 43, 64], dtype=np.int32)
_BC7_W3 = np.array([0, 9, 18, 27, 37, 46, 55, 64], dtype=np.int32)
_BC7_W4 = np.array([0, 4, 9, 13, 17, 21, 26, 30, 34, 38, 43, 47, 51, 55, 60, 64], dtype=np.int32)

_BC7_W2_F = _BC7_W2.astype(np.float32) / 64.0
_BC7_W3_F = _BC7_W3.astype(np.float32) / 64.0
_BC7_W4_F = _BC7_W4.astype(np.float32) / 64.0

_BC7_PART2_U16 = np.array([
    0xCCCC, 0x8888, 0xEEEE, 0xECC8, 0xC880, 0xFEEC, 0xFEC8, 0xEC80,
    0xC800, 0xFFEC, 0xFE80, 0xE800, 0xFFE8, 0xFF00, 0xFFF0, 0xF000,
    0xF710, 0x008E, 0x7100, 0x08CE, 0x008C, 0x7310, 0x3100, 0x8CCE,
    0x088C, 0x3110, 0x6666, 0x366C, 0x17E8, 0x0FF0, 0x718E, 0x399C,
    0xAAAA, 0xF0F0, 0x5A5A, 0x33CC, 0x3C3C, 0x55AA, 0x9696, 0xA55A,
    0x73CE, 0x13C8, 0x324C, 0x3BDC, 0x6996, 0xC33C, 0x9966, 0x0660,
    0x0272, 0x04E4, 0x4E40, 0x2720, 0xC936, 0x936C, 0x39C6, 0x639C,
    0x9336, 0x9CC6, 0x817E, 0xE718, 0xCCF0, 0x0FCC, 0x7744, 0xEE22,
], dtype=np.uint16)

_BC7_ANCHOR2 = np.array([
    15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15,
    15,  2,  8,  2,  2,  8,  8, 15,  2,  8,  2,  2,  8,  8,  2,  2,
    15, 15,  6,  8,  2,  8, 15, 15,  2,  8,  2,  2,  2, 15, 15,  6,
     6,  2,  6,  8, 15, 15,  2,  2, 15, 15, 15, 15, 15,  2,  2, 15,
], dtype=np.int32)

_BC7_PART2_MASK = ((_BC7_PART2_U16[:, None] >> np.arange(16, dtype=np.uint16)[None, :]) & 1).astype(bool)
_BC7_PART2_F = _BC7_PART2_MASK.astype(np.float32)
_BC7_PART2_N1 = _BC7_PART2_F.sum(axis=1)
_BC7_PART2_INV_N = (1.0 / _BC7_PART2_N1) + (1.0 / (16.0 - _BC7_PART2_N1))

_BC7_P2_HI_SHIFTS = np.zeros((64, 16), dtype=np.uint64)
_BC7_P2_IDX_MASK = np.full((64, 16), 3, dtype=np.uint64)
for _part_idx in range(64):
    _bit_pos = 34
    _anc_tex = int(_BC7_ANCHOR2[_part_idx])
    for _tex_idx in range(16):
        _BC7_P2_HI_SHIFTS[_part_idx, _tex_idx] = np.uint64(_bit_pos)
        if _tex_idx == 0 or _tex_idx == _anc_tex:
            _BC7_P2_IDX_MASK[_part_idx, _tex_idx] = np.uint64(1)
            _bit_pos += 1
        else:
            _bit_pos += 2


def _bc7_pca_endpoints_nd(vals, weights, n_iters=4):
    w_sum = np.maximum(weights.sum(axis=1, keepdims=True), 1e-6)
    mean = (vals * weights).sum(axis=1, keepdims=True) / w_sum
    centered = vals - mean
    w_centered = centered * weights

    c_dim = vals.shape[2]
    jitter = np.arange(1, c_dim + 1, dtype=np.float32)[None, :] * 1e-4
    active = weights[..., 0] > 0.0
    v_min = np.where(active[:, :, None], vals, np.inf).min(axis=1)
    v_max = np.where(active[:, :, None], vals, -np.inf).max(axis=1)
    v_min = np.where(np.isfinite(v_min), v_min, 0.0)
    v_max = np.where(np.isfinite(v_max), v_max, 0.0)

    axis = (v_max - v_min) + jitter
    norm = np.linalg.norm(axis, axis=1, keepdims=True)
    axis = axis / np.maximum(norm, 1e-6)

    fallback = np.zeros((1, c_dim), dtype=np.float32)
    fallback[0, 0] = 1.0
    for _ in range(n_iters):
        dots = (centered * axis[:, None, :]).sum(axis=2, keepdims=True)
        axis = (w_centered * dots).sum(axis=1)
        norm = np.linalg.norm(axis, axis=1, keepdims=True)
        axis = np.where(norm > 1e-6, axis / np.maximum(norm, 1e-6), fallback)

    proj = (centered * axis[:, None, :]).sum(axis=2)
    proj_min = np.where(active, proj, np.inf).min(axis=1, keepdims=True)
    proj_max = np.where(active, proj, -np.inf).max(axis=1, keepdims=True)
    proj_min = np.where(np.isfinite(proj_min), proj_min, 0.0)
    proj_max = np.where(np.isfinite(proj_max), proj_max, 0.0)

    e0 = np.clip(mean[:, 0, :] + axis * proj_min, 0.0, 255.0)
    e1 = np.clip(mean[:, 0, :] + axis * proj_max, 0.0, 255.0)
    return e0, e1


def _bc7_assign_indices_1d(vals, ch_weights, e0, e1, w_table_f):
    d = e1 - e0
    denom = (ch_weights * (d[:, None, :] ** 2)).sum(axis=2)
    num = (ch_weights * (vals - e0[:, None, :]) * d[:, None, :]).sum(axis=2)
    t = np.where(denom > 1e-6, num / np.maximum(denom, 1e-6), 0.0)
    t = np.clip(t, 0.0, 1.0)
    return np.abs(t[:, :, None] - w_table_f[None, None, :]).argmin(axis=2).astype(np.int32)


def _bc7_lsq_refine_endpoints(vals, ch_weights, idx, w_table_f, e0_fallback, e1_fallback):
    w = w_table_f[idx][:, :, None]
    u = 1.0 - w
    wu = ch_weights * u
    ww = ch_weights * w

    s_uu = (wu * u).sum(axis=1)
    s_uw = (wu * w).sum(axis=1)
    s_ww = (ww * w).sum(axis=1)
    b0 = (wu * vals).sum(axis=1)
    b1 = (ww * vals).sum(axis=1)

    det = s_uu * s_ww - s_uw * s_uw
    valid = det > 1e-3
    inv_det = np.where(valid, 1.0 / np.maximum(det, 1e-6), 0.0)

    e0_new = np.clip((s_ww * b0 - s_uw * b1) * inv_det, 0.0, 255.0)
    e1_new = np.clip((s_uu * b1 - s_uw * b0) * inv_det, 0.0, 255.0)
    return np.where(valid, e0_new, e0_fallback), np.where(valid, e1_new, e1_fallback)


def _bc7_pack_mode6(c0_7, c1_7, p0, p1, idx4):
    c0_7 = c0_7.astype(np.uint64).copy()
    c1_7 = c1_7.astype(np.uint64).copy()
    p0 = p0.astype(np.uint64).copy()
    p1 = p1.astype(np.uint64).copy()
    idx4 = idx4.astype(np.uint64).copy()

    swap = idx4[:, 0] >= 8
    if np.any(swap):
        c0_7[swap], c1_7[swap] = c1_7[swap].copy(), c0_7[swap].copy()
        p0[swap], p1[swap] = p1[swap].copy(), p0[swap].copy()
        idx4[swap] = np.uint64(15) - idx4[swap]

    lo = (
        np.uint64(64)
        | (c0_7[:, 0] << np.uint64(7))
        | (c1_7[:, 0] << np.uint64(14))
        | (c0_7[:, 1] << np.uint64(21))
        | (c1_7[:, 1] << np.uint64(28))
        | (c0_7[:, 2] << np.uint64(35))
        | (c1_7[:, 2] << np.uint64(42))
        | (c0_7[:, 3] << np.uint64(49))
        | (c1_7[:, 3] << np.uint64(56))
        | (p0 << np.uint64(63))
    )
    shifts = np.uint64(4) + np.arange(15, dtype=np.uint64) * np.uint64(4)
    hi = (
        p1
        | ((idx4[:, 0] & np.uint64(0x7)) << np.uint64(1))
        | np.bitwise_or.reduce(idx4[:, 1:] << shifts[None, :], axis=1)
    )
    return np.stack([lo, hi], axis=1)


def _bc7_pack_mode5_rot0(rgb0_7, rgb1_7, a0_8, a1_8, idx_c2, idx_a2):
    rgb0_7 = rgb0_7.astype(np.uint64).copy()
    rgb1_7 = rgb1_7.astype(np.uint64).copy()
    a0_8 = a0_8.astype(np.uint64).copy()
    a1_8 = a1_8.astype(np.uint64).copy()
    idx_c2 = idx_c2.astype(np.uint64).copy()
    idx_a2 = idx_a2.astype(np.uint64).copy()

    swap_c = idx_c2[:, 0] >= 2
    if np.any(swap_c):
        rgb0_7[swap_c], rgb1_7[swap_c] = rgb1_7[swap_c].copy(), rgb0_7[swap_c].copy()
        idx_c2[swap_c] = np.uint64(3) - idx_c2[swap_c]

    swap_a = idx_a2[:, 0] >= 2
    if np.any(swap_a):
        a0_8[swap_a], a1_8[swap_a] = a1_8[swap_a].copy(), a0_8[swap_a].copy()
        idx_a2[swap_a] = np.uint64(3) - idx_a2[swap_a]

    lo = (
        np.uint64(32)
        | (rgb0_7[:, 0] << np.uint64(8))
        | (rgb1_7[:, 0] << np.uint64(15))
        | (rgb0_7[:, 1] << np.uint64(22))
        | (rgb1_7[:, 1] << np.uint64(29))
        | (rgb0_7[:, 2] << np.uint64(36))
        | (rgb1_7[:, 2] << np.uint64(43))
        | (a0_8 << np.uint64(50))
        | ((a1_8 & np.uint64(0x3F)) << np.uint64(58))
    )
    shifts_c = np.uint64(3) + np.arange(15, dtype=np.uint64) * np.uint64(2)
    shifts_a = np.uint64(34) + np.arange(15, dtype=np.uint64) * np.uint64(2)
    hi = (
        (a1_8 >> np.uint64(6))
        | ((idx_c2[:, 0] & np.uint64(0x1)) << np.uint64(2))
        | np.bitwise_or.reduce(idx_c2[:, 1:] << shifts_c[None, :], axis=1)
        | ((idx_a2[:, 0] & np.uint64(0x1)) << np.uint64(33))
        | np.bitwise_or.reduce(idx_a2[:, 1:] << shifts_a[None, :], axis=1)
    )
    return np.stack([lo, hi], axis=1)


def _bc7_pack_mode4_rot0(idx_mode_scalar, rgb0_5, rgb1_5, a0_6, a1_6, idx2, idx3):
    rgb0_5 = rgb0_5.astype(np.uint64).copy()
    rgb1_5 = rgb1_5.astype(np.uint64).copy()
    a0_6 = a0_6.astype(np.uint64).copy()
    a1_6 = a1_6.astype(np.uint64).copy()
    idx2 = idx2.astype(np.uint64).copy()
    idx3 = idx3.astype(np.uint64).copy()

    swap2 = idx2[:, 0] >= 2
    if np.any(swap2):
        if idx_mode_scalar == 0:
            rgb0_5[swap2], rgb1_5[swap2] = rgb1_5[swap2].copy(), rgb0_5[swap2].copy()
        else:
            a0_6[swap2], a1_6[swap2] = a1_6[swap2].copy(), a0_6[swap2].copy()
        idx2[swap2] = np.uint64(3) - idx2[swap2]

    swap3 = idx3[:, 0] >= 4
    if np.any(swap3):
        if idx_mode_scalar == 0:
            a0_6[swap3], a1_6[swap3] = a1_6[swap3].copy(), a0_6[swap3].copy()
        else:
            rgb0_5[swap3], rgb1_5[swap3] = rgb1_5[swap3].copy(), rgb0_5[swap3].copy()
        idx3[swap3] = np.uint64(7) - idx3[swap3]

    s2 = np.uint64(1) + np.arange(15, dtype=np.uint64) * np.uint64(2)
    bits_idx2 = (idx2[:, 0] & np.uint64(0x1)) | np.bitwise_or.reduce(idx2[:, 1:] << s2[None, :], axis=1)

    s3 = np.uint64(2) + np.arange(15, dtype=np.uint64) * np.uint64(3)
    bits_idx3 = (idx3[:, 0] & np.uint64(0x3)) | np.bitwise_or.reduce(idx3[:, 1:] << s3[None, :], axis=1)

    lo = (
        np.uint64(16)
        | (np.uint64(idx_mode_scalar) << np.uint64(7))
        | (rgb0_5[:, 0] << np.uint64(8))
        | (rgb1_5[:, 0] << np.uint64(13))
        | (rgb0_5[:, 1] << np.uint64(18))
        | (rgb1_5[:, 1] << np.uint64(23))
        | (rgb0_5[:, 2] << np.uint64(28))
        | (rgb1_5[:, 2] << np.uint64(33))
        | (a0_6 << np.uint64(38))
        | (a1_6 << np.uint64(44))
        | ((bits_idx2 & np.uint64(0x3FFF)) << np.uint64(50))
    )
    hi = (bits_idx2 >> np.uint64(14)) | (bits_idx3 << np.uint64(17))
    return np.stack([lo, hi], axis=1)


def _bc7_pack_mode3(part, ep_rgb7, p_bits, idx2):
    part_i = part.astype(np.int32)
    ep = ep_rgb7.astype(np.uint64).copy()
    pb = p_bits.astype(np.uint64).copy()
    idx = idx2.astype(np.uint64).copy()
    m_cnt = part_i.shape[0]
    m_mask = _BC7_PART2_MASK[part_i]

    s0 = idx[:, 0] >= 2
    if np.any(s0):
        ep[s0, 0], ep[s0, 1] = ep[s0, 1].copy(), ep[s0, 0].copy()
        pb[s0, 0], pb[s0, 1] = pb[s0, 1].copy(), pb[s0, 0].copy()
        idx = np.where(s0[:, None] & (~m_mask), np.uint64(3) - idx, idx)

    anc1 = _BC7_ANCHOR2[part_i]
    s1 = idx[np.arange(m_cnt), anc1] >= 2
    if np.any(s1):
        ep[s1, 2], ep[s1, 3] = ep[s1, 3].copy(), ep[s1, 2].copy()
        pb[s1, 2], pb[s1, 3] = pb[s1, 3].copy(), pb[s1, 2].copy()
        idx = np.where(s1[:, None] & m_mask, np.uint64(3) - idx, idx)

    vals12 = ep.transpose((0, 2, 1)).reshape((m_cnt, 12))
    lo = np.uint64(8) | (part.astype(np.uint64) << np.uint64(4))
    for k in range(7):
        lo |= vals12[:, k] << np.uint64(10 + k * 7)
    lo |= (vals12[:, 7] & np.uint64(0x1F)) << np.uint64(59)

    hi = vals12[:, 7] >> np.uint64(5)
    for k in range(8, 12):
        hi |= vals12[:, k] << np.uint64(10 + k * 7 - 64)
    hi |= (
        (pb[:, 0] << np.uint64(30))
        | (pb[:, 1] << np.uint64(31))
        | (pb[:, 2] << np.uint64(32))
        | (pb[:, 3] << np.uint64(33))
    )
    hi |= np.bitwise_or.reduce((idx & _BC7_P2_IDX_MASK[part_i]) << _BC7_P2_HI_SHIFTS[part_i], axis=1)
    return np.stack([lo, hi], axis=1)


def _bc7_pack_mode7(part, ep_rgba5, p_bits, idx2):
    part_i = part.astype(np.int32)
    ep = ep_rgba5.astype(np.uint64).copy()
    pb = p_bits.astype(np.uint64).copy()
    idx = idx2.astype(np.uint64).copy()
    m_cnt = part_i.shape[0]
    m_mask = _BC7_PART2_MASK[part_i]

    s0 = idx[:, 0] >= 2
    if np.any(s0):
        ep[s0, 0], ep[s0, 1] = ep[s0, 1].copy(), ep[s0, 0].copy()
        pb[s0, 0], pb[s0, 1] = pb[s0, 1].copy(), pb[s0, 0].copy()
        idx = np.where(s0[:, None] & (~m_mask), np.uint64(3) - idx, idx)

    anc1 = _BC7_ANCHOR2[part_i]
    s1 = idx[np.arange(m_cnt), anc1] >= 2
    if np.any(s1):
        ep[s1, 2], ep[s1, 3] = ep[s1, 3].copy(), ep[s1, 2].copy()
        pb[s1, 2], pb[s1, 3] = pb[s1, 3].copy(), pb[s1, 2].copy()
        idx = np.where(s1[:, None] & m_mask, np.uint64(3) - idx, idx)

    vals16 = ep.transpose((0, 2, 1)).reshape((m_cnt, 16))
    lo = np.uint64(128) | (part.astype(np.uint64) << np.uint64(8))
    for k in range(10):
        lo |= vals16[:, k] << np.uint64(14 + k * 5)

    hi = np.zeros(m_cnt, dtype=np.uint64)
    for k in range(10, 16):
        hi |= vals16[:, k] << np.uint64(14 + k * 5 - 64)
    hi |= (
        (pb[:, 0] << np.uint64(30))
        | (pb[:, 1] << np.uint64(31))
        | (pb[:, 2] << np.uint64(32))
        | (pb[:, 3] << np.uint64(33))
    )
    hi |= np.bitwise_or.reduce((idx & _BC7_P2_IDX_MASK[part_i]) << _BC7_P2_HI_SHIFTS[part_i], axis=1)
    return np.stack([lo, hi], axis=1)


def _bc7_select_top_partitions(vals, k=3):
    centered = vals - vals.mean(axis=1, keepdims=True)
    sum1 = np.einsum("pi,mic->mpc", _BC7_PART2_F, centered)
    scores = (sum1 ** 2).sum(axis=2) * _BC7_PART2_INV_N[None, :]
    return np.argsort(scores, axis=1)[:, -k:]


def _bc7_fit_mode3_subset(rgb_s, w_rgb_s, mask_bool):
    w_m = np.where(mask_bool[:, :, None], w_rgb_s, 0.0)
    pca_w = mask_bool[:, :, None].astype(np.float32)
    e0_f, e1_f = _bc7_pca_endpoints_nd(rgb_s, pca_w, n_iters=4)
    idx_f = _bc7_assign_indices_1d(rgb_s, w_m, e0_f, e1_f, _BC7_W2_F)
    e0_f, e1_f = _bc7_lsq_refine_endpoints(rgb_s, w_m, idx_f, _BC7_W2_F, e0_f, e1_f)

    m_cnt = rgb_s.shape[0]
    best_e = np.full(m_cnt, np.inf, dtype=np.float32)
    best_c0 = np.zeros((m_cnt, 3), dtype=np.int32)
    best_c1 = np.zeros((m_cnt, 3), dtype=np.int32)
    best_p0 = np.zeros(m_cnt, dtype=np.int32)
    best_p1 = np.zeros(m_cnt, dtype=np.int32)
    best_idx = np.zeros((m_cnt, 16), dtype=np.int32)

    for p0_v, p1_v in ((0, 0), (0, 1), (1, 0), (1, 1)):
        c0 = np.clip(np.rint((e0_f - p0_v) * 0.5), 0.0, 127.0).astype(np.int32)
        c1 = np.clip(np.rint((e1_f - p1_v) * 0.5), 0.0, 127.0).astype(np.int32)
        q0 = ((c0 << 1) | p0_v).astype(np.float32)
        q1 = ((c1 << 1) | p1_v).astype(np.float32)
        idx = _bc7_assign_indices_1d(rgb_s, w_m, q0, q1, _BC7_W2_F)
        w2 = _BC7_W2[idx]
        rec = (((64 - w2[:, :, None]) * q0[:, None, :].astype(np.int32) + w2[:, :, None] * q1[:, None, :].astype(np.int32) + 32) >> 6).astype(np.float32)
        err = (w_m * ((rec - rgb_s) ** 2)).sum(axis=(1, 2))
        imp = err < best_e
        if np.any(imp):
            best_e[imp] = err[imp]
            best_c0[imp] = c0[imp]
            best_c1[imp] = c1[imp]
            best_p0[imp] = p0_v
            best_p1[imp] = p1_v
            best_idx[imp] = idx[imp]

    return best_c0, best_c1, best_p0, best_p1, best_idx, best_e


def _bc7_fit_mode7_subset(rgba_s, w_4_s, pca_w_s, mask_bool):
    w_m = np.where(mask_bool[:, :, None], w_4_s, 0.0)
    pw_m = np.where(mask_bool[:, :, None], pca_w_s, 0.0)
    e0_f, e1_f = _bc7_pca_endpoints_nd(rgba_s, pw_m, n_iters=4)
    idx_f = _bc7_assign_indices_1d(rgba_s, w_m, e0_f, e1_f, _BC7_W2_F)
    e0_f, e1_f = _bc7_lsq_refine_endpoints(rgba_s, w_m, idx_f, _BC7_W2_F, e0_f, e1_f)

    m_cnt = rgba_s.shape[0]
    best_e = np.full(m_cnt, np.inf, dtype=np.float32)
    best_c0 = np.zeros((m_cnt, 4), dtype=np.int32)
    best_c1 = np.zeros((m_cnt, 4), dtype=np.int32)
    best_p0 = np.zeros(m_cnt, dtype=np.int32)
    best_p1 = np.zeros(m_cnt, dtype=np.int32)
    best_idx = np.zeros((m_cnt, 16), dtype=np.int32)

    for p0_v, p1_v in ((0, 0), (0, 1), (1, 0), (1, 1)):
        c0 = np.clip(np.rint((e0_f * (63.0 / 255.0) - p0_v) * 0.5), 0.0, 31.0).astype(np.int32)
        c1 = np.clip(np.rint((e1_f * (63.0 / 255.0) - p1_v) * 0.5), 0.0, 31.0).astype(np.int32)
        v0_6 = (c0 << 1) | p0_v
        v1_6 = (c1 << 1) | p1_v
        q0 = ((v0_6 << 2) | (v0_6 >> 4)).astype(np.float32)
        q1 = ((v1_6 << 2) | (v1_6 >> 4)).astype(np.float32)
        idx = _bc7_assign_indices_1d(rgba_s, w_m, q0, q1, _BC7_W2_F)
        w2 = _BC7_W2[idx]
        rec = (((64 - w2[:, :, None]) * q0[:, None, :].astype(np.int32) + w2[:, :, None] * q1[:, None, :].astype(np.int32) + 32) >> 6).astype(np.float32)
        err = (w_m * ((rec - rgba_s) ** 2)).sum(axis=(1, 2))
        imp = err < best_e
        if np.any(imp):
            best_e[imp] = err[imp]
            best_c0[imp] = c0[imp]
            best_c1[imp] = c1[imp]
            best_p0[imp] = p0_v
            best_p1[imp] = p1_v
            best_idx[imp] = idx[imp]

    return best_c0, best_c1, best_p0, best_p1, best_idx, best_e


def encode_bc7_level(rgba_u8):
    h, w, _ = rgba_u8.shape
    if h < 4 or w < 4 or (h % 4) != 0 or (w % 4) != 0:
        ph = max(4, ((h + 3) // 4) * 4)
        pw = max(4, ((w + 3) // 4) * 4)
        pad = np.zeros((ph, pw, 4), dtype=np.uint8)
        pad[:h, :w] = rgba_u8
        if h < ph:
            pad[h:, :w] = rgba_u8[h - 1 : h, :w]
        if w < pw:
            pad[:, w:] = pad[:, w - 1 : w]
        rgba_u8 = pad
        h, w, _ = rgba_u8.shape

    bh, bw = h // 4, w // 4
    blks_u8 = rgba_u8.reshape((bh, 4, bw, 4, 4)).transpose((0, 2, 1, 3, 4)).reshape((-1, 16, 4))
    n_total = blks_u8.shape[0]

    out_words = np.zeros((n_total, 2), dtype=np.uint64)
    out_words[:, 0] = np.uint64(64)

    has_fg = (blks_u8[:, :, 3] > 0).any(axis=1)
    if not np.any(has_fg):
        return out_words.tobytes()

    active_idx = np.nonzero(has_fg)[0]
    blks = blks_u8[active_idx].astype(np.float32)
    n = blks.shape[0]

    alpha = blks[:, :, 3]
    rgb = blks[:, :, :3]

    a_sum = np.maximum(alpha.sum(axis=1, keepdims=True), 1.0)
    fg_rgb_mean = (rgb * alpha[:, :, None]).sum(axis=1) / a_sum
    fg_mask = alpha > 0.0
    rgb_clean = np.where(fg_mask[:, :, None], rgb, fg_rgb_mean[:, None, :])
    rgba_clean = np.concatenate([rgb_clean, alpha[:, :, None]], axis=-1)

    w_rgb_tex = np.where(fg_mask[:, :, None], 0.25 + 0.75 * (alpha[:, :, None] * (1.0 / 255.0)), 0.02).astype(np.float32)
    w_rgb_3 = np.broadcast_to(w_rgb_tex, (n, 16, 3)).copy()
    w_a_1 = np.full((n, 16, 1), 2.0, dtype=np.float32)
    ch_weights_4 = np.concatenate([w_rgb_3, w_a_1], axis=-1)
    pca_w_4 = np.where(fg_mask[:, :, None], 1.0, 0.25).astype(np.float32)

    e0_4, e1_4 = _bc7_pca_endpoints_nd(rgba_clean, pca_w_4, n_iters=4)
    for _ in range(2):
        idx4_f = _bc7_assign_indices_1d(rgba_clean, ch_weights_4, e0_4, e1_4, _BC7_W4_F)
        e0_4, e1_4 = _bc7_lsq_refine_endpoints(rgba_clean, ch_weights_4, idx4_f, _BC7_W4_F, e0_4, e1_4)

    best_err = np.full(n, np.inf, dtype=np.float32)
    best_words = np.zeros((n, 2), dtype=np.uint64)

    for p0_val, p1_val in ((0, 0), (0, 1), (1, 0), (1, 1)):
        c0_7 = np.clip(np.rint((e0_4 - p0_val) * 0.5), 0.0, 127.0).astype(np.int32)
        c1_7 = np.clip(np.rint((e1_4 - p1_val) * 0.5), 0.0, 127.0).astype(np.int32)
        e0_q = ((c0_7 << 1) | p0_val).astype(np.float32)
        e1_q = ((c1_7 << 1) | p1_val).astype(np.float32)

        idx4 = _bc7_assign_indices_1d(rgba_clean, ch_weights_4, e0_q, e1_q, _BC7_W4_F)
        w4 = _BC7_W4[idx4]
        recon = (((64 - w4[:, :, None]) * e0_q[:, None, :].astype(np.int32) + w4[:, :, None] * e1_q[:, None, :].astype(np.int32) + 32) >> 6).astype(np.float32)
        err = (ch_weights_4 * ((recon - rgba_clean) ** 2)).sum(axis=(1, 2))

        improve = err < best_err
        if np.any(improve):
            best_err[improve] = err[improve]
            p0_arr = np.full(improve.sum(), p0_val, dtype=np.uint64)
            p1_arr = np.full(improve.sum(), p1_val, dtype=np.uint64)
            best_words[improve] = _bc7_pack_mode6(c0_7[improve], c1_7[improve], p0_arr, p1_arr, idx4[improve])

    a_min = alpha.min(axis=1)
    a_max = alpha.max(axis=1)
    need_sep = (a_max > a_min) & (best_err > 4.0)
    if np.any(need_sep):
        sub_idx = np.nonzero(need_sep)[0]
        rgb_s = rgb_clean[sub_idx]
        alpha_s = alpha[sub_idx]
        rgba_s = rgba_clean[sub_idx]
        w_rgb_s = w_rgb_3[sub_idx]
        w_4_s = ch_weights_4[sub_idx]
        pca_w_s = pca_w_4[sub_idx]

        rgb0_f, rgb1_f = _bc7_pca_endpoints_nd(rgb_s, pca_w_s, n_iters=4)

        idx_c2_f = _bc7_assign_indices_1d(rgb_s, w_rgb_s, rgb0_f, rgb1_f, _BC7_W2_F)
        rgb0_m5, rgb1_m5 = _bc7_lsq_refine_endpoints(rgb_s, w_rgb_s, idx_c2_f, _BC7_W2_F, rgb0_f, rgb1_f)

        rgb0_7 = np.clip(np.rint(rgb0_m5 * (127.0 / 255.0)), 0.0, 127.0).astype(np.int32)
        rgb1_7 = np.clip(np.rint(rgb1_m5 * (127.0 / 255.0)), 0.0, 127.0).astype(np.int32)
        e0_rgb5 = ((rgb0_7 << 1) | (rgb0_7 >> 6)).astype(np.float32)
        e1_rgb5 = ((rgb1_7 << 1) | (rgb1_7 >> 6)).astype(np.float32)
        idx_c2 = _bc7_assign_indices_1d(rgb_s, w_rgb_s, e0_rgb5, e1_rgb5, _BC7_W2_F)

        a0_f = a_min[sub_idx, None]
        a1_f = a_max[sub_idx, None]
        w_a_s = w_a_1[sub_idx]
        idx_a2_f = _bc7_assign_indices_1d(alpha_s[:, :, None], w_a_s, a0_f, a1_f, _BC7_W2_F)
        a0_m5, a1_m5 = _bc7_lsq_refine_endpoints(alpha_s[:, :, None], w_a_s, idx_a2_f, _BC7_W2_F, a0_f, a1_f)
        a0_8 = np.clip(np.rint(a0_m5[:, 0]), 0.0, 255.0).astype(np.int32)
        a1_8 = np.clip(np.rint(a1_m5[:, 0]), 0.0, 255.0).astype(np.int32)
        idx_a2 = _bc7_assign_indices_1d(alpha_s[:, :, None], w_a_s, a0_8[:, None].astype(np.float32), a1_8[:, None].astype(np.float32), _BC7_W2_F)

        wc5 = _BC7_W2[idx_c2]
        wa5 = _BC7_W2[idx_a2]
        rec_rgb5 = ((64 - wc5[:, :, None]) * e0_rgb5[:, None, :].astype(np.int32) + wc5[:, :, None] * e1_rgb5[:, None, :].astype(np.int32) + 32) >> 6
        rec_a5 = ((64 - wa5) * a0_8[:, None] + wa5 * a1_8[:, None] + 32) >> 6
        rec5 = np.concatenate([rec_rgb5, rec_a5[:, :, None]], axis=-1).astype(np.float32)
        err5 = (w_4_s * ((rec5 - rgba_s) ** 2)).sum(axis=(1, 2))

        imp5 = err5 < best_err[sub_idx]
        if np.any(imp5):
            win = sub_idx[imp5]
            best_err[win] = err5[imp5]
            best_words[win] = _bc7_pack_mode5_rot0(
                rgb0_7[imp5], rgb1_7[imp5], a0_8[imp5], a1_8[imp5], idx_c2[imp5], idx_a2[imp5]
            )

        rgb0_5 = np.clip(np.rint(rgb0_m5 * (31.0 / 255.0)), 0.0, 31.0).astype(np.int32)
        rgb1_5 = np.clip(np.rint(rgb1_m5 * (31.0 / 255.0)), 0.0, 31.0).astype(np.int32)
        e0_rgb4 = ((rgb0_5 << 3) | (rgb0_5 >> 2)).astype(np.float32)
        e1_rgb4 = ((rgb1_5 << 3) | (rgb1_5 >> 2)).astype(np.float32)
        idx_c2_m4 = _bc7_assign_indices_1d(rgb_s, w_rgb_s, e0_rgb4, e1_rgb4, _BC7_W2_F)

        idx_a3_f = _bc7_assign_indices_1d(alpha_s[:, :, None], w_a_s, a0_f, a1_f, _BC7_W3_F)
        a0_m4, a1_m4 = _bc7_lsq_refine_endpoints(alpha_s[:, :, None], w_a_s, idx_a3_f, _BC7_W3_F, a0_f, a1_f)
        a0_6 = np.clip(np.rint(a0_m4[:, 0] * (63.0 / 255.0)), 0.0, 63.0).astype(np.int32)
        a1_6 = np.clip(np.rint(a1_m4[:, 0] * (63.0 / 255.0)), 0.0, 63.0).astype(np.int32)
        e0_a4 = ((a0_6 << 2) | (a0_6 >> 4)).astype(np.float32)
        e1_a4 = ((a1_6 << 2) | (a1_6 >> 4)).astype(np.float32)
        idx_a3_m4 = _bc7_assign_indices_1d(alpha_s[:, :, None], w_a_s, e0_a4[:, None], e1_a4[:, None], _BC7_W3_F)

        wc4_0 = _BC7_W2[idx_c2_m4]
        wa4_0 = _BC7_W3[idx_a3_m4]
        rec_rgb4_0 = ((64 - wc4_0[:, :, None]) * e0_rgb4[:, None, :].astype(np.int32) + wc4_0[:, :, None] * e1_rgb4[:, None, :].astype(np.int32) + 32) >> 6
        rec_a4_0 = ((64 - wa4_0) * e0_a4[:, None].astype(np.int32) + wa4_0 * e1_a4[:, None].astype(np.int32) + 32) >> 6
        rec4_0 = np.concatenate([rec_rgb4_0, rec_a4_0[:, :, None]], axis=-1).astype(np.float32)
        err4_0 = (w_4_s * ((rec4_0 - rgba_s) ** 2)).sum(axis=(1, 2))

        imp4_0 = err4_0 < best_err[sub_idx]
        if np.any(imp4_0):
            win = sub_idx[imp4_0]
            best_err[win] = err4_0[imp4_0]
            best_words[win] = _bc7_pack_mode4_rot0(
                0, rgb0_5[imp4_0], rgb1_5[imp4_0], a0_6[imp4_0], a1_6[imp4_0], idx_c2_m4[imp4_0], idx_a3_m4[imp4_0]
            )

        idx_c3_f = _bc7_assign_indices_1d(rgb_s, w_rgb_s, rgb0_f, rgb1_f, _BC7_W3_F)
        rgb0_m4b, rgb1_m4b = _bc7_lsq_refine_endpoints(rgb_s, w_rgb_s, idx_c3_f, _BC7_W3_F, rgb0_f, rgb1_f)
        rgb0_5b = np.clip(np.rint(rgb0_m4b * (31.0 / 255.0)), 0.0, 31.0).astype(np.int32)
        rgb1_5b = np.clip(np.rint(rgb1_m4b * (31.0 / 255.0)), 0.0, 31.0).astype(np.int32)
        e0_rgb4b = ((rgb0_5b << 3) | (rgb0_5b >> 2)).astype(np.float32)
        e1_rgb4b = ((rgb1_5b << 3) | (rgb1_5b >> 2)).astype(np.float32)
        idx_c3_m4 = _bc7_assign_indices_1d(rgb_s, w_rgb_s, e0_rgb4b, e1_rgb4b, _BC7_W3_F)

        a0_6b = np.clip(np.rint(a0_m5[:, 0] * (63.0 / 255.0)), 0.0, 63.0).astype(np.int32)
        a1_6b = np.clip(np.rint(a1_m5[:, 0] * (63.0 / 255.0)), 0.0, 63.0).astype(np.int32)
        e0_a4b = ((a0_6b << 2) | (a0_6b >> 4)).astype(np.float32)
        e1_a4b = ((a1_6b << 2) | (a1_6b >> 4)).astype(np.float32)
        idx_a2_m4 = _bc7_assign_indices_1d(alpha_s[:, :, None], w_a_s, e0_a4b[:, None], e1_a4b[:, None], _BC7_W2_F)

        wc4_1 = _BC7_W3[idx_c3_m4]
        wa4_1 = _BC7_W2[idx_a2_m4]
        rec_rgb4_1 = ((64 - wc4_1[:, :, None]) * e0_rgb4b[:, None, :].astype(np.int32) + wc4_1[:, :, None] * e1_rgb4b[:, None, :].astype(np.int32) + 32) >> 6
        rec_a4_1 = ((64 - wa4_1) * e0_a4b[:, None].astype(np.int32) + wa4_1 * e1_a4b[:, None].astype(np.int32) + 32) >> 6
        rec4_1 = np.concatenate([rec_rgb4_1, rec_a4_1[:, :, None]], axis=-1).astype(np.float32)
        err4_1 = (w_4_s * ((rec4_1 - rgba_s) ** 2)).sum(axis=(1, 2))

        imp4_1 = err4_1 < best_err[sub_idx]
        if np.any(imp4_1):
            win = sub_idx[imp4_1]
            best_err[win] = err4_1[imp4_1]
            best_words[win] = _bc7_pack_mode4_rot0(
                1, rgb0_5b[imp4_1], rgb1_5b[imp4_1], a0_6b[imp4_1], a1_6b[imp4_1], idx_a2_m4[imp4_1], idx_c3_m4[imp4_1]
            )

    need_p2_opaque = (a_min == 255.0) & (best_err > 48.0)
    if np.any(need_p2_opaque):
        sub_o = np.nonzero(need_p2_opaque)[0]
        rgb_o = rgb_clean[sub_o]
        w_rgb_o = w_rgb_3[sub_o]
        top_parts = _bc7_select_top_partitions(rgb_o, k=3)

        for k_col in range(top_parts.shape[1]):
            part_k = top_parts[:, k_col]
            m1 = _BC7_PART2_MASK[part_k]
            m0 = ~m1
            c0, c1, p0, p1, idx_s0, err_s0 = _bc7_fit_mode3_subset(rgb_o, w_rgb_o, m0)
            c2, c3, p2, p3, idx_s1, err_s1 = _bc7_fit_mode3_subset(rgb_o, w_rgb_o, m1)
            tot_err = err_s0 + err_s1
            imp = tot_err < best_err[sub_o]
            if np.any(imp):
                win = sub_o[imp]
                best_err[win] = tot_err[imp]
                ep_all = np.stack([c0[imp], c1[imp], c2[imp], c3[imp]], axis=1)
                pb_all = np.stack([p0[imp], p1[imp], p2[imp], p3[imp]], axis=1)
                idx_comb = np.where(m1[imp], idx_s1[imp], idx_s0[imp])
                best_words[win] = _bc7_pack_mode3(part_k[imp], ep_all, pb_all, idx_comb)

    need_p2_alpha = (a_min < 255.0) & (best_err > 64.0)
    if np.any(need_p2_alpha):
        sub_a = np.nonzero(need_p2_alpha)[0]
        rgba_a = rgba_clean[sub_a]
        w_4_a = ch_weights_4[sub_a]
        pw_a = pca_w_4[sub_a]
        top_parts_a = _bc7_select_top_partitions(rgba_a * np.sqrt(w_4_a), k=3)

        for k_col in range(top_parts_a.shape[1]):
            part_k = top_parts_a[:, k_col]
            m1 = _BC7_PART2_MASK[part_k]
            m0 = ~m1
            c0, c1, p0, p1, idx_s0, err_s0 = _bc7_fit_mode7_subset(rgba_a, w_4_a, pw_a, m0)
            c2, c3, p2, p3, idx_s1, err_s1 = _bc7_fit_mode7_subset(rgba_a, w_4_a, pw_a, m1)
            tot_err = err_s0 + err_s1
            imp = tot_err < best_err[sub_a]
            if np.any(imp):
                win = sub_a[imp]
                best_err[win] = tot_err[imp]
                ep_all = np.stack([c0[imp], c1[imp], c2[imp], c3[imp]], axis=1)
                pb_all = np.stack([p0[imp], p1[imp], p2[imp], p3[imp]], axis=1)
                idx_comb = np.where(m1[imp], idx_s1[imp], idx_s0[imp])
                best_words[win] = _bc7_pack_mode7(part_k[imp], ep_all, pb_all, idx_comb)

    out_words[active_idx] = best_words
    return out_words.tobytes()


def write_bc7_dds(filepath, rgba_top_down_u8, generate_mipmaps=True):
    h, w, _ = rgba_top_down_u8.shape
    mips = []
    curr = rgba_top_down_u8

    while True:
        mips.append(encode_bc7_level(curr))
        if not generate_mipmaps or (curr.shape[0] == 1 and curr.shape[1] == 1):
            break
        curr = downsample_2x_premult(curr)

    mip_count = len(mips)
    pitch_linear = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16
    flags = 0xA1007 if mip_count > 1 else 0x81007
    caps1 = 0x401008 if mip_count > 1 else 0x1000

    hdr = struct.pack(
        "<4s7I44s2I4s5I5I",
        b"DDS ",
        124,
        flags,
        h,
        w,
        pitch_linear,
        0,
        mip_count,
        b"\x00" * 44,
        32,
        0x4,
        b"DX10",
        0,
        0,
        0,
        0,
        0,
        caps1,
        0,
        0,
        0,
        0,
    )
    dx10 = struct.pack(
        "<5I",
        98,
        3,
        0,
        1,
        0,
    )

    with open(filepath, "wb") as f:
        f.write(hdr)
        f.write(dx10)
        for m in mips:
            f.write(m)


def write_rgba_png(filepath, rgba_top_down_u8):
    h, w, _ = rgba_top_down_u8.shape
    raw_rows = np.empty((h, w * 4 + 1), dtype=np.uint8)
    raw_rows[:, 0] = 0
    raw_rows[:, 1:] = rgba_top_down_u8.reshape((h, w * 4))
    compressed = zlib.compress(raw_rows.tobytes(), level=6)

    def _chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", compressed)
        + _chunk(b"IEND", b"")
    )
    with open(filepath, "wb") as f:
        f.write(png_bytes)


def write_rgba_tga(filepath, rgba_top_down_u8):
    h, w, _ = rgba_top_down_u8.shape
    rgba_bu = rgba_top_down_u8[::-1, :, :]
    bgra = np.empty_like(rgba_bu)
    bgra[..., 0] = rgba_bu[..., 2]
    bgra[..., 1] = rgba_bu[..., 1]
    bgra[..., 2] = rgba_bu[..., 0]
    bgra[..., 3] = rgba_bu[..., 3]

    header = struct.pack(
        "<BBBHHBHHHHBB",
        0,
        0,
        2,
        0,
        0,
        0,
        0,
        0,
        w,
        h,
        32,
        0x08,
    )

    footer = struct.pack("<II18s", 0, 0, b"TRUEVISION-XFILE.\x00")

    with open(filepath, "wb") as f:
        f.write(header)
        f.write(bgra.tobytes())
        f.write(footer)


_PREVIEW_COLL = None
_PREVIEW_KEY = ""
_PREVIEW_COUNTER = 0
_TEMP_PREVIEW_PATH = None

_LAST_RENDER = {
    "rgba_td_u8": None,
    "resolution": 0,
    "elapsed_sec": 0.0,
    "object_count": 0,
}


def ensure_preview_collection():
    global _PREVIEW_COLL
    if _PREVIEW_COLL is None:
        _PREVIEW_COLL = bpy.utils.previews.new()
    return _PREVIEW_COLL


def has_rendered_result():
    return _LAST_RENDER["rgba_td_u8"] is not None


def get_last_render_data():
    return _LAST_RENDER


def _make_checkerboard_composite(rgba_u8, tile_size=12):
    h, w, _ = rgba_u8.shape
    yy = (np.arange(h)[:, None] // tile_size) % 2
    xx = (np.arange(w)[None, :] // tile_size) % 2
    checker = np.where((yy ^ xx) == 0, 58.0, 92.0).astype(np.float32)[..., None]

    fg = rgba_u8[..., :3].astype(np.float32)
    alpha = rgba_u8[..., 3:4].astype(np.float32) / 255.0
    comp_rgb = fg * alpha + checker * (1.0 - alpha)
    alpha_opaque = np.full((h, w, 1), 255, dtype=np.uint8)
    return np.concatenate(
        [np.clip(np.rint(comp_rgb), 0, 255).astype(np.uint8), alpha_opaque],
        axis=-1,
    )


def refresh_ui_preview_thumbnail(show_checkerboard=False):
    global _PREVIEW_KEY, _PREVIEW_COUNTER, _TEMP_PREVIEW_PATH

    rgba = _LAST_RENDER["rgba_td_u8"]
    if rgba is None:
        return

    thumb = rgba
    while thumb.shape[0] > 256 and thumb.shape[1] > 256:
        thumb = downsample_2x_premult(thumb)

    if show_checkerboard:
        thumb = _make_checkerboard_composite(thumb, tile_size=12)

    old_temp = _TEMP_PREVIEW_PATH
    fd, new_temp = tempfile.mkstemp(prefix="x4_icon_ui_prev_", suffix=".png")
    os.close(fd)
    write_rgba_png(new_temp, thumb)
    _TEMP_PREVIEW_PATH = new_temp

    if old_temp and os.path.exists(old_temp):
        try:
            os.remove(old_temp)
        except OSError:
            pass

    pcoll = ensure_preview_collection()
    pcoll.clear()
    _PREVIEW_COUNTER += 1
    _PREVIEW_KEY = f"icon_prev_{_PREVIEW_COUNTER}"
    pcoll.load(_PREVIEW_KEY, new_temp, "IMAGE", force_reload=True)

    try:
        old_img = bpy.data.images.get(PREVIEW_IMAGE_NAME)
        if old_img is not None:
            bpy.data.images.remove(old_img)
        fd_ie, ie_temp = tempfile.mkstemp(prefix="x4_icon_ie_", suffix=".png")
        os.close(fd_ie)
        try:
            write_rgba_png(ie_temp, rgba)
            img = bpy.data.images.load(ie_temp)
            img.name = PREVIEW_IMAGE_NAME
            img.pack()
        finally:
            if os.path.exists(ie_temp):
                try:
                    os.remove(ie_temp)
                except OSError:
                    pass
    except Exception:
        pass

    wm = getattr(bpy.context, "window_manager", None)
    if wm is not None:
        for win in wm.windows:
            if win.screen:
                for area in win.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()


def store_rendered_result(rgba_td_u8, elapsed_sec, object_count, show_checkerboard=False):
    _LAST_RENDER["rgba_td_u8"] = rgba_td_u8.copy()
    _LAST_RENDER["resolution"] = int(rgba_td_u8.shape[0])
    _LAST_RENDER["elapsed_sec"] = float(elapsed_sec)
    _LAST_RENDER["object_count"] = int(object_count)
    refresh_ui_preview_thumbnail(show_checkerboard=show_checkerboard)


def get_preview_icon_id():
    if _PREVIEW_COLL is None or not _PREVIEW_KEY or _PREVIEW_KEY not in _PREVIEW_COLL:
        return 0
    return _PREVIEW_COLL[_PREVIEW_KEY].icon_id


def cleanup_previews():
    global _PREVIEW_COLL, _PREVIEW_KEY, _TEMP_PREVIEW_PATH
    if _PREVIEW_COLL is not None:
        try:
            bpy.utils.previews.remove(_PREVIEW_COLL)
        except Exception:
            pass
        _PREVIEW_COLL = None
    _PREVIEW_KEY = ""

    if _TEMP_PREVIEW_PATH and os.path.exists(_TEMP_PREVIEW_PATH):
        try:
            os.remove(_TEMP_PREVIEW_PATH)
        except OSError:
            pass
        _TEMP_PREVIEW_PATH = None


def is_lod0_mesh(obj):
    if obj is None or obj.type != "MESH" or obj.data is None:
        return False
    if len(obj.data.vertices) == 0:
        return False
    if obj.get("x4_is_preview") or obj.name.startswith("_x4_icon_temp_"):
        return False

    name = obj.name
    if _RE_HIGHER_LOD.search(name):
        return False
    if _RE_WRECK.search(name):
        return False
    if _RE_COLLISION.search(name):
        return False

    cols = [c.name.lower() for c in obj.users_collection]
    if cols and all(c in _EXCLUDED_COLLECTIONS for c in cols):
        return False

    return True


def should_include_by_default(obj):
    nl = obj.name.lower()
    for tok in _SKIP_DEFAULT_NAME_TOKENS:
        if tok in nl:
            return False

    mat_names = [
        slot.material.name.lower()
        for slot in obj.material_slots
        if slot.material is not None
    ]
    if mat_names and all(any(t in m for t in _SKIP_DEFAULT_MAT_TOKENS) for m in mat_names):
        return False

    return True


def _lod0_sort_key(obj):
    nl = obj.name.lower()
    if nl.startswith("part_main"):
        prio = 0
    elif nl.startswith("part_"):
        prio = 1
    elif nl.startswith("detail_"):
        prio = 2
    elif nl.startswith("anim_"):
        prio = 3
    elif nl.startswith("fx_"):
        prio = 5
    else:
        prio = 4
    return (prio, nl)


def collect_scene_lod0_objects(scene):
    objs = [o for o in scene.objects if is_lod0_mesh(o)]
    objs.sort(key=_lod0_sort_key)
    return objs


_LAST_SCENE_SIGNATURE = {}


def compute_scene_lod0_signature(scene):
    if scene is None:
        return ()
    names = [o.name for o in scene.objects if is_lod0_mesh(o)]
    names.sort()
    return tuple(names)


def sync_lod0_list(scene, reset_defaults=False):
    if scene is None or not hasattr(scene, "x4_preview_settings"):
        return 0

    settings = scene.x4_preview_settings
    lod0_objs = collect_scene_lod0_objects(scene)

    prev_states = {}
    if not reset_defaults:
        for item in settings.items:
            prev_states[item.obj_name] = bool(item.include)

    prev_active_name = ""
    if 0 <= settings.active_index < len(settings.items):
        prev_active_name = settings.items[settings.active_index].obj_name

    settings.items.clear()
    new_active_idx = 0

    for idx, obj in enumerate(lod0_objs):
        item = settings.items.add()
        item.obj_name = obj.name
        if not reset_defaults and obj.name in prev_states:
            item.include = prev_states[obj.name]
        else:
            item.include = should_include_by_default(obj)
        if obj.name == prev_active_name:
            new_active_idx = idx

    settings.active_index = min(new_active_idx, max(0, len(settings.items) - 1))
    _LAST_SCENE_SIGNATURE[scene.as_pointer()] = compute_scene_lod0_signature(scene)
    return len(lod0_objs)


def maybe_auto_sync_scene(scene):
    if scene is None or not hasattr(scene, "x4_preview_settings"):
        return
    ptr = scene.as_pointer()
    sig = compute_scene_lod0_signature(scene)
    settings = scene.x4_preview_settings
    current_list_sig = tuple(sorted(it.obj_name for it in settings.items))
    if _LAST_SCENE_SIGNATURE.get(ptr) != sig or current_list_sig != sig:
        sync_lod0_list(scene, reset_defaults=False)


def _on_preview_checker_update(self, _context):
    if has_rendered_result():
        refresh_ui_preview_thumbnail(show_checkerboard=self.preview_checkerboard)


def _on_export_formats_update(self, _context):
    if not self.export_formats:
        self.export_formats = {"DDS"}


def get_primary_extension(settings):
    fmts = settings.export_formats
    if "DDS" in fmts:
        return ".dds"
    if "PNG" in fmts:
        return ".png"
    if "TGA" in fmts:
        return ".tga"
    return ".dds"


def get_filter_glob(settings):
    fmts = settings.export_formats
    globs = []
    if "DDS" in fmts:
        globs.append("*.dds")
    if "PNG" in fmts:
        globs.append("*.png")
    if "TGA" in fmts:
        globs.append("*.tga")
    return ";".join(globs) if globs else "*.dds;*.png;*.tga"


class X4_PG_PreviewObjectItem(bpy.types.PropertyGroup):
    obj_name: StringProperty(
        name="Object Name",
        default="",
    )
    include: BoolProperty(
        name="Include in Icon",
        description="Include this LOD0 object when rendering the icon",
        default=True,
    )


class X4_PG_PreviewSettings(bpy.types.PropertyGroup):
    items: CollectionProperty(type=X4_PG_PreviewObjectItem)
    active_index: IntProperty(name="Active Item", default=0)

    lighting_preset: EnumProperty(
        name="Preset",
        description="Studio lighting, reflection dome, and material preset",
        items=[
            (
                "STANDARD",
                "Standard (Default)",
                "Bright neutral studio lighting calibrated to standard X4 ship icons",
            ),
            (
                "BORON",
                "Boron (Deep Sea / Upgrades)",
                "Softer studio lighting with crisp glossy reflections matched to Egosoft Boron upgrade icons",
            ),
        ],
        default="STANDARD",
    )

    resolution: EnumProperty(
        name="Resolution",
        description="Target output resolution of the rendered icon",
        items=[
            ("256", "256 x 256", "256 x 256 pixels"),
            ("512", "512 x 512", "512 x 512 pixels"),
            ("1024", "1024 x 1024", "1024 x 1024 pixels"),
        ],
        default="256",
    )

    export_formats: EnumProperty(
        name="Output Format",
        description="Select output file format (Shift+Click to enable multiple formats simultaneously)",
        items=[
            ("DDS", "DDS", "X4 DirectDraw Surface (.dds, BC7)"),
            ("PNG", "PNG", "Portable Network Graphics (.png, 32-bit RGBA transparent)"),
            ("TGA", "TGA", "Truevision Targa (.tga, 32-bit RGBA uncompressed)"),
        ],
        options={"ENUM_FLAG"},
        default={"DDS"},
        update=_on_export_formats_update,
    )

    dds_mipmaps: BoolProperty(
        name="Generate DDS Mipmaps",
        description="Generate a full mipmap chain matching vanilla X4 icons (recommended)",
        default=True,
    )

    supersampling: BoolProperty(
        name="2x Supersampling (Anti-Aliasing)",
        description="Render internally at 2x resolution and downsample with alpha weighting (ideal for thin antennas and crisp edges)",
        default=True,
    )

    samples: IntProperty(
        name="Cycles Samples",
        description="Number of raytracing samples per internal pixel",
        default=32,
        min=8,
        max=512,
    )

    use_denoising: BoolProperty(
        name="Denoising (OpenImageDenoise)",
        description="Remove glossy noise on metallic hull plates while preserving albedo and normal details",
        default=True,
    )

    paint_mode: EnumProperty(
        name="Paint Mode",
        description="Control how X4 paintmod and multimat hull colors are shaded during icon rendering",
        items=[
            (
                "AUTO",
                "Auto (Vanilla White if Unpainted)",
                "Automatically apply the neutral white/grayscale X4 icon style (including multimat materials) when no paintmod is active",
            ),
            (
                "NEUTRAL",
                "Force Neutral White (Vanilla Style)",
                "Always render X4 paintmod masks and multimat colors in the neutral black/white X4 icon style",
            ),
            (
                "GRAYSCALE",
                "Force Black & White (All Materials)",
                "Force all hull and multimat base colors to pure black and white while preserving reflections and glow",
            ),
            (
                "SCENE",
                "Unchanged (Scene Materials)",
                "Render all materials and vertex colors exactly as currently set up in the scene",
            ),
        ],
        default="AUTO",
    )

    light_intensity: FloatProperty(
        name="Light Intensity",
        description="Overall brightness multiplier for the studio lighting rig",
        default=1.0,
        min=0.1,
        soft_max=3.0,
        max=10.0,
    )

    margin_pct: FloatProperty(
        name="Border Margin (%)",
        description="Padding around the ship as a percentage of image size (11.5% matches X4 reference icons)",
        default=DEFAULT_MARGIN_PCT,
        min=1.0,
        max=35.0,
        subtype="PERCENTAGE",
    )

    cam_rx_deg: FloatProperty(
        name="Camera Tilt X (°)",
        description="Camera X Euler angle (55° equals a 35° elevated top-down view matching X4)",
        default=DEFAULT_CAM_RX_DEG,
        min=0.0,
        max=90.0,
    )

    cam_rz_deg: FloatProperty(
        name="Camera Yaw Z (°)",
        description="Camera Z Euler angle (-145° points the ship bow toward bottom-left matching X4)",
        default=DEFAULT_CAM_RZ_DEG,
        min=-180.0,
        max=180.0,
    )

    cam_lens_mm: FloatProperty(
        name="Focal Length (mm)",
        description="Perspective focal length on a 36 mm sensor (50 mm matches X4 reference icons)",
        default=DEFAULT_CAM_LENS_MM,
        min=18.0,
        max=200.0,
    )

    use_backface_culling: BoolProperty(
        name="Backface Culling",
        description="Respect material Backface Culling settings in Cycles so inward-facing single-sided surfaces (such as interior cockpit glass) are invisible from outside",
        default=True,
    )

    use_scene_lights: BoolProperty(
        name="Include Scene Lights",
        description="When disabled (recommended), imported ship point/box lights are hidden during rendering to avoid colored light pools",
        default=False,
    )

    show_advanced: BoolProperty(
        name="Camera & Render Details",
        description="Show or hide advanced camera angle, focal length, and sampling settings",
        default=False,
    )

    preview_checkerboard: BoolProperty(
        name="Alpha Checkerboard",
        description="Display a checkerboard backdrop behind the sidebar preview to inspect transparency (does not affect saved files)",
        default=False,
        update=_on_preview_checker_update,
    )

    preview_scale: FloatProperty(
        name="Preview Size",
        description="Display scale of the preview image inside the sidebar",
        default=9.5,
        min=4.0,
        max=16.0,
    )

    last_filepath: StringProperty(
        name="Last Save Path",
        default="",
        subtype="FILE_PATH",
    )

    last_render_info: StringProperty(
        name="Last Render Status",
        default="",
    )


def _iter_layer_collections(layer_col):
    yield layer_col
    for child in layer_col.children:
        yield from _iter_layer_collections(child)


def _find_collection_ancestors(root_layer_col, target_col_names, path=()):
    found = set()
    cur_path = path + (root_layer_col,)
    if root_layer_col.collection.name in target_col_names:
        found.update(cur_path)
    for child in root_layer_col.children:
        found.update(_find_collection_ancestors(child, target_col_names, cur_path))
    return found


def _extract_world_vertices(context, objects):
    depsgraph = context.evaluated_depsgraph_get()
    chunks = []

    for obj in objects:
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = None
        try:
            mesh = eval_obj.to_mesh()
            if mesh is not None and len(mesh.vertices) > 0:
                co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
                mesh.vertices.foreach_get("co", co)
                co = co.reshape((-1, 3))
                mw = np.array(eval_obj.matrix_world, dtype=np.float32)
                chunks.append(co @ mw[:3, :3].T + mw[:3, 3])
        except Exception:
            pass
        finally:
            if mesh is not None:
                try:
                    eval_obj.to_mesh_clear()
                except Exception:
                    pass

        if not chunks and obj.data is not None and len(obj.data.vertices) > 0:
            co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
            obj.data.vertices.foreach_get("co", co)
            co = co.reshape((-1, 3))
            mw = np.array(obj.matrix_world, dtype=np.float32)
            chunks.append(co @ mw[:3, :3].T + mw[:3, 3])

    if not chunks:
        return None
    return np.concatenate(chunks, axis=0)


def compute_icon_camera_transform(
    world_verts, rx_deg, rz_deg, lens_mm, margin_pct, use_sphere_framing=False
):
    rot = Euler((math.radians(rx_deg), 0.0, math.radians(rz_deg)), "XYZ")
    r_mat = rot.to_matrix()
    r_np = np.array(r_mat, dtype=np.float32)

    bbox_min = world_verts.min(axis=0)
    bbox_max = world_verts.max(axis=0)
    target = 0.5 * (bbox_min + bbox_max)

    vc = (world_verts - target) @ r_np
    radius = float(np.linalg.norm(vc, axis=1).max())
    if radius < 1e-4:
        radius = 1.0

    tan_half = 18.0 / max(lens_mm, 1.0)
    margin_frac = max(0.01, min(0.40, margin_pct / 100.0))
    target_ndc_span = 2.0 * (1.0 - 2.0 * margin_frac)
    half_fov = math.atan(tan_half)

    if use_sphere_framing:
        ref_fill = 1.0 - 2.0 * (DEFAULT_MARGIN_PCT / 100.0)
        cur_fill = max(0.20, 1.0 - 2.0 * margin_frac)
        sphere_scale = ref_fill / cur_fill
        dist = (radius / max(math.sin(half_fov), 1e-3)) * 1.095 * sphere_scale

        shift_x = 0.0
        shift_y = 0.0
        for _ in range(6):
            z_depth = np.maximum(dist - vc[:, 2], radius * 0.05)
            xp = (vc[:, 0] - shift_x) / (z_depth * tan_half)
            yp = (vc[:, 1] - shift_y) / (z_depth * tan_half)
            cx_ndc = 0.5 * float(xp.min() + xp.max())
            cy_ndc = 0.5 * float(yp.min() + yp.max())
            shift_x += cx_ndc * dist * tan_half * 0.75
            shift_y += (cy_ndc - (-0.16)) * dist * tan_half * 0.75

            span = max(float(xp.max() - xp.min()), float(yp.max() - yp.min()), 1e-5)
            if span > target_ndc_span:
                dist *= span / target_ndc_span
    else:
        dist = (radius / max(math.sin(half_fov), 1e-3)) * 1.08

        shift_x = 0.0
        shift_y = 0.0
        for _ in range(8):
            vc_shifted_x = vc[:, 0] - shift_x
            vc_shifted_y = vc[:, 1] - shift_y
            z_depth = np.maximum(dist - vc[:, 2], radius * 0.05)
            xp = vc_shifted_x / (z_depth * tan_half)
            yp = vc_shifted_y / (z_depth * tan_half)

            span_x = float(xp.max() - xp.min())
            span_y = float(yp.max() - yp.min())
            span = max(span_x, span_y, 1e-5)
            dist *= span / target_ndc_span

            z_depth = np.maximum(dist - vc[:, 2], radius * 0.05)
            xp = vc_shifted_x / (z_depth * tan_half)
            yp = vc_shifted_y / (z_depth * tan_half)
            max_limit = 1.0 - margin_frac * 0.65

            if xp.max() > max_limit:
                shift_x += float(xp.max() - max_limit) * dist * tan_half * 0.8
            elif xp.min() < -max_limit:
                shift_x += float(xp.min() + max_limit) * dist * tan_half * 0.8

            if yp.max() > max_limit:
                shift_y += float(yp.max() - max_limit) * dist * tan_half * 0.8
            elif yp.min() < -max_limit:
                shift_y += float(yp.min() + max_limit) * dist * tan_half * 0.8

    target_vec = Vector(target.tolist()) + (r_mat @ Vector((shift_x, shift_y, 0.0)))
    cam_dir = r_mat @ Vector((0.0, 0.0, 1.0))
    cam_loc = target_vec + cam_dir * dist

    clip_start = max(0.01, (dist - radius) * 0.15)
    clip_end = max(100.0, (dist + radius) * 4.0)
    return cam_loc, rot, clip_start, clip_end, target_vec, dist


def _suggest_default_filename(scene, ext):
    xml_path = getattr(scene, "x4_current_xml_path", "") or ""
    if xml_path:
        stem = os.path.splitext(os.path.basename(xml_path))[0]
        if stem:
            if not stem.lower().endswith("_macro"):
                stem = f"{stem}_macro"
            return stem + ext

    if bpy.data.filepath:
        stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0]
        if stem:
            if not stem.lower().endswith("_macro"):
                stem = f"{stem}_macro"
            return stem + ext

    return f"ship_icon_macro{ext}"


def _build_boron_studio_world(name, cam_rot, light_mult=1.0):
    wrld = bpy.data.worlds.new(name)
    wrld.use_nodes = True
    nt = wrld.node_tree
    nodes = nt.nodes
    links = nt.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = light_mult
    links.new(bg.outputs["Background"], out.inputs["Surface"])

    geom = nodes.new("ShaderNodeNewGeometry")
    r_mat = cam_rot.to_matrix()
    r_inv = r_mat.transposed()

    cx = nodes.new("ShaderNodeVectorMath")
    cx.operation = "DOT_PRODUCT"
    cx.inputs[1].default_value = tuple(r_inv[0])
    links.new(geom.outputs["Position"], cx.inputs[0])

    cy = nodes.new("ShaderNodeVectorMath")
    cy.operation = "DOT_PRODUCT"
    cy.inputs[1].default_value = tuple(r_inv[1])
    links.new(geom.outputs["Position"], cy.inputs[0])

    cz = nodes.new("ShaderNodeVectorMath")
    cz.operation = "DOT_PRODUCT"
    cz.inputs[1].default_value = tuple(r_inv[2])
    links.new(geom.outputs["Position"], cz.inputs[0])

    cam_vec = nodes.new("ShaderNodeCombineXYZ")
    links.new(cx.outputs["Value"], cam_vec.inputs["X"])
    links.new(cy.outputs["Value"], cam_vec.inputs["Y"])
    links.new(cz.outputs["Value"], cam_vec.inputs["Z"])

    up_dir = Vector((-0.08, 0.28, 0.95)).normalized()
    dot_up = nodes.new("ShaderNodeVectorMath")
    dot_up.operation = "DOT_PRODUCT"
    dot_up.inputs[1].default_value = tuple(up_dir)
    links.new(cam_vec.outputs["Vector"], dot_up.inputs[0])

    mad_up = nodes.new("ShaderNodeMath")
    mad_up.operation = "MULTIPLY_ADD"
    mad_up.use_clamp = True
    mad_up.inputs[1].default_value = 0.72
    mad_up.inputs[2].default_value = 0.38
    links.new(dot_up.outputs["Value"], mad_up.inputs[0])

    sq_x = nodes.new("ShaderNodeMath")
    sq_x.operation = "MULTIPLY"
    links.new(cx.outputs["Value"], sq_x.inputs[0])
    links.new(cx.outputs["Value"], sq_x.inputs[1])

    lat_boost = nodes.new("ShaderNodeMath")
    lat_boost.operation = "MULTIPLY_ADD"
    lat_boost.inputs[1].default_value = 1.05
    lat_boost.inputs[2].default_value = 1.0
    links.new(sq_x.outputs[0], lat_boost.inputs[0])

    env_weight = nodes.new("ShaderNodeMath")
    env_weight.operation = "MULTIPLY"
    links.new(mad_up.outputs[0], env_weight.inputs[0])
    links.new(lat_boost.outputs[0], env_weight.inputs[1])

    noise_neb = nodes.new("ShaderNodeTexNoise")
    noise_neb.inputs["Scale"].default_value = 5.4
    noise_neb.inputs["Detail"].default_value = 6.0
    noise_neb.inputs["Roughness"].default_value = 0.68
    links.new(cam_vec.outputs["Vector"], noise_neb.inputs["Vector"])

    mr_neb = nodes.new("ShaderNodeMapRange")
    mr_neb.clamp = True
    mr_neb.inputs["From Min"].default_value = 0.545
    mr_neb.inputs["From Max"].default_value = 0.74
    mr_neb.inputs["To Min"].default_value = 0.0
    mr_neb.inputs["To Max"].default_value = 1.0
    links.new(noise_neb.outputs["Fac"], mr_neb.inputs["Value"])

    mul_neb = nodes.new("ShaderNodeMath")
    mul_neb.operation = "MULTIPLY"
    links.new(mr_neb.outputs["Result"], mul_neb.inputs[0])
    links.new(env_weight.outputs[0], mul_neb.inputs[1])

    sc_neb = nodes.new("ShaderNodeVectorMath")
    sc_neb.operation = "SCALE"
    sc_neb.inputs[0].default_value = (18.5, 22.0, 25.5)
    links.new(mul_neb.outputs[0], sc_neb.inputs["Scale"])

    vor_star = nodes.new("ShaderNodeTexVoronoi")
    vor_star.voronoi_dimensions = "3D"
    vor_star.feature = "F1"
    vor_star.inputs["Scale"].default_value = 26.0
    vor_star.inputs["Randomness"].default_value = 1.0
    links.new(cam_vec.outputs["Vector"], vor_star.inputs["Vector"])

    mr_star = nodes.new("ShaderNodeMapRange")
    mr_star.clamp = True
    mr_star.inputs["From Min"].default_value = 0.0
    mr_star.inputs["From Max"].default_value = 0.19
    mr_star.inputs["To Min"].default_value = 1.0
    mr_star.inputs["To Max"].default_value = 0.0
    links.new(vor_star.outputs["Distance"], mr_star.inputs["Value"])

    pw_star = nodes.new("ShaderNodeMath")
    pw_star.operation = "POWER"
    pw_star.inputs[1].default_value = 2.8
    links.new(mr_star.outputs["Result"], pw_star.inputs[0])

    mul_star = nodes.new("ShaderNodeMath")
    mul_star.operation = "MULTIPLY"
    links.new(pw_star.outputs[0], mul_star.inputs[0])
    links.new(mad_up.outputs[0], mul_star.inputs[1])

    sc_star = nodes.new("ShaderNodeVectorMath")
    sc_star.operation = "SCALE"
    sc_star.inputs[0].default_value = (15.5, 17.0, 18.5)
    links.new(mul_star.outputs[0], sc_star.inputs["Scale"])

    v_floor = nodes.new("ShaderNodeCombineXYZ")
    v_floor.inputs[0].default_value = 0.014
    v_floor.inputs[1].default_value = 0.018
    v_floor.inputs[2].default_value = 0.020

    add1 = nodes.new("ShaderNodeVectorMath")
    add1.operation = "ADD"
    links.new(v_floor.outputs["Vector"], add1.inputs[0])
    links.new(sc_neb.outputs["Vector"], add1.inputs[1])

    add2 = nodes.new("ShaderNodeVectorMath")
    add2.operation = "ADD"
    links.new(add1.outputs["Vector"], add2.inputs[0])
    links.new(sc_star.outputs["Vector"], add2.inputs[1])

    lp = nodes.new("ShaderNodeLightPath")
    sc_diff = nodes.new("ShaderNodeVectorMath")
    sc_diff.operation = "SCALE"
    sc_diff.inputs[0].default_value = (4.8, 6.2, 7.2)
    links.new(mad_up.outputs[0], sc_diff.inputs["Scale"])

    add_diff = nodes.new("ShaderNodeVectorMath")
    add_diff.operation = "ADD"
    links.new(add2.outputs["Vector"], add_diff.inputs[0])
    links.new(sc_diff.outputs["Vector"], add_diff.inputs[1])

    mix_lp = nodes.new("ShaderNodeMix")
    mix_lp.data_type = "RGBA"
    mix_lp.blend_type = "MIX"
    links.new(lp.outputs["Is Diffuse Ray"], mix_lp.inputs[0])
    links.new(add2.outputs["Vector"], mix_lp.inputs[6])
    links.new(add_diff.outputs["Vector"], mix_lp.inputs[7])

    links.new(mix_lp.outputs[2], bg.inputs["Color"])
    return wrld


def _should_cull_backfaces_in_cycles(mat):
    x4_bm = (mat.get("x4_blendmode") or "").upper()
    if "TWOSIDED" in x4_bm or "ADDITIVE" in x4_bm or "SCREEN" in x4_bm:
        return False
    if mat.get("x4_shader"):
        return bool(getattr(mat, "use_backface_culling", True))
    mnl = mat.name.lower()
    if any(
        tok in mnl
        for tok in ("thruster", "flame", "lightcone", "trail", "exhaust", "modetrim", "chair_ui")
    ):
        return False
    return True


def _collect_empty_tex_nodes(node_tree, visited_trees, out_nodes):
    if node_tree is None or node_tree in visited_trees:
        return
    visited_trees.add(node_tree)

    for nd in node_tree.nodes:
        if nd.type == "TEX_IMAGE" and nd.image is None:
            if any(sock.links for sock in nd.outputs):
                out_nodes.append(nd)
        elif nd.type == "GROUP" and nd.node_tree is not None:
            _collect_empty_tex_nodes(nd.node_tree, visited_trees, out_nodes)


def _apply_temp_paintmod_overrides(
    objects, paint_mode, lighting_preset="STANDARD", use_backface_culling=True
):
    saved = {}
    is_boron_preset = lighting_preset == "BORON"

    any_scene_pm_active = False
    for obj in objects:
        for slot in obj.material_slots:
            m = slot.material
            if m is not None and m.use_nodes and m.node_tree is not None:
                pm_nd = m.node_tree.nodes.get("PM_Active")
                if (
                    pm_nd is not None
                    and len(pm_nd.outputs) > 0
                    and float(pm_nd.outputs[0].default_value) >= 0.5
                ):
                    any_scene_pm_active = True
                    break
        if any_scene_pm_active:
            break

    empty_tex_nodes = []
    visited_trees = set()
    visited_mats = set()
    modified_mm_trees = set()
    for obj in objects:
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or not mat.use_nodes or mat in visited_mats:
                continue
            visited_mats.add(mat)
            _collect_empty_tex_nodes(mat.node_tree, visited_trees, empty_tex_nodes)

            nodes = mat.node_tree.nodes
            links = mat.node_tree.links
            node_backup = {}
            temp_nodes_added = []
            links_to_restore = []
            sub_links_to_restore = []
            sub_temp_nodes_added = []

            mnl = mat.name.lower()
            x4_shd = mat.get("x4_shader") or ""
            x4_bm = (mat.get("x4_blendmode") or "").upper()
            is_boron_mat = x4_shd in ("p2_complex_boron", "p2_complex_boron_animglow")
            is_proj_mat = x4_shd in ("p2_complex_projection", "p1_complex_projection")
            is_multimat = "multimat" in mnl or x4_shd in ("p2_multimat", "p1_multimat")
            bsdf_nd = next((n for n in nodes if n.type == "BSDF_PRINCIPLED"), None)

            if is_boron_mat and nodes.get("Boron_Iridescence") is None:
                gamma_nd = nodes.get("Global_Gamma_Tweak")
                if gamma_nd is not None and "Gamma" in gamma_nd.inputs:
                    node_backup[("in", "Global_Gamma_Tweak", "Gamma")] = float(
                        gamma_nd.inputs["Gamma"].default_value
                    )
                    gamma_nd.inputs["Gamma"].default_value = 1.0

                sat_nd = nodes.get("Global_Sat_Tweak")
                if sat_nd is not None and "Saturation" in sat_nd.inputs:
                    node_backup[("in", "Global_Sat_Tweak", "Saturation")] = float(
                        sat_nd.inputs["Saturation"].default_value
                    )
                    sat_nd.inputs["Saturation"].default_value = 1.0

                sm_nd = nodes.get("Global_Smooth_Scale")
                if sm_nd is not None and len(sm_nd.inputs) > 1:
                    node_backup[("node_ref_idx", sm_nd, 1)] = float(sm_nd.inputs[1].default_value)
                    sm_nd.inputs[1].default_value = 1.0

                mt_nd = nodes.get("Global_Metal_Scale")
                if mt_nd is not None and len(mt_nd.inputs) > 1:
                    node_backup[("node_ref_idx", mt_nd, 1)] = float(mt_nd.inputs[1].default_value)
                    mt_nd.inputs[1].default_value = 1.0

                if bsdf_nd is not None:
                    spec_key = (
                        "Specular IOR Level"
                        if "Specular IOR Level" in bsdf_nd.inputs
                        else ("Specular" if "Specular" in bsdf_nd.inputs else None)
                    )
                    if spec_key:
                        node_backup[("node_ref_in", bsdf_nd, spec_key)] = float(
                            bsdf_nd.inputs[spec_key].default_value
                        )
                        bsdf_nd.inputs[spec_key].default_value = 0.5

                for nd in nodes:
                    if nd.type == "HUE_SAT" and nd.name != "Global_Sat_Tweak" and "Hue" in nd.inputs:
                        cur_h = float(nd.inputs["Hue"].default_value)
                        if abs(cur_h - 0.35) < 0.05:
                            node_backup[("node_ref_in", nd, "Hue")] = cur_h
                            nd.inputs["Hue"].default_value = 0.65
                        elif abs(cur_h - 0.50) >= 1e-4:
                            node_backup[("node_ref_in", nd, "Hue")] = cur_h
                            nd.inputs["Hue"].default_value = (1.0 - cur_h) % 1.0
                    elif nd.type == "BUMP":
                        cur_b_str = float(nd.inputs["Strength"].default_value)
                        cur_b_dst = float(nd.inputs["Distance"].default_value)
                        if cur_b_dst < 0.05:
                            node_backup[("node_ref_in", nd, "Strength")] = cur_b_str
                            node_backup[("node_ref_in", nd, "Distance")] = cur_b_dst
                            nd.inputs["Strength"].default_value = 0.50
                            nd.inputs["Distance"].default_value = 0.12
                    elif nd.type == "TEX_IMAGE" and nd.image is not None:
                        img_nl = nd.image.name.lower()
                        if (
                            "gradient" in img_nl
                            and "_diff" in img_nl
                            and nd.image.colorspace_settings.name != "sRGB"
                        ):
                            node_backup[("img_cs", nd.image)] = nd.image.colorspace_settings.name
                            nd.image.colorspace_settings.name = "sRGB"

            if is_proj_mat and (mat.blend_method == "CLIP" or "ALPHA1" in x4_bm):
                gamma_nd = nodes.get("Global_Gamma_Tweak")
                if gamma_nd is not None and "Gamma" in gamma_nd.inputs:
                    cur_g = float(gamma_nd.inputs["Gamma"].default_value)
                    if abs(cur_g - 1.0) > 1e-4:
                        node_backup[("in", "Global_Gamma_Tweak", "Gamma")] = cur_g
                        gamma_nd.inputs["Gamma"].default_value = 1.0

            if (
                bsdf_nd is not None
                and "Alpha" in bsdf_nd.inputs
                and bsdf_nd.inputs["Alpha"].links
                and (is_proj_mat or "ALPHA1" in x4_bm or mat.blend_method == "CLIP")
            ):
                orig_a_sock = bsdf_nd.inputs["Alpha"].links[0].from_socket
                if orig_a_sock.node.type != "MATH" or orig_a_sock.node.operation != "GREATER_THAN":
                    gt_nd = nodes.new("ShaderNodeMath")
                    gt_nd.name = "_X4_Temp_AlphaClip"
                    gt_nd.operation = "GREATER_THAN"
                    gt_nd.inputs[1].default_value = 0.5
                    temp_nodes_added.append(gt_nd)
                    links_to_restore.append((bsdf_nd.inputs["Alpha"], orig_a_sock))
                    links.new(orig_a_sock, gt_nd.inputs[0])
                    links.new(gt_nd.outputs[0], bsdf_nd.inputs["Alpha"])

            if (
                is_boron_mat
                and bsdf_nd is not None
                and bsdf_nd.inputs["Base Color"].links
                and nodes.get("X4_Vertex_AO") is None
                and nodes.get("Boron_AO_Fallback") is None
            ):
                orig_col_sock = bsdf_nd.inputs["Base Color"].links[0].from_socket
                ao_nd = nodes.new("ShaderNodeAmbientOcclusion")
                ao_nd.name = "_X4_Temp_AO"
                ao_nd.samples = 4
                ao_nd.inputs["Distance"].default_value = 2.2
                if bsdf_nd.inputs["Normal"].links:
                    links.new(bsdf_nd.inputs["Normal"].links[0].from_socket, ao_nd.inputs["Normal"])

                pw_ao = nodes.new("ShaderNodeMath")
                pw_ao.name = "_X4_Temp_AO_Pow"
                pw_ao.operation = "POWER"
                pw_ao.use_clamp = True
                pw_ao.inputs[1].default_value = 2.0
                links.new(ao_nd.outputs["AO"], pw_ao.inputs[0])

                m_ao = nodes.new("ShaderNodeMix")
                m_ao.name = "_X4_Temp_AO_Mul"
                m_ao.data_type = "RGBA"
                m_ao.blend_type = "MULTIPLY"
                m_ao.inputs[0].default_value = 1.0
                links.new(orig_col_sock, m_ao.inputs[6])
                links.new(pw_ao.outputs[0], m_ao.inputs[7])

                temp_nodes_added.extend([ao_nd, pw_ao, m_ao])
                links_to_restore.append((bsdf_nd.inputs["Base Color"], orig_col_sock))
                links.new(m_ao.outputs[2], bsdf_nd.inputs["Base Color"])

            if is_boron_preset and is_boron_mat and bsdf_nd is not None:
                if "Emission Strength" in bsdf_nd.inputs:
                    cur_em = float(bsdf_nd.inputs["Emission Strength"].default_value)
                    has_clamped_glow = nodes.get("Glow_ColorMatrix") is not None
                    if "hullpattern" in mat.name.lower():
                        target_em = 0.30 if has_clamped_glow else 0.09
                    else:
                        target_em = 0.88 if has_clamped_glow else 0.45
                    node_backup[("node_ref_in", bsdf_nd, "Emission Strength")] = cur_em
                    bsdf_nd.inputs["Emission Strength"].default_value = cur_em * target_em

            apply_neutral_white = False
            if paint_mode in ("NEUTRAL", "GRAYSCALE"):
                apply_neutral_white = True
            elif paint_mode == "AUTO" and not is_boron_preset:
                pm_active_nd = nodes.get("PM_Active")
                if pm_active_nd is not None:
                    if float(pm_active_nd.outputs[0].default_value) < 0.5:
                        apply_neutral_white = True
                elif is_multimat and not any_scene_pm_active:
                    apply_neutral_white = True

            force_base_bw = (paint_mode == "GRAYSCALE") or (is_multimat and apply_neutral_white)

            pm_active = nodes.get("PM_Active")
            if apply_neutral_white and pm_active is not None:
                value_node_names = (
                    "PM_Active",
                    "PM_Has_Hue",
                    "PM_Hue_XML",
                    "PM_Sat_Shift",
                    "PM_Val_Shift",
                    "PM_Metalness",
                    "PM_Smoothness",
                )
                for n_name in value_node_names:
                    nd = nodes.get(n_name)
                    if nd is not None and len(nd.outputs) > 0:
                        node_backup[("out", n_name)] = float(nd.outputs[0].default_value)

                gamma_node = nodes.get("Global_Gamma_Tweak")
                if gamma_node is not None and "Gamma" in gamma_node.inputs:
                    if ("in", "Global_Gamma_Tweak", "Gamma") not in node_backup:
                        node_backup[("in", "Global_Gamma_Tweak", "Gamma")] = float(
                            gamma_node.inputs["Gamma"].default_value
                        )

                sat_node = nodes.get("Global_Sat_Tweak")
                if sat_node is not None and "Saturation" in sat_node.inputs:
                    if ("in", "Global_Sat_Tweak", "Saturation") not in node_backup:
                        node_backup[("in", "Global_Sat_Tweak", "Saturation")] = float(
                            sat_node.inputs["Saturation"].default_value
                        )

                pm_active.outputs[0].default_value = 1.0
                if "PM_Has_Hue" in nodes:
                    nodes["PM_Has_Hue"].outputs[0].default_value = 0.0
                if "PM_Hue_XML" in nodes:
                    nodes["PM_Hue_XML"].outputs[0].default_value = 0.0
                if "PM_Sat_Shift" in nodes:
                    nodes["PM_Sat_Shift"].outputs[0].default_value = -1.0
                if "PM_Val_Shift" in nodes:
                    nodes["PM_Val_Shift"].outputs[0].default_value = 1.55
                if "PM_Metalness" in nodes:
                    nodes["PM_Metalness"].outputs[0].default_value = -0.25
                if "PM_Smoothness" in nodes:
                    nodes["PM_Smoothness"].outputs[0].default_value = -0.15
                if gamma_node is not None and "Gamma" in gamma_node.inputs:
                    gamma_node.inputs["Gamma"].default_value = 1.0
                if sat_node is not None and "Saturation" in sat_node.inputs:
                    sat_node.inputs["Saturation"].default_value = 1.0

            if is_multimat:
                mm_grp = next(
                    (
                        n
                        for n in nodes
                        if n.type == "GROUP"
                        and n.node_tree is not None
                        and "multimat" in n.node_tree.name.lower()
                    ),
                    None,
                )
                if mm_grp is not None:
                    mm_nt = mm_grp.node_tree
                    missing_ao = False
                    for m_obj in objects:
                        me = getattr(m_obj, "data", None)
                        if me is not None and any(s.material == mat for s in m_obj.material_slots):
                            has_ao = (
                                hasattr(me, "color_attributes") and "ao" in me.color_attributes
                            ) or (
                                hasattr(me, "vertex_colors") and "ao" in me.vertex_colors
                            )
                            if not has_ao:
                                missing_ao = True
                                break
                    if missing_ao and mm_nt not in modified_mm_trees:
                        m20 = mm_nt.nodes.get("Mix.020")
                        if (
                            m20 is not None
                            and len(m20.inputs) > 0
                            and float(m20.inputs[0].default_value) > 0.0
                        ):
                            node_backup[("node_ref_idx", m20, 0)] = float(
                                m20.inputs[0].default_value
                            )
                            m20.inputs[0].default_value = 0.0

                    if apply_neutral_white and mm_nt not in modified_mm_trees:
                        modified_mm_trees.add(mm_nt)
                        pm_grp = next(
                            (
                                n
                                for n in mm_nt.nodes
                                if n.type == "GROUP"
                                and n.node_tree is not None
                                and n.node_tree.name.lower().startswith("paintmod")
                            ),
                            None,
                        )
                        if pm_grp is not None:
                            mm_pm_targets = {
                                "hue": 0.0,
                                "brightness": 1.55,
                                "saturation": -1.0,
                                "metal": -0.25,
                                "smooth": -0.15,
                            }
                            for idx, inp in enumerate(pm_grp.inputs):
                                if inp.name in mm_pm_targets and not inp.links:
                                    dv = getattr(inp, "default_value", None)
                                    if isinstance(dv, (int, float)):
                                        node_backup[("node_ref_idx", pm_grp, idx)] = float(dv)
                                        inp.default_value = mm_pm_targets[inp.name]

                        for col_nd in list(mm_nt.nodes):
                            is_col_attr = (
                                col_nd.type == "ATTRIBUTE"
                                and getattr(col_nd, "attribute_name", "") == "col"
                            ) or (
                                col_nd.type == "VERTEX_COLOR"
                                and getattr(col_nd, "layer_name", "") == "col"
                            )
                            if is_col_attr and "Color" in col_nd.outputs and col_nd.outputs["Color"].links:
                                orig_col_out = col_nd.outputs["Color"]
                                dst_sockets = [lk.to_socket for lk in list(orig_col_out.links)]
                                hsv_col = mm_nt.nodes.new("ShaderNodeHueSaturation")
                                hsv_col.name = "_X4_Temp_MM_Col_BW"
                                hsv_col.inputs["Hue"].default_value = 0.5
                                hsv_col.inputs["Saturation"].default_value = 0.0
                                hsv_col.inputs["Value"].default_value = 1.0
                                hsv_col.inputs["Fac"].default_value = 1.0
                                sub_temp_nodes_added.append((mm_nt, hsv_col))
                                for dst_sock in dst_sockets:
                                    sub_links_to_restore.append((mm_nt, dst_sock, orig_col_out))
                                mm_nt.links.new(orig_col_out, hsv_col.inputs["Color"])
                                for dst_sock in dst_sockets:
                                    mm_nt.links.new(hsv_col.outputs["Color"], dst_sock)

                        mm_bsdf = next(
                            (n for n in mm_nt.nodes if n.type == "BSDF_PRINCIPLED"),
                            None,
                        )
                        if (
                            mm_bsdf is not None
                            and "Base Color" in mm_bsdf.inputs
                            and mm_bsdf.inputs["Base Color"].links
                        ):
                            orig_mm_base = mm_bsdf.inputs["Base Color"].links[0].from_socket
                            hsv_mm_base = mm_nt.nodes.new("ShaderNodeHueSaturation")
                            hsv_mm_base.name = "_X4_Temp_MM_Base_BW"
                            hsv_mm_base.inputs["Hue"].default_value = 0.5
                            hsv_mm_base.inputs["Saturation"].default_value = 0.0
                            hsv_mm_base.inputs["Value"].default_value = 1.0
                            hsv_mm_base.inputs["Fac"].default_value = 1.0
                            sub_temp_nodes_added.append((mm_nt, hsv_mm_base))
                            sub_links_to_restore.append(
                                (mm_nt, mm_bsdf.inputs["Base Color"], orig_mm_base)
                            )
                            mm_nt.links.new(orig_mm_base, hsv_mm_base.inputs["Color"])
                            mm_nt.links.new(hsv_mm_base.outputs["Color"], mm_bsdf.inputs["Base Color"])

                for nd in nodes:
                    if nd.type == "TEX_IMAGE" and nd.image is not None:
                        img_nl = nd.image.name.lower()
                        if (
                            "udim_diff" in img_nl or "udim_normal" in img_nl
                        ) and nd.interpolation == "Closest":
                            node_backup[("node_attr", nd, "interpolation")] = nd.interpolation
                            nd.interpolation = "Linear"
                    elif (
                        nd.type == "GROUP"
                        and nd.node_tree is not None
                        and (nd.label == "UDIM tile selection" or nd.name == "Group.001")
                    ):
                        udim_nt = nd.node_tree
                        if (
                            udim_nt.nodes.get("X4_UDIM_Max_U") is None
                            and udim_nt.nodes.get("_X4_Temp_UDIM_Max_U") is None
                        ):
                            mf_u = udim_nt.nodes.get("Math.006")
                            ma_u = udim_nt.nodes.get("Math.009")
                            mf_v = udim_nt.nodes.get("Math.013")
                            ma_v = udim_nt.nodes.get("Math.015")
                            if None not in (mf_u, ma_u, mf_v, ma_v):
                                eps = 0.5 / 512.0
                                hi = 1.0 - eps
                                node_backup[("node_attr", mf_u, "use_clamp")] = bool(mf_u.use_clamp)
                                node_backup[("node_attr", mf_v, "use_clamp")] = bool(mf_v.use_clamp)
                                mf_u.use_clamp = False
                                mf_v.use_clamp = False

                                t_max_u = udim_nt.nodes.new("ShaderNodeMath")
                                t_max_u.name = "_X4_Temp_UDIM_Max_U"
                                t_max_u.operation = "MAXIMUM"
                                t_max_u.inputs[1].default_value = eps
                                t_min_u = udim_nt.nodes.new("ShaderNodeMath")
                                t_min_u.name = "_X4_Temp_UDIM_Min_U"
                                t_min_u.operation = "MINIMUM"
                                t_min_u.inputs[1].default_value = hi

                                t_max_v = udim_nt.nodes.new("ShaderNodeMath")
                                t_max_v.name = "_X4_Temp_UDIM_Max_V"
                                t_max_v.operation = "MAXIMUM"
                                t_max_v.inputs[1].default_value = eps
                                t_min_v = udim_nt.nodes.new("ShaderNodeMath")
                                t_min_v.name = "_X4_Temp_UDIM_Min_V"
                                t_min_v.operation = "MINIMUM"
                                t_min_v.inputs[1].default_value = hi

                                sub_links_to_restore.extend(
                                    [
                                        (udim_nt, ma_u.inputs[1], mf_u.outputs[0]),
                                        (udim_nt, ma_v.inputs[1], mf_v.outputs[0]),
                                    ]
                                )
                                sub_temp_nodes_added.extend(
                                    [
                                        (udim_nt, t_max_u),
                                        (udim_nt, t_min_u),
                                        (udim_nt, t_max_v),
                                        (udim_nt, t_min_v),
                                    ]
                                )

                                udim_nt.links.new(mf_u.outputs[0], t_max_u.inputs[0])
                                udim_nt.links.new(t_max_u.outputs[0], t_min_u.inputs[0])
                                udim_nt.links.new(t_min_u.outputs[0], ma_u.inputs[1])
                                udim_nt.links.new(mf_v.outputs[0], t_max_v.inputs[0])
                                udim_nt.links.new(t_max_v.outputs[0], t_min_v.inputs[0])
                                udim_nt.links.new(t_min_v.outputs[0], ma_v.inputs[1])

            if force_base_bw and bsdf_nd is not None and "Base Color" in bsdf_nd.inputs:
                if bsdf_nd.inputs["Base Color"].links:
                    orig_top_base = bsdf_nd.inputs["Base Color"].links[0].from_socket
                    hsv_top_base = nodes.new("ShaderNodeHueSaturation")
                    hsv_top_base.name = "_X4_Temp_Base_BW"
                    hsv_top_base.inputs["Hue"].default_value = 0.5
                    hsv_top_base.inputs["Saturation"].default_value = 0.0
                    hsv_top_base.inputs["Value"].default_value = 1.0
                    hsv_top_base.inputs["Fac"].default_value = 1.0
                    temp_nodes_added.append(hsv_top_base)
                    links_to_restore.append((bsdf_nd.inputs["Base Color"], orig_top_base))
                    links.new(orig_top_base, hsv_top_base.inputs["Color"])
                    links.new(hsv_top_base.outputs["Color"], bsdf_nd.inputs["Base Color"])
                else:
                    cur_rgba = tuple(float(c) for c in bsdf_nd.inputs["Base Color"].default_value)
                    if max(cur_rgba[:3]) - min(cur_rgba[:3]) > 1e-4:
                        v_bw = max(cur_rgba[:3])
                        node_backup[("node_ref_in", bsdf_nd, "Base Color")] = cur_rgba
                        bsdf_nd.inputs["Base Color"].default_value = (v_bw, v_bw, v_bw, cur_rgba[3])

            is_glass_mat = (
                x4_shd == "p1_glass"
                or "cockpitglass" in mnl
                or "cockpit_glass" in mnl
            )
            if is_glass_mat and bsdf_nd is not None and nodes.get("X4_Glass_Transparent_Mix") is None:
                trans_key = (
                    "Transmission Weight"
                    if "Transmission Weight" in bsdf_nd.inputs
                    else ("Transmission" if "Transmission" in bsdf_nd.inputs else None)
                )
                if trans_key and float(bsdf_nd.inputs[trans_key].default_value) > 0.5:
                    node_backup[("node_ref_in", bsdf_nd, trans_key)] = float(
                        bsdf_nd.inputs[trans_key].default_value
                    )
                    bsdf_nd.inputs[trans_key].default_value = 0.0

                    is_inside_g = "inside" in mnl
                    lw_g = nodes.new("ShaderNodeLayerWeight")
                    lw_g.name = "_X4_Temp_Glass_LW"
                    lw_g.inputs["Blend"].default_value = 0.35
                    mad_g = nodes.new("ShaderNodeMath")
                    mad_g.name = "_X4_Temp_Glass_Alpha"
                    mad_g.operation = "MULTIPLY_ADD"
                    mad_g.use_clamp = True
                    mad_g.inputs[1].default_value = 0.08 if is_inside_g else 0.45
                    mad_g.inputs[2].default_value = 0.05 if is_inside_g else 0.18
                    links.new(lw_g.outputs["Fresnel"], mad_g.inputs[0])
                    temp_nodes_added.extend([lw_g, mad_g])

                    if "Alpha" in bsdf_nd.inputs:
                        if bsdf_nd.inputs["Alpha"].links:
                            orig_ga = bsdf_nd.inputs["Alpha"].links[0].from_socket
                            links_to_restore.append((bsdf_nd.inputs["Alpha"], orig_ga))
                        else:
                            node_backup[("node_ref_in", bsdf_nd, "Alpha")] = float(
                                bsdf_nd.inputs["Alpha"].default_value
                            )
                        links.new(mad_g.outputs[0], bsdf_nd.inputs["Alpha"])

            if nodes.get("X4_Glass_Transparent_Mix") is None:
                cull_bf = use_backface_culling and _should_cull_backfaces_in_cycles(mat)
                is_no_shadow = (
                    is_glass_mat
                    or getattr(mat, "shadow_method", "OPAQUE") == "NONE"
                    or "ALPHA8" in x4_bm
                )
                if cull_bf or is_no_shadow:
                    out_nd = next(
                        (
                            n
                            for n in nodes
                            if n.type == "OUTPUT_MATERIAL" and getattr(n, "is_active_output", False)
                        ),
                        None,
                    ) or next((n for n in nodes if n.type == "OUTPUT_MATERIAL"), None)

                    if out_nd is not None and out_nd.inputs["Surface"].links:
                        orig_surf_sock = out_nd.inputs["Surface"].links[0].from_socket
                        try:
                            transp_bf = nodes.new("ShaderNodeBsdfTransparent")
                            transp_bf.name = "_X4_Temp_BF_Transp"
                            transp_bf.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

                            mix_bf = nodes.new("ShaderNodeMixShader")
                            mix_bf.name = "_X4_Temp_BF_Mix"

                            if cull_bf and is_no_shadow:
                                geom_bf = nodes.new("ShaderNodeNewGeometry")
                                geom_bf.name = "_X4_Temp_BF_Geom"
                                lp_bf = nodes.new("ShaderNodeLightPath")
                                lp_bf.name = "_X4_Temp_BF_LP"
                                max_bf = nodes.new("ShaderNodeMath")
                                max_bf.name = "_X4_Temp_BF_Max"
                                max_bf.operation = "MAXIMUM"
                                max_bf.use_clamp = True
                                links.new(geom_bf.outputs["Backfacing"], max_bf.inputs[0])
                                links.new(lp_bf.outputs["Is Shadow Ray"], max_bf.inputs[1])
                                temp_nodes_added.extend([geom_bf, lp_bf, max_bf, transp_bf, mix_bf])
                                links.new(max_bf.outputs[0], mix_bf.inputs["Fac"])
                            elif cull_bf:
                                geom_bf = nodes.new("ShaderNodeNewGeometry")
                                geom_bf.name = "_X4_Temp_BF_Geom"
                                temp_nodes_added.extend([geom_bf, transp_bf, mix_bf])
                                links.new(geom_bf.outputs["Backfacing"], mix_bf.inputs["Fac"])
                            else:
                                lp_bf = nodes.new("ShaderNodeLightPath")
                                lp_bf.name = "_X4_Temp_BF_LP"
                                temp_nodes_added.extend([lp_bf, transp_bf, mix_bf])
                                links.new(lp_bf.outputs["Is Shadow Ray"], mix_bf.inputs["Fac"])

                            links_to_restore.append((out_nd.inputs["Surface"], orig_surf_sock))
                            links.new(orig_surf_sock, mix_bf.inputs[1])
                            links.new(transp_bf.outputs["BSDF"], mix_bf.inputs[2])
                            links.new(mix_bf.outputs["Shader"], out_nd.inputs["Surface"])
                        except Exception:
                            pass

            if links_to_restore:
                node_backup[("_links",)] = links_to_restore
            if temp_nodes_added:
                node_backup[("_temp_nodes",)] = temp_nodes_added
            if sub_links_to_restore:
                node_backup[("_sub_links",)] = sub_links_to_restore
            if sub_temp_nodes_added:
                node_backup[("_sub_temp_nodes",)] = sub_temp_nodes_added
            if node_backup:
                saved[mat] = node_backup

    if empty_tex_nodes:
        placeholder_img = bpy.data.images.new(
            "_x4_icon_temp_empty_tex", width=1, height=1, alpha=True
        )
        try:
            placeholder_img.colorspace_settings.name = "Non-Color"
        except Exception:
            pass
        placeholder_img.pixels = (0.0, 0.0, 0.0, 0.0)

        assigned_empty_nodes = []
        for nd in empty_tex_nodes:
            try:
                nd.image = placeholder_img
                assigned_empty_nodes.append(nd)
            except Exception:
                pass
        saved[("_empty_tex_state",)] = (assigned_empty_nodes, placeholder_img)

    return saved


def _restore_temp_paintmod_overrides(saved):
    empty_state = saved.pop(("_empty_tex_state",), None)
    if empty_state is not None:
        assigned_empty_nodes, placeholder_img = empty_state
        for nd in assigned_empty_nodes:
            try:
                nd.image = None
            except Exception:
                pass
        if placeholder_img is not None:
            try:
                bpy.data.images.remove(placeholder_img)
            except Exception:
                pass

    for mat, backup in saved.items():
        if mat is None or not mat.use_nodes:
            continue
        nodes = mat.node_tree.nodes
        links = mat.node_tree.links

        for to_sock, orig_from_sock in backup.get(("_links",), ()):
            try:
                links.new(orig_from_sock, to_sock)
            except Exception:
                pass

        for tmp_nd in backup.get(("_temp_nodes",), ()):
            try:
                nodes.remove(tmp_nd)
            except Exception:
                pass

        for sub_nt, to_sock, orig_from_sock in backup.get(("_sub_links",), ()):
            try:
                sub_nt.links.new(orig_from_sock, to_sock)
            except Exception:
                pass

        for sub_nt, tmp_nd in backup.get(("_sub_temp_nodes",), ()):
            try:
                sub_nt.nodes.remove(tmp_nd)
            except Exception:
                pass

        for key, val in backup.items():
            if key[0] in ("_links", "_temp_nodes", "_sub_links", "_sub_temp_nodes"):
                continue
            if key[0] == "out":
                nd = nodes.get(key[1])
                if nd is not None and len(nd.outputs) > 0:
                    nd.outputs[0].default_value = val
            elif key[0] == "in":
                nd = nodes.get(key[1])
                if nd is not None and key[2] in nd.inputs:
                    nd.inputs[key[2]].default_value = val
            elif key[0] == "node_ref_in":
                nd = key[1]
                if nd is not None and key[2] in nd.inputs:
                    nd.inputs[key[2]].default_value = val
            elif key[0] == "node_ref_idx":
                nd = key[1]
                if nd is not None and len(nd.inputs) > key[2]:
                    nd.inputs[key[2]].default_value = val
            elif key[0] == "node_attr":
                nd = key[1]
                if nd is not None and hasattr(nd, key[2]):
                    try:
                        setattr(nd, key[2], val)
                    except Exception:
                        pass
            elif key[0] == "img_cs":
                img = key[1]
                if img is not None:
                    try:
                        img.colorspace_settings.name = val
                    except Exception:
                        pass


def render_lod0_to_rgba_buffer(context):
    t_start = time.perf_counter()
    scene = context.scene

    if len(scene.x4_preview_settings.items) == 0:
        sync_lod0_list(scene, reset_defaults=False)

    settings = scene.x4_preview_settings
    target_objs = [
        scene.objects[it.obj_name]
        for it in settings.items
        if it.include
        and it.obj_name in scene.objects
        and is_lod0_mesh(scene.objects[it.obj_name])
    ]
    if not target_objs:
        return None, 0.0, 0, "No valid LOD0 objects selected for rendering."

    prev_mode = None
    active_obj = context.view_layer.objects.active
    if active_obj is not None and active_obj.mode != "OBJECT":
        prev_mode = active_obj.mode
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            active_obj.update_from_editmode()
            prev_mode = None

    saved_layer_cols = []
    for lc in _iter_layer_collections(context.view_layer.layer_collection):
        saved_layer_cols.append((lc, lc.exclude, lc.hide_viewport))

    saved_col_hide_render = {c: c.hide_render for c in bpy.data.collections}
    saved_obj_hide_render = {o: o.hide_render for o in scene.objects}

    render = scene.render
    saved_render_state = {
        "engine": render.engine,
        "res_x": render.resolution_x,
        "res_y": render.resolution_y,
        "res_pct": render.resolution_percentage,
        "film_transparent": render.film_transparent,
        "filepath": render.filepath,
        "use_file_extension": render.use_file_extension,
        "file_format": render.image_settings.file_format,
        "color_mode": render.image_settings.color_mode,
        "color_depth": render.image_settings.color_depth,
        "camera": scene.camera,
        "world": scene.world,
        "display_device": scene.display_settings.display_device,
        "view_transform": scene.view_settings.view_transform,
        "look": scene.view_settings.look,
        "exposure": scene.view_settings.exposure,
        "gamma": scene.view_settings.gamma,
    }

    cycles = getattr(scene, "cycles", None)
    saved_cycles_state = {}
    if cycles is not None:
        for attr in (
            "samples",
            "use_adaptive_sampling",
            "use_denoising",
            "denoiser",
            "sample_clamp_indirect",
            "filter_glossy",
            "transparent_max_bounces",
        ):
            if hasattr(cycles, attr):
                saved_cycles_state[attr] = getattr(cycles, attr)

    temp_objects = []
    temp_cameras = []
    temp_lights = []
    temp_worlds = []
    temp_images = []
    temp_decal_mods = []
    temp_png_file = None
    saved_mat_overrides = {}
    rgba_td_u8 = None

    try:
        needed_col_names = {
            c.name for obj in target_objs for c in obj.users_collection
        }
        needed_lcs = _find_collection_ancestors(
            context.view_layer.layer_collection, needed_col_names
        )
        for lc in needed_lcs:
            lc.exclude = False
            lc.hide_viewport = False
            lc.collection.hide_render = False

        target_set = set(target_objs)
        for obj in scene.objects:
            if obj in target_set:
                obj.hide_render = False
            elif obj.type == "LIGHT":
                obj.hide_render = not settings.use_scene_lights
            else:
                obj.hide_render = True

        for obj in target_objs:
            nl = obj.name.lower()
            if "decal" in nl or "details" in nl:
                has_clip_or_proj = any(
                    s.material is not None
                    and (
                        (s.material.get("x4_shader") or "")
                        in ("p2_complex_projection", "p1_complex_projection")
                        or s.material.blend_method == "CLIP"
                    )
                    for s in obj.material_slots
                )
                if has_clip_or_proj:
                    try:
                        mod = obj.modifiers.new("_x4_icon_temp_decal_offset", "DISPLACE")
                        mod.mid_level = 0.0
                        mod.strength = 0.003
                        temp_decal_mods.append((obj, mod.name))
                    except Exception:
                        pass

        context.view_layer.update()

        verts = _extract_world_vertices(context, target_objs)
        if verts is None or len(verts) == 0:
            return None, 0.0, 0, "Selected objects contain no geometry."

        is_boron = settings.lighting_preset == "BORON"
        cam_loc, cam_rot, clip_start, clip_end, _, _ = compute_icon_camera_transform(
            verts,
            settings.cam_rx_deg,
            settings.cam_rz_deg,
            settings.cam_lens_mm,
            settings.margin_pct,
            use_sphere_framing=is_boron,
        )

        saved_mat_overrides = _apply_temp_paintmod_overrides(
            target_objs,
            settings.paint_mode,
            settings.lighting_preset,
            use_backface_culling=settings.use_backface_culling,
        )

        cam_data = bpy.data.cameras.new("_x4_icon_temp_cam")
        temp_cameras.append(cam_data)
        cam_data.type = "PERSP"
        cam_data.lens = settings.cam_lens_mm
        cam_data.sensor_width = 36.0
        cam_data.clip_start = clip_start
        cam_data.clip_end = clip_end

        cam_obj = bpy.data.objects.new("_x4_icon_temp_cam", cam_data)
        temp_objects.append(cam_obj)
        scene.collection.objects.link(cam_obj)
        cam_obj.location = cam_loc
        cam_obj.rotation_euler = cam_rot
        scene.camera = cam_obj

        light_mult = settings.light_intensity

        if is_boron:
            world = _build_boron_studio_world(
                "_x4_icon_temp_world", cam_rot, light_mult=light_mult
            )
            temp_worlds.append(world)
        else:
            world = bpy.data.worlds.new("_x4_icon_temp_world")
            temp_worlds.append(world)
            world.use_nodes = True
            bg_node = world.node_tree.nodes.get("Background")
            if bg_node is not None:
                bg_node.inputs[0].default_value = (0.90, 0.95, 1.0, 1.0)
                bg_node.inputs[1].default_value = 0.34 * light_mult
        scene.world = world

        key_data = bpy.data.lights.new("_x4_icon_temp_key", type="SUN")
        temp_lights.append(key_data)
        key_obj = bpy.data.objects.new("_x4_icon_temp_key", key_data)
        temp_objects.append(key_obj)
        scene.collection.objects.link(key_obj)

        fill_data = bpy.data.lights.new("_x4_icon_temp_fill", type="SUN")
        temp_lights.append(fill_data)
        fill_obj = bpy.data.objects.new("_x4_icon_temp_fill", fill_data)
        temp_objects.append(fill_obj)
        scene.collection.objects.link(fill_obj)

        rim_data = bpy.data.lights.new("_x4_icon_temp_rim", type="SUN")
        temp_lights.append(rim_data)
        rim_obj = bpy.data.objects.new("_x4_icon_temp_rim", rim_data)
        temp_objects.append(rim_obj)
        scene.collection.objects.link(rim_obj)

        if is_boron:
            key_data.energy = 0.45 * light_mult
            key_data.angle = math.radians(14.0)
            key_data.color = (0.94, 0.98, 1.0)
            key_obj.rotation_euler = Euler(
                (math.radians(62.0), 0.0, math.radians(-148.0)), "XYZ"
            )

            fill_data.energy = 0.0
            fill_data.angle = math.radians(32.0)
            fill_data.color = (0.78, 0.90, 1.0)
            fill_obj.rotation_euler = Euler(
                (math.radians(64.0), 0.0, math.radians(-168.0)), "XYZ"
            )

            rim_data.energy = 0.22 * light_mult
            rim_data.angle = math.radians(20.0)
            rim_data.color = (0.86, 0.94, 1.0)
            rim_obj.rotation_euler = Euler(
                (math.radians(52.0), 0.0, math.radians(35.0)), "XYZ"
            )
        else:
            key_data.energy = 4.8 * light_mult
            key_data.angle = math.radians(14.0)
            key_data.color = (1.0, 0.99, 0.98)
            key_obj.rotation_euler = Euler(
                (math.radians(30.0), 0.0, math.radians(-132.0)), "XYZ"
            )

            fill_data.energy = 1.15 * light_mult
            fill_data.angle = math.radians(42.0)
            fill_data.color = (0.93, 0.96, 1.0)
            fill_obj.rotation_euler = Euler(
                (math.radians(72.0), 0.0, math.radians(-158.0)), "XYZ"
            )

            rim_data.energy = 0.55 * light_mult
            rim_data.angle = math.radians(30.0)
            rim_data.color = (1.0, 1.0, 1.0)
            rim_obj.rotation_euler = Euler(
                (math.radians(55.0), 0.0, math.radians(35.0)), "XYZ"
            )

        out_res = int(settings.resolution)
        internal_res = out_res * 2 if settings.supersampling else out_res

        render.engine = "CYCLES"
        render.resolution_x = internal_res
        render.resolution_y = internal_res
        render.resolution_percentage = 100
        render.film_transparent = True
        render.use_file_extension = True
        render.image_settings.file_format = "PNG"
        render.image_settings.color_mode = "RGBA"
        render.image_settings.color_depth = "8"

        scene.display_settings.display_device = "sRGB"
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
        scene.view_settings.exposure = 0.0
        scene.view_settings.gamma = 1.0

        if cycles is not None:
            cycles.samples = settings.samples
            if hasattr(cycles, "use_adaptive_sampling"):
                cycles.use_adaptive_sampling = True
            if hasattr(cycles, "sample_clamp_indirect"):
                cycles.sample_clamp_indirect = 3.0
            if hasattr(cycles, "filter_glossy"):
                cycles.filter_glossy = 0.30 if is_boron else 1.0
            if hasattr(cycles, "transparent_max_bounces"):
                cycles.transparent_max_bounces = max(int(cycles.transparent_max_bounces), 24)
            if hasattr(cycles, "use_denoising"):
                if settings.use_denoising:
                    try:
                        if hasattr(cycles, "denoiser"):
                            cycles.denoiser = "OPENIMAGEDENOISE"
                        cycles.use_denoising = True
                    except Exception:
                        cycles.use_denoising = False
                else:
                    cycles.use_denoising = False

        fd, temp_png_file = tempfile.mkstemp(prefix="x4_icon_render_", suffix=".png")
        os.close(fd)
        render.filepath = temp_png_file

        bpy.ops.render.render(write_still=True)

        if not os.path.isfile(temp_png_file) or os.path.getsize(temp_png_file) == 0:
            return None, 0.0, 0, "Blender did not produce a render output."

        rendered_img = bpy.data.images.load(temp_png_file)
        temp_images.append(rendered_img)
        rendered_img.colorspace_settings.name = "Non-Color"
        rw, rh = rendered_img.size
        px_bottom_up = np.array(rendered_img.pixels[:], dtype=np.float32).reshape(
            (rh, rw, 4)
        )
        rgba_td_u8 = np.clip(
            np.rint(px_bottom_up[::-1, :, :] * 255.0), 0, 255
        ).astype(np.uint8)

        if settings.supersampling and rgba_td_u8.shape[0] == out_res * 2:
            rgba_td_u8 = downsample_2x_premult(rgba_td_u8)

    finally:
        for obj, mod_name in temp_decal_mods:
            try:
                mod = obj.modifiers.get(mod_name)
                if mod is not None:
                    obj.modifiers.remove(mod)
            except Exception:
                pass

        _restore_temp_paintmod_overrides(saved_mat_overrides)

        scene.camera = saved_render_state["camera"]
        scene.world = saved_render_state["world"]

        render.engine = saved_render_state["engine"]
        render.resolution_x = saved_render_state["res_x"]
        render.resolution_y = saved_render_state["res_y"]
        render.resolution_percentage = saved_render_state["res_pct"]
        render.film_transparent = saved_render_state["film_transparent"]
        render.filepath = saved_render_state["filepath"]
        render.use_file_extension = saved_render_state["use_file_extension"]
        render.image_settings.file_format = saved_render_state["file_format"]
        render.image_settings.color_mode = saved_render_state["color_mode"]
        render.image_settings.color_depth = saved_render_state["color_depth"]

        scene.display_settings.display_device = saved_render_state["display_device"]
        scene.view_settings.view_transform = saved_render_state["view_transform"]
        scene.view_settings.look = saved_render_state["look"]
        scene.view_settings.exposure = saved_render_state["exposure"]
        scene.view_settings.gamma = saved_render_state["gamma"]

        if cycles is not None:
            for attr, val in saved_cycles_state.items():
                try:
                    setattr(cycles, attr, val)
                except Exception:
                    pass

        for obj, prev_hide in saved_obj_hide_render.items():
            try:
                obj.hide_render = prev_hide
            except ReferenceError:
                pass

        for col, prev_hide in saved_col_hide_render.items():
            try:
                col.hide_render = prev_hide
            except ReferenceError:
                pass

        for lc, prev_excl, prev_hide_vp in reversed(saved_layer_cols):
            try:
                lc.exclude = prev_excl
                lc.hide_viewport = prev_hide_vp
            except ReferenceError:
                pass

        for img in temp_images:
            try:
                bpy.data.images.remove(img)
            except Exception:
                pass
        for obj in temp_objects:
            try:
                bpy.data.objects.remove(obj, do_unlink=True)
            except Exception:
                pass
        for cam in temp_cameras:
            try:
                bpy.data.cameras.remove(cam)
            except Exception:
                pass
        for lgt in temp_lights:
            try:
                bpy.data.lights.remove(lgt)
            except Exception:
                pass
        for wrld in temp_worlds:
            try:
                bpy.data.worlds.remove(wrld)
            except Exception:
                pass

        if temp_png_file and os.path.exists(temp_png_file):
            try:
                os.remove(temp_png_file)
            except OSError:
                pass

        if prev_mode and active_obj is not None:
            try:
                context.view_layer.objects.active = active_obj
                bpy.ops.object.mode_set(mode=prev_mode)
            except Exception:
                pass

    elapsed = time.perf_counter() - t_start
    return rgba_td_u8, elapsed, len(target_objs), None


def write_rgba_to_selected_formats(filepath, settings, rgba_td_u8):
    raw_path = bpy.path.abspath(filepath).strip()
    if not raw_path:
        raise ValueError("No valid output file path specified.")

    root_no_ext, current_ext = os.path.splitext(raw_path)
    if current_ext.lower() not in (".dds", ".png", ".tga"):
        root_no_ext = raw_path

    fmts = set(settings.export_formats) if settings.export_formats else {"DDS"}
    dds_out_path = root_no_ext + ".dds" if "DDS" in fmts else None
    png_out_path = root_no_ext + ".png" if "PNG" in fmts else None
    tga_out_path = root_no_ext + ".tga" if "TGA" in fmts else None
    primary_path = dds_out_path or png_out_path or tga_out_path

    out_dir = os.path.dirname(primary_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    written_files = []
    if dds_out_path:
        write_bc7_dds(
            dds_out_path, rgba_td_u8, generate_mipmaps=settings.dds_mipmaps
        )
        written_files.append(os.path.basename(dds_out_path))
    if png_out_path:
        write_rgba_png(png_out_path, rgba_td_u8)
        written_files.append(os.path.basename(png_out_path))
    if tga_out_path:
        write_rgba_tga(tga_out_path, rgba_td_u8)
        written_files.append(os.path.basename(tga_out_path))

    return primary_path, written_files


class X4_OT_PreviewRefreshList(bpy.types.Operator):
    bl_idname = "x4.preview_refresh_list"
    bl_label = "Refresh LOD0 List"
    bl_description = "Rescan the scene for all valid LOD0 mesh objects"

    def execute(self, context):
        count = sync_lod0_list(context.scene, reset_defaults=False)
        self.report({"INFO"}, f"Found {count} LOD0 object(s) in scene.")
        return {"FINISHED"}


class X4_OT_PreviewSelectFilter(bpy.types.Operator):
    bl_idname = "x4.preview_select_filter"
    bl_label = "Set Object Selection"
    bl_description = "Update checkboxes in the LOD0 object list using a preset filter"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        items=[
            ("ALL", "All", "Enable all LOD0 objects"),
            ("NONE", "None", "Disable all LOD0 objects"),
            ("DEFAULT", "Default", "Apply recommended X4 default object selection"),
            ("VISIBLE", "Visible Only", "Enable only LOD0 objects currently visible in the viewport"),
            ("SELECTED", "From Selection", "Enable only LOD0 objects currently selected in the 3D Viewport"),
        ],
        default="ALL",
    )

    def execute(self, context):
        scene = context.scene
        sync_lod0_list(scene, reset_defaults=False)
        settings = scene.x4_preview_settings
        selected_set = set(context.selected_objects)

        enabled_cnt = 0
        for item in settings.items:
            obj = scene.objects.get(item.obj_name)
            if obj is None:
                item.include = False
                continue

            if self.mode == "ALL":
                item.include = True
            elif self.mode == "NONE":
                item.include = False
            elif self.mode == "DEFAULT":
                item.include = should_include_by_default(obj)
            elif self.mode == "VISIBLE":
                item.include = not obj.hide_get()
            elif self.mode == "SELECTED":
                item.include = obj in selected_set

            if item.include:
                enabled_cnt += 1

        self.report({"INFO"}, f"Enabled {enabled_cnt} of {len(settings.items)} LOD0 object(s).")
        return {"FINISHED"}


class X4_OT_PreviewResetDefaults(bpy.types.Operator):
    bl_idname = "x4.preview_reset_defaults"
    bl_label = "Reset Settings"
    bl_description = "Reset camera, lighting, and quality settings to X4 vanilla defaults"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.x4_preview_settings
        s.lighting_preset = "STANDARD"
        s.cam_rx_deg = DEFAULT_CAM_RX_DEG
        s.cam_rz_deg = DEFAULT_CAM_RZ_DEG
        s.cam_lens_mm = DEFAULT_CAM_LENS_MM
        s.margin_pct = DEFAULT_MARGIN_PCT
        s.light_intensity = 1.0
        s.supersampling = True
        s.use_denoising = True
        s.samples = 32
        s.use_backface_culling = True
        s.use_scene_lights = False
        s.paint_mode = "AUTO"
        s.export_formats = {"DDS"}
        s.dds_mipmaps = True
        self.report({"INFO"}, "Restored X4 default settings.")
        return {"FINISHED"}


class X4_OT_PreviewAlignViewport(bpy.types.Operator):
    bl_idname = "x4.preview_align_viewport"
    bl_label = "Align 3D View to Icon Angle"
    bl_description = "Align the active 3D Viewport to the configured icon camera perspective"

    def execute(self, context):
        scene = context.scene
        maybe_auto_sync_scene(scene)
        settings = scene.x4_preview_settings
        target_objs = [
            scene.objects[it.obj_name]
            for it in settings.items
            if it.include and it.obj_name in scene.objects
        ]
        if not target_objs:
            self.report({"WARNING"}, "No LOD0 objects selected.")
            return {"CANCELLED"}

        verts = _extract_world_vertices(context, target_objs)
        if verts is None:
            return {"CANCELLED"}

        _, rot, _, _, target_vec, dist = compute_icon_camera_transform(
            verts,
            settings.cam_rx_deg,
            settings.cam_rz_deg,
            settings.cam_lens_mm,
            settings.margin_pct,
            use_sphere_framing=(settings.lighting_preset == "BORON"),
        )

        for area in context.screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                if hasattr(space, "shading"):
                    space.shading.show_backface_culling = settings.use_backface_culling
                space.lens = settings.cam_lens_mm
                rv3d = space.region_3d
                rv3d.view_perspective = "PERSP"
                rv3d.view_rotation = rot.to_quaternion()
                rv3d.view_location = target_vec
                rv3d.view_distance = dist
                break

        return {"FINISHED"}


class X4_OT_PreviewRender(bpy.types.Operator):
    bl_idname = "x4.preview_render"
    bl_label = "Render Icon (Preview)"
    bl_description = "Render the icon into the sidebar preview without writing a file to disk yet"

    def execute(self, context):
        settings = context.scene.x4_preview_settings
        rgba_td_u8, elapsed, obj_cnt, err = render_lod0_to_rgba_buffer(context)
        if err is not None or rgba_td_u8 is None:
            self.report({"ERROR"}, err or "Render failed.")
            return {"CANCELLED"}

        store_rendered_result(
            rgba_td_u8,
            elapsed_sec=elapsed,
            object_count=obj_cnt,
            show_checkerboard=settings.preview_checkerboard,
        )
        settings.last_render_info = ""
        res = rgba_td_u8.shape[0]
        self.report(
            {"INFO"},
            f"Preview rendered ({res}x{res}, {obj_cnt} LOD0 object(s), {elapsed:.2f}s).",
        )
        return {"FINISHED"}


class X4_OT_PreviewSaveIcon(bpy.types.Operator):
    bl_idname = "x4.preview_save_icon"
    bl_label = "Save Rendered Icon"
    bl_description = "Open the file browser and save the currently previewed icon as DDS, PNG, and/or TGA"

    filepath: StringProperty(
        name="File Path",
        description="Destination file path for the rendered icon",
        default="",
        subtype="FILE_PATH",
    )
    filter_glob: StringProperty(
        default="*.dds;*.png;*.tga",
        options={"HIDDEN"},
    )
    check_existing: BoolProperty(
        name="Check Existing",
        default=True,
        options={"HIDDEN"},
    )
    prev_formats_sig: StringProperty(
        default="",
        options={"HIDDEN", "SKIP_SAVE"},
    )

    @classmethod
    def poll(cls, _context):
        return has_rendered_result()

    def draw(self, context):
        layout = self.layout
        settings = context.scene.x4_preview_settings
        meta = get_last_render_data()

        box_info = layout.box()
        res_px = meta["resolution"]
        box_info.label(text=f"Ready Image: {res_px} × {res_px} px", icon="IMAGE_RGB_ALPHA")

        box_fmt = layout.box()
        box_fmt.label(text="Output Format:", icon="FILE_IMAGE")
        row = box_fmt.row(align=True)
        row.prop(settings, "export_formats", expand=True)
        sub_hint = box_fmt.row()
        sub_hint.enabled = False
        sub_hint.label(text="Shift+Click for multi-format export")
        if "DDS" in settings.export_formats:
            box_fmt.prop(settings, "dds_mipmaps")

    def check(self, context):
        settings = context.scene.x4_preview_settings
        sig = ",".join(sorted(settings.export_formats))
        if sig != self.prev_formats_sig:
            self.prev_formats_sig = sig
            ext = get_primary_extension(settings)
            self.filter_glob = get_filter_glob(settings)
            if self.filepath:
                base, cur_ext = os.path.splitext(self.filepath)
                if cur_ext.lower() in (".dds", ".png", ".tga", ""):
                    self.filepath = base + ext
                    return True
        return False

    def invoke(self, context, _event):
        if not has_rendered_result():
            self.report({"ERROR"}, "Please render a preview first.")
            return {"CANCELLED"}

        scene = context.scene
        settings = scene.x4_preview_settings
        ext = get_primary_extension(settings)
        self.filter_glob = get_filter_glob(settings)
        self.prev_formats_sig = ",".join(sorted(settings.export_formats))

        if settings.last_filepath:
            base_dir = os.path.dirname(bpy.path.abspath(settings.last_filepath))
        elif bpy.data.filepath:
            base_dir = os.path.dirname(bpy.data.filepath)
        elif getattr(scene, "x4_current_xml_path", ""):
            base_dir = os.path.dirname(scene.x4_current_xml_path)
        else:
            base_dir = os.path.expanduser("~")

        default_name = _suggest_default_filename(scene, ext)
        self.filepath = os.path.join(base_dir, default_name)

        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not has_rendered_result():
            self.report({"ERROR"}, "No rendered image available in preview buffer.")
            return {"CANCELLED"}

        settings = context.scene.x4_preview_settings
        rgba_td_u8 = get_last_render_data()["rgba_td_u8"]

        try:
            primary_path, written_files = write_rgba_to_selected_formats(
                self.filepath, settings, rgba_td_u8
            )
        except Exception as exc:
            self.report({"ERROR"}, f"Failed to save icon: {exc}")
            return {"CANCELLED"}

        settings.last_filepath = primary_path
        files_str = " + ".join(written_files)
        settings.last_render_info = f"Saved: {files_str}"
        self.report({"INFO"}, f"Icon saved: {primary_path}")
        return {"FINISHED"}


class X4_UL_PreviewObjectList(bpy.types.UIList):
    bl_idname = "X4_UL_preview_object_list"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        scene = context.scene
        obj = scene.objects.get(item.obj_name) if scene else None

        if self.layout_type in {"DEFAULT", "COMPACT"}:
            row = layout.row(align=True)
            row.prop(item, "include", text="")

            if obj is not None and obj.type == "MESH" and obj.data is not None:
                sub = row.row(align=True)
                sub.label(text=obj.name, icon="OUTLINER_OB_MESH")

                info = row.row(align=True)
                info.alignment = "RIGHT"
                info.enabled = False
                v_cnt = len(obj.data.vertices)
                v_txt = f"{v_cnt / 1000.0:.1f}k" if v_cnt >= 1000 else str(v_cnt)
                info.label(text=v_txt)
            else:
                sub = row.row(align=True)
                sub.enabled = False
                sub.label(text=f"{item.obj_name} (missing)", icon="ERROR")

        elif self.layout_type == "GRID":
            layout.alignment = "CENTER"
            layout.prop(item, "include", text="")

    def filter_items(self, context, data, propname):
        items = getattr(data, propname)
        flt_flags = []
        flt_neworder = []

        if self.filter_name:
            flt_flags = bpy.types.UI_UL_list.filter_items_by_name(
                self.filter_name,
                self.bitflag_filter_item,
                items,
                "obj_name",
                reverse=self.use_filter_sort_reverse,
            )
        else:
            flt_flags = [self.bitflag_filter_item] * len(items)

        if self.use_filter_sort_alpha:
            flt_neworder = bpy.types.UI_UL_list.sort_items_by_name(items, "obj_name")

        return flt_flags, flt_neworder


class X4_PT_PreviewRenderer(bpy.types.Panel):
    bl_label = "Icon Renderer"
    bl_idname = "X4_PT_preview_renderer"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = UI_CATEGORY
    bl_order = 9
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return not x4_mod_paths.is_universe_scene_context(context)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        if not hasattr(scene, "x4_preview_settings"):
            layout.label(text="Waiting for addon reload...", icon="INFO")
            return

        settings = scene.x4_preview_settings

        box_objs = layout.box()
        header = box_objs.row(align=True)

        total_cnt = len(settings.items)
        valid_included = sum(
            1
            for it in settings.items
            if it.include and scene.objects.get(it.obj_name) is not None
        )
        header.label(
            text=f"LOD0 Objects ({valid_included}/{total_cnt})",
            icon="MESH_DATA",
        )
        header.operator("x4.preview_refresh_list", text="", icon="FILE_REFRESH")

        live_lod0_cnt = len(collect_scene_lod0_objects(scene))
        if live_lod0_cnt != total_cnt:
            warn_row = box_objs.row(align=True)
            warn_row.operator(
                "x4.preview_refresh_list",
                text=f"Scene changed ({live_lod0_cnt} LOD0 found) – Refresh",
                icon="FILE_REFRESH",
            )

        box_objs.template_list(
            "X4_UL_preview_object_list",
            "",
            settings,
            "items",
            settings,
            "active_index",
            rows=6,
        )

        qrow1 = box_objs.row(align=True)
        op_all = qrow1.operator("x4.preview_select_filter", text="All", icon="CHECKBOX_HLT")
        op_all.mode = "ALL"
        op_none = qrow1.operator("x4.preview_select_filter", text="None", icon="CHECKBOX_DEHLT")
        op_none.mode = "NONE"
        op_std = qrow1.operator("x4.preview_select_filter", text="Default", icon="PREFERENCES")
        op_std.mode = "DEFAULT"

        qrow2 = box_objs.row(align=True)
        op_vis = qrow2.operator("x4.preview_select_filter", text="Visible Only", icon="HIDE_OFF")
        op_vis.mode = "VISIBLE"
        op_sel = qrow2.operator("x4.preview_select_filter", text="From Selection", icon="RESTRICT_SELECT_OFF")
        op_sel.mode = "SELECTED"

        box_cfg = layout.box()
        box_cfg.label(text="Appearance & Camera", icon="SCENE")
        col_cfg = box_cfg.column(align=True)
        col_cfg.prop(settings, "lighting_preset")
        col_cfg.prop(settings, "resolution")
        col_cfg.prop(settings, "paint_mode")

        row_lm = col_cfg.row(align=True)
        row_lm.prop(settings, "light_intensity")
        row_lm.prop(settings, "margin_pct")

        row_adv_hdr = box_cfg.row(align=True)
        row_adv_hdr.prop(
            settings,
            "show_advanced",
            icon="TRIA_DOWN" if settings.show_advanced else "TRIA_RIGHT",
            emboss=False,
        )
        row_adv_hdr.operator("x4.preview_reset_defaults", text="", icon="LOOP_BACK")

        if settings.show_advanced:
            col_cam = box_cfg.column(align=True)
            col_cam.label(text="Camera Perspective:", icon="CAMERA_DATA")
            col_cam.prop(settings, "cam_rx_deg")
            col_cam.prop(settings, "cam_rz_deg")
            col_cam.prop(settings, "cam_lens_mm")
            col_cam.operator(
                "x4.preview_align_viewport",
                text="Align 3D View to Icon Angle",
                icon="VIEW_CAMERA",
            )

            box_cfg.separator()
            col_q = box_cfg.column(align=True)
            col_q.label(text="Render Quality (Cycles):", icon="SHADING_RENDERED")
            col_q.prop(settings, "supersampling")
            col_q.prop(settings, "use_denoising")
            col_q.prop(settings, "samples")
            col_q.prop(settings, "use_backface_culling")
            col_q.prop(settings, "use_scene_lights")

        has_prev = has_rendered_result()
        render_col = layout.column(align=True)
        render_col.scale_y = 1.5
        render_col.enabled = valid_included > 0
        render_btn_txt = "Re-render Preview" if has_prev else "Render Icon (Preview)"
        render_col.operator(
            "x4.preview_render",
            text=render_btn_txt,
            icon="RENDER_STILL",
        )

        if valid_included == 0:
            info_row = layout.row()
            info_row.label(text="Please select at least one LOD0 object.", icon="INFO")

        box_prev = layout.box()
        prev_hdr = box_prev.row(align=True)

        if has_prev:
            meta = get_last_render_data()
            res_px = meta["resolution"]
            dt_s = meta["elapsed_sec"]
            prev_hdr.label(
                text=f"Preview ({res_px}×{res_px}, {dt_s:.1f}s)",
                icon="IMAGE_RGB_ALPHA",
            )
            prev_hdr.prop(
                settings,
                "preview_checkerboard",
                text="",
                icon="TEXTURE",
                toggle=True,
            )

            icon_id = get_preview_icon_id()
            if icon_id:
                box_prev.template_icon(icon_value=icon_id, scale=settings.preview_scale)
                zoom_row = box_prev.row(align=True)
                zoom_row.prop(settings, "preview_scale", text="Preview Size", slider=True)
        else:
            prev_hdr.label(text="Preview & Export", icon="IMAGE_DATA")
            empty_col = box_prev.column(align=True)
            empty_col.enabled = False
            empty_col.label(text="No icon rendered yet.")
            empty_col.label(text="Click 'Render Icon (Preview)' above.")

        box_prev.separator()
        col_save = box_prev.column(align=True)
        col_save.label(text="Output Format (Shift+Click = Multi):")
        row_fmt = col_save.row(align=True)
        row_fmt.prop(settings, "export_formats", expand=True)
        if "DDS" in settings.export_formats:
            col_save.prop(settings, "dds_mipmaps")

        save_btn_col = box_prev.column(align=True)
        save_btn_col.scale_y = 1.5
        save_btn_col.enabled = has_prev
        save_btn_col.operator(
            "x4.preview_save_icon",
            text="Save Icon As...",
            icon="EXPORT",
        )

        if settings.last_render_info:
            status_row = box_prev.row()
            status_row.label(text=settings.last_render_info, icon="CHECKMARK")


@persistent
def _on_load_post(_dummy):
    scene = getattr(bpy.context, "scene", None)
    if scene is not None:
        sync_lod0_list(scene, reset_defaults=False)


@persistent
def _on_depsgraph_update_post(scene, _depsgraph):
    if scene is not None:
        maybe_auto_sync_scene(scene)


def _initial_sync_timer():
    scene = getattr(bpy.context, "scene", None)
    if scene is not None:
        sync_lod0_list(scene, reset_defaults=False)
    return None


classes = (
    X4_PG_PreviewObjectItem,
    X4_PG_PreviewSettings,
    X4_OT_PreviewRefreshList,
    X4_OT_PreviewSelectFilter,
    X4_OT_PreviewResetDefaults,
    X4_OT_PreviewAlignViewport,
    X4_OT_PreviewRender,
    X4_OT_PreviewSaveIcon,
    X4_UL_PreviewObjectList,
    X4_PT_PreviewRenderer,
)


def register():
    ensure_preview_collection()

    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.x4_preview_settings = bpy.props.PointerProperty(
        type=X4_PG_PreviewSettings
    )

    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)
    if _on_depsgraph_update_post not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update_post)

    try:
        bpy.app.timers.register(_initial_sync_timer, first_interval=0.1)
    except Exception:
        pass


def unregister():
    if _on_depsgraph_update_post in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph_update_post)
    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)

    if hasattr(bpy.types.Scene, "x4_preview_settings"):
        delattr(bpy.types.Scene, "x4_preview_settings")

    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:
            pass

    cleanup_previews()


if __name__ == "__main__":
    register()
