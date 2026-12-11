"""Quantum image representations (QIR) as drag-and-drop circuits, with decoders.

Models
------
FRQI      Le, Dong, Hirota (2011). Gray value as an angle on one colour qubit.
          |I> = 1/2^n  sum_k (cos t_k |0> + sin t_k |1>) |k>,  t_k = g_k/255 * pi/2
          qubits: 2n position + 1 colour.
NEQR      Zhang, Lu, Gao, Wang (2013). Gray value as a q-bit basis string.
          |I> = 1/2^n  sum_k |C_k> |k>
          qubits: 2n position + q colour bits (deterministic read-out).
MCQI      Sun, Iliyasu, Yan, Dong, Hirota (2011). RGB(+alpha) angles on one colour
          qubit, channel chosen by two selector qubits.
          qubits: 2n position + 2 selector + 1 colour.
AFQIRHSI  Adjacency Fourier QIR of HSI (this project). Position, 4 adjacency
          qubits (U, D, L, R edges), HSI colour (2 qubits) and a Fourier-phase
          intensity qubit. 2x2 image: 9 qubits.

Pixel index k = y * side + x. Position qubit i holds bit i of k, so for a
side x side image the first log2(side) position qubits are x and the rest y.
A decoder takes any distribution {bitstring: weight} (counts or exact
probabilities) and returns the image it implies.
"""
from __future__ import annotations

import math

import numpy as np

# ----------------------------------------------------------------- helpers
H, X = {"g": "h"}, {"g": "x"}
CTRL, ACTRL, MEAS, BAR = {"g": "ctrl"}, {"g": "actrl"}, {"g": "measure"}, {"g": "barrier"}


def _col(n, cells):
    return [cells.get(q) for q in range(n)]


def _ctrls(qubits, value):
    """Controls on `qubits` (LSB first) that select the integer `value`."""
    return {q: (CTRL if (value >> i) & 1 else ACTRL) for i, q in enumerate(qubits)}


def _pos_labels(side):
    b = int(math.log2(side))
    return [f"x{i}" for i in range(b)] + [f"y{i}" for i in range(b)]


def _check_image(rgb, side):
    if side not in (2, 4):
        raise ValueError("image side must be 2 or 4")
    arr = np.array(rgb, dtype=float)
    if arr.shape != (side * side, 3):
        raise ValueError(f"expected {side * side} RGB pixels, got shape {arr.shape}")
    if arr.min() < 0 or arr.max() > 255:
        raise ValueError("RGB values must be between 0 and 255")
    return arr


def to_gray(arr):
    return np.round(arr @ np.array([0.299, 0.587, 0.114])).clip(0, 255)


def _bits(key):
    return [int(ch) for ch in key.replace(" ", "")[::-1]]


def _psnr(mse):
    return None if mse <= 1e-12 else float(10 * np.log10(255 ** 2 / mse))


def _metrics(true_rgb, out_rgb):
    t, o = np.array(true_rgb, float), np.array(out_rgb, float)
    mse = float(np.mean((t - o) ** 2))
    return {"mse": mse, "psnr": _psnr(mse)}


def default_image(side=2, kind="demo"):
    """A few built-in test images (list of [r, g, b])."""
    if side == 2:
        return [[250, 120, 100], [40, 60, 150], [60, 200, 80], [240, 230, 90]]
    px = []
    for y in range(side):
        for x in range(side):
            if kind == "checker":
                v = 230 if (x + y) % 2 else 25
                px.append([v, v, v])
            else:   # smooth colour gradient
                px.append([int(30 + 70 * x), int(40 + 60 * y), int(220 - 30 * (x + y))])
    return px


def _model(name, labels, columns, meta):
    return {"name": name, "num_qubits": len(labels), "labels": labels, "columns": columns, "meta": meta}


# ------------------------------------------------------------------- FRQI
def frqi(rgb=None, side=2):
    rgb = default_image(side) if rgb is None else rgb
    arr = _check_image(rgb, side)
    gray = to_gray(arr)
    labels = _pos_labels(side) + ["color"]
    n, pos, c = len(labels), list(range(len(labels) - 1)), len(labels) - 1
    cols = [_col(n, {q: H for q in pos})]
    for k, g in enumerate(gray):
        theta = g / 255 * math.pi / 2
        cols.append(_col(n, {**_ctrls(pos, k), c: {"g": "ry", "p": [f"2*{theta:.9g}"]}}))
    cols.append(_col(n, {q: MEAS for q in range(n)}))
    meta = {"template": "qimage", "model": "FRQI", "side": side,
            "input_rgb": arr.astype(int).tolist(), "gray": gray.astype(int).tolist(),
            "description": f"FRQI {side}x{side}: {len(pos)} position + 1 colour qubit; "
                           "gray value as the angle of an RY rotation (t = g/255·π/2)"}
    return _model(f"FRQI {side}x{side} grayscale image", labels, cols, meta)


def frqi_decode(dist, meta):
    side = meta["side"]; npos = 2 * int(math.log2(side)); N = side * side
    tot = np.zeros(N); one = np.zeros(N)
    for key, w in dist.items():
        b = _bits(key); k = sum(b[i] << i for i in range(npos))
        tot[k] += w; one[k] += w * b[npos]
    est = np.where(tot > 0, np.arcsin(np.sqrt(np.clip(one / np.maximum(tot, 1e-300), 0, 1))) * 2 / math.pi * 255, 0)
    return _gray_result("FRQI", meta, tot, est, meta["gray"], "gray")


def _gray_result(model, meta, tot, est, truth, fname, scale=1):
    side = meta["side"]; N = side * side
    pixels = []
    for k in range(N):
        g_out = int(round(min(255, max(0, est[k] * scale))))
        t_out = int(round(truth[k] * scale))
        pixels.append({"k": k, "x": k % side, "y": k // side, "weight": float(tot[k]),
                       "in": [t_out] * 3, "out": [g_out] * 3,
                       "fields": [{"name": fname, "true": float(truth[k]), "est": float(est[k])}]})
    m = _metrics([p["in"] for p in pixels], [p["out"] for p in pixels])
    return {"model": model, "side": side, "pixels": pixels, **m}


# ------------------------------------------------------------------- NEQR
def neqr(rgb=None, side=2, bits=None):
    rgb = default_image(side) if rgb is None else rgb
    arr = _check_image(rgb, side)
    bits = bits or (8 if side == 2 else 4)
    npos = 2 * int(math.log2(side))
    if npos + bits > 10:
        raise ValueError(f"NEQR {side}x{side} with {bits} bits needs {npos + bits} qubits (max 10)")
    gray8 = to_gray(arr).astype(int)
    q = (gray8 >> (8 - bits)).tolist()            # quantise to `bits` bits
    labels = _pos_labels(side) + [f"c{i}" for i in range(bits)]
    n, pos = len(labels), list(range(npos))
    cols = [_col(n, {p: H for p in pos})]
    for k, v in enumerate(q):
        for b in range(bits):
            if (v >> b) & 1:
                cols.append(_col(n, {**_ctrls(pos, k), npos + b: X}))
    cols.append(_col(n, {i: MEAS for i in range(n)}))
    meta = {"template": "qimage", "model": "NEQR", "side": side, "bits": bits,
            "input_rgb": arr.astype(int).tolist(), "gray": gray8.tolist(), "levels": q,
            "description": f"NEQR {side}x{side}: {npos} position + {bits} colour qubits; "
                          f"gray value stored as a {bits}-bit basis state (c0 = least significant bit)"}
    return _model(f"NEQR {side}x{side} {bits}-bit grayscale image", labels, cols, meta)


def neqr_decode(dist, meta):
    side, bits = meta["side"], meta["bits"]
    npos = 2 * int(math.log2(side)); N = side * side
    tot = np.zeros(N); votes = [dict() for _ in range(N)]
    for key, w in dist.items():
        b = _bits(key); k = sum(b[i] << i for i in range(npos))
        v = sum(b[npos + i] << i for i in range(bits))
        tot[k] += w; votes[k][v] = votes[k].get(v, 0) + w
    est = np.array([max(vt, key=vt.get) if vt else 0 for vt in votes], dtype=float)
    scale = 255 / (2 ** bits - 1)
    return _gray_result("NEQR", meta, tot, est, meta["levels"], f"level (0–{2 ** bits - 1})", scale)


# ------------------------------------------------------------------- MCQI
MCQI_CH = ["R", "G", "B", "α"]


def mcqi(rgb=None, side=2):
    rgb = default_image(side) if rgb is None else rgb
    arr = _check_image(rgb, side)
    labels = _pos_labels(side) + ["ch0", "ch1", "color"]
    n = len(labels); npos = n - 3; pos = list(range(npos)); sel = [npos, npos + 1]; c = npos + 2
    cols = [_col(n, {q: H for q in pos + sel})]
    for k in range(side * side):
        values = list(arr[k]) + [255.0]           # alpha channel fully opaque
        for ch, v in enumerate(values):
            theta = v / 255 * math.pi / 2
            if theta == 0:
                continue                           # RY(0) is the identity
            cols.append(_col(n, {**_ctrls(pos, k), **_ctrls(sel, ch), c: {"g": "ry", "p": [f"2*{theta:.9g}"]}}))
    cols.append(_col(n, {q: MEAS for q in range(n)}))
    meta = {"template": "qimage", "model": "MCQI", "side": side, "input_rgb": arr.astype(int).tolist(),
            "description": f"MCQI {side}x{side}: {npos} position + 2 channel selectors (R, G, B, α) + 1 colour qubit; "
                           "each channel value as an RY angle"}
    return _model(f"MCQI {side}x{side} colour image", labels, cols, meta)


def mcqi_decode(dist, meta):
    side = meta["side"]; npos = 2 * int(math.log2(side)); N = side * side
    tot = np.zeros((N, 4)); one = np.zeros((N, 4))
    for key, w in dist.items():
        b = _bits(key); k = sum(b[i] << i for i in range(npos)); ch = b[npos] + 2 * b[npos + 1]
        tot[k, ch] += w; one[k, ch] += w * b[npos + 2]
    est = np.arcsin(np.sqrt(np.clip(one / np.maximum(tot, 1e-300), 0, 1))) * 2 / math.pi * 255
    pixels = []
    for k in range(N):
        true = meta["input_rgb"][k]
        out = [int(round(v)) for v in est[k, :3]]
        pixels.append({"k": k, "x": k % side, "y": k // side, "weight": float(tot[k].sum()),
                       "in": true, "out": out,
                       "fields": [{"name": MCQI_CH[i], "true": float(true[i]), "est": float(est[k, i])} for i in range(3)]})
    m = _metrics([p["in"] for p in pixels], [p["out"] for p in pixels])
    return {"model": "MCQI", "side": side, "pixels": pixels, **m}


# --------------------------------------------------------------- AFQIRHSI
AFQ_ALPHA_TEXT = "pi/255"
AFQ_ALPHA = np.pi / 255
AFQ_DIRS = [(-1, 0), (1, 0), (0, -1), (0, 1)]          # up, down, left, right
AFQ_LABELS = ["pos0", "pos1", "adj_U", "adj_D", "adj_L", "adj_R", "col0", "col1", "inten"]


def rgb_to_hsi(rgb: np.ndarray):
    r, g, b = [rgb[..., i].astype(float) for i in range(3)]
    i = (r + g + b) / 3
    s = 1 - 3 * np.minimum(np.minimum(r, g), b) / np.maximum(r + g + b, 1e-9)
    num = 0.5 * ((r - g) + (r - b))
    den = np.sqrt((r - g) ** 2 + (r - b) * (g - b)) + 1e-9
    h = np.degrees(np.arccos(np.clip(num / den, -1, 1)))
    return np.where(b > g, 360 - h, h), s, i


def hsi_to_rgb(h: float, s: float, i: float) -> list[int]:
    """Inverse of rgb_to_hsi for one pixel (Gonzalez & Woods)."""
    h = float(h) % 360

    def f(hh):
        return i * (1 + s * np.cos(np.radians(hh)) / np.cos(np.radians(60 - hh)))
    if h < 120:
        b = i * (1 - s); r = f(h); g = 3 * i - (r + b)
    elif h < 240:
        r = i * (1 - s); g = f(h - 120); b = 3 * i - (r + g)
    else:
        g = i * (1 - s); b = f(h - 240); r = 3 * i - (g + b)
    return [int(round(min(255, max(0, v)))) for v in (r, g, b)]


def _adjacency(I: np.ndarray, threshold: float) -> np.ndarray:
    side = I.shape[0]
    c = np.zeros((side, side, 4), dtype=int)
    for y in range(side):
        for x in range(side):
            for d, (dy, dx) in enumerate(AFQ_DIRS):
                ny, nx = y + dy, x + dx
                if 0 <= ny < side and 0 <= nx < side:
                    c[y, x, d] = int(abs(I[y, x] - I[ny, nx]) > threshold)
    return c


def afqirhsi_2x2(rgb=None, edge_threshold: float = 40.0):
    """AFQIRHSI circuit for a 2x2 RGB image (9 qubits), same construction as
    talk/qiskit/afqirhsi_2x2_qiskit.py, expressed as drag-and-drop columns."""
    rgb = default_image(2) if rgb is None else rgb
    arr = _check_image(np.array(rgb, dtype=float).reshape(4, 3), 2).reshape(2, 2, 3)
    h, s, I = rgb_to_hsi(arr)
    c = _adjacency(I, float(edge_threshold)).reshape(4, 4)
    th_h = (h / 360 * np.pi / 2).flatten()
    th_s = (s * np.pi / 2).flatten()
    If = I.flatten()
    n = 9
    pos = lambda k: _ctrls([0, 1], k)

    cols = [_col(n, {0: H, 1: H, 7: H, 8: H}), _col(n, {q: BAR for q in range(n)})]
    for k in range(4):                                   # Q stage
        for d in range(4):
            if c[k, d]:
                cols.append(_col(n, {**pos(k), 2 + d: X}))
        cols.append(_col(n, {**pos(k), 8: {"g": "p", "p": [f"{AFQ_ALPHA_TEXT}*{If[k]:.6g}"]}}))
    cols.append(_col(n, {8: H}))
    cols.append(_col(n, {q: BAR for q in range(n)}))
    for k in range(4):                                   # R stage
        cols.append(_col(n, {**pos(k), 7: ACTRL, 6: {"g": "ry", "p": [f"2*{th_h[k]:.9g}"]}}))
        cols.append(_col(n, {**pos(k), 7: CTRL, 6: {"g": "ry", "p": [f"2*{th_s[k]:.9g}"]}}))
    cols.append(_col(n, {q: MEAS for q in range(n)}))

    pixels = []
    for k in range(4):
        y, x = divmod(k, 2)
        pixels.append({"k": k, "rgb": [int(v) for v in arr[y, x]], "H": float(h[y, x]),
                       "S": float(s[y, x]), "I": float(I[y, x]), "adj": [int(v) for v in c[k]]})
    meta = {"template": "qimage", "model": "AFQIRHSI", "side": 2, "edge_threshold": float(edge_threshold),
            "input_rgb": arr.reshape(4, 3).astype(int).tolist(), "pixels": pixels,
            "description": "AFQIRHSI 2x2: position (2), adjacency U/D/L/R (4), HSI colour (2), "
                           "Fourier-phase intensity (1) = 9 qubits"}
    return _model("AFQIRHSI 2x2 colour image", AFQ_LABELS, cols, meta)


def afqirhsi_decode(dist: dict, meta: dict) -> dict:
    """I from P(inten=0|k) = cos^2(alpha I/2); H, S from the colour qubit; adjacency by majority."""
    nk = np.zeros(4); n0 = np.zeros(4)
    hue = np.zeros((4, 2)); sat = np.zeros((4, 2)); adj = np.zeros((4, 4))
    for key, v in dist.items():
        b = _bits(key)
        if len(b) < 9:
            continue
        k = b[0] + 2 * b[1]
        nk[k] += v
        n0[k] += v * (b[8] == 0)
        adj[k] += v * np.array(b[2:6])
        (sat if b[7] else hue)[k] += [v, v * b[6]]
    pixels = []
    for k in range(4):
        t = meta["pixels"][k]
        if nk[k] == 0:
            pixels.append({"k": k, "x": k % 2, "y": k // 2, "weight": 0.0, "in": t["rgb"], "out": [0, 0, 0], "fields": []})
            continue
        I_est = 2 * np.arccos(np.sqrt(np.clip(n0[k] / nk[k], 0, 1))) / AFQ_ALPHA
        th_h = np.arcsin(np.sqrt(hue[k, 1] / hue[k, 0])) if hue[k, 0] else 0.0
        th_s = np.arcsin(np.sqrt(sat[k, 1] / sat[k, 0])) if sat[k, 0] else 0.0
        H_est, S_est = th_h / (np.pi / 2) * 360, th_s / (np.pi / 2)
        adj_est = [int(a > nk[k] / 2) for a in adj[k]]
        pixels.append({"k": k, "x": k % 2, "y": k // 2, "weight": float(nk[k]), "in": t["rgb"],
                       "out": hsi_to_rgb(H_est, S_est, I_est),
                       "fields": [{"name": "I", "true": t["I"], "est": float(I_est)},
                                  {"name": "H (°)", "true": t["H"], "est": float(H_est)},
                                  {"name": "S", "true": t["S"], "est": float(S_est)},
                                  {"name": "adj U,D,L,R", "true": ",".join(map(str, t["adj"])),
                                   "est": ",".join(map(str, adj_est))}]})
    m = _metrics([p["in"] for p in pixels], [p["out"] for p in pixels])
    return {"model": "AFQIRHSI", "side": 2, "pixels": pixels, **m}


# ------------------------------------------------------------------ registry
MODELS = {
    "FRQI":     {"build": frqi, "decode": frqi_decode, "sides": [2, 4], "color": False,
                 "qubits": "2n + 1", "ref": "Le, Dong & Hirota, Quantum Inf. Process. 10 (2011)"},
    "NEQR":     {"build": neqr, "decode": neqr_decode, "sides": [2, 4], "color": False,
                 "qubits": "2n + q", "ref": "Zhang, Lu, Gao & Wang, Quantum Inf. Process. 12 (2013)"},
    "MCQI":     {"build": mcqi, "decode": mcqi_decode, "sides": [2, 4], "color": True,
                 "qubits": "2n + 3", "ref": "Sun, Iliyasu, Yan, Dong & Hirota, J. Adv. Comput. Intell. 17 (2013)"},
    "AFQIRHSI": {"build": lambda rgb=None, side=2, **kw: afqirhsi_2x2(rgb, kw.get("edge_threshold", 40.0)),
                 "decode": afqirhsi_decode, "sides": [2], "color": True,
                 "qubits": "2n + 4 + 2 + 1", "ref": "This project (adjacency Fourier QIR of HSI)"},
}


def build_image_circuit(model: str, rgb=None, side: int = 2, edge_threshold: float = 40.0, bits=None):
    if model not in MODELS:
        raise ValueError(f"unknown image model '{model}'")
    side = int(side)
    if side not in MODELS[model]["sides"]:
        raise ValueError(f"{model} supports image sizes {MODELS[model]['sides']} here")
    if model == "AFQIRHSI":
        return afqirhsi_2x2(rgb, edge_threshold)
    if model == "NEQR":
        return neqr(rgb, side, bits)
    return MODELS[model]["build"](rgb, side)


def decode(meta: dict, counts: dict, probabilities: dict) -> dict | None:
    """Decode an image circuit from sampled counts and from exact probabilities."""
    model = meta.get("model") or ("AFQIRHSI" if meta.get("template") == "afqirhsi_2x2" else None)
    if meta.get("template") not in ("qimage", "afqirhsi_2x2") or model not in MODELS:
        return None
    dec = MODELS[model]["decode"]
    shots = dec(counts, meta)
    exact = dec(probabilities, meta)
    for p, e in zip(shots["pixels"], exact["pixels"]):
        p["out_exact"] = e["out"]
    shots["exact"] = {"mse": exact["mse"], "psnr": exact["psnr"]}
    shots["description"] = meta.get("description", "")
    shots["ref"] = MODELS[model]["ref"]
    return shots


def models_info():
    return {k: {"sides": v["sides"], "color": v["color"], "qubits": v["qubits"], "ref": v["ref"]}
            for k, v in MODELS.items()}
