"""Ready-made circuits: textbook algorithms and quantum image representations."""
from __future__ import annotations

from .qimage import (afqirhsi_2x2, afqirhsi_decode, frqi, hsi_to_rgb, mcqi, neqr,  # noqa: F401
                     rgb_to_hsi)



def _col(n: int, cells: dict) -> list:
    return [cells.get(q) for q in range(n)]


def _measure_all(n: int) -> list:
    return _col(n, {q: {"g": "measure"} for q in range(n)})


def _model(name, n, columns, labels=None, meta=None):
    return {"name": name, "num_qubits": n, "labels": labels or [f"q{i}" for i in range(n)],
            "columns": columns, "meta": meta or {}}


H, X, Z = {"g": "h"}, {"g": "x"}, {"g": "z"}
C, A, SW, M = {"g": "ctrl"}, {"g": "actrl"}, {"g": "swap"}, {"g": "measure"}


def bell():
    return _model("Bell state", 2, [_col(2, {0: H}), _col(2, {0: C, 1: X}), _measure_all(2)],
                  meta={"description": "(|00> + |11>)/√2: counts only 00 and 11"})


def ghz(n=3):
    cols = [_col(n, {0: H})] + [_col(n, {q: C, q + 1: X}) for q in range(n - 1)] + [_measure_all(n)]
    return _model(f"GHZ state ({n} qubits)", n, cols,
                  meta={"description": "(|0…0> + |1…1>)/√2"})


def superposition(n=4):
    return _model(f"Uniform superposition ({n} qubits)", n,
                  [_col(n, {q: H for q in range(n)}), _measure_all(n)],
                  meta={"description": f"All {2 ** n} outcomes with equal probability"})


def qft3():
    p = lambda e: {"g": "p", "p": [e]}
    cols = [
        _col(3, {0: X}),
        _col(3, {2: H}),
        _col(3, {1: C, 2: p("pi/2")}),
        _col(3, {0: C, 2: p("pi/4")}),
        _col(3, {1: H}),
        _col(3, {0: C, 1: p("pi/2")}),
        _col(3, {0: H}),
        _col(3, {0: SW, 2: SW}),
        _measure_all(3),
    ]
    return _model("QFT on 3 qubits (input |001>)", 3, cols,
                  meta={"description": "Quantum Fourier transform: uniform magnitudes, phases carry the input"})


def grover2():
    cols = [
        _col(2, {0: H, 1: H}),
        _col(2, {0: C, 1: Z}),          # oracle marks |11>
        _col(2, {0: H, 1: H}),
        _col(2, {0: X, 1: X}),
        _col(2, {0: C, 1: Z}),
        _col(2, {0: X, 1: X}),
        _col(2, {0: H, 1: H}),
        _measure_all(2),
    ]
    return _model("Grover search (2 qubits, marks 11)", 2, cols,
                  meta={"description": "One Grover iteration finds |11> with probability 1"})


TEMPLATES = {
    "empty":         {"title": "Empty circuit (3 qubits)", "fn": lambda: _model("Untitled circuit", 3, [])},
    "bell":          {"title": "Bell state", "fn": bell},
    "ghz3":          {"title": "GHZ state (3 qubits)", "fn": ghz},
    "superposition": {"title": "Uniform superposition (4 qubits)", "fn": superposition},
    "qft3":          {"title": "Quantum Fourier transform (3 qubits)", "fn": qft3},
    "grover2":       {"title": "Grover search (2 qubits)", "fn": grover2},
    "frqi_2x2":      {"title": "FRQI 2x2 grayscale image (3 qubits)", "fn": lambda: frqi(side=2)},
    "frqi_4x4":      {"title": "FRQI 4x4 grayscale image (5 qubits)", "fn": lambda: frqi(side=4)},
    "neqr_2x2":      {"title": "NEQR 2x2 8-bit image (10 qubits)", "fn": lambda: neqr(side=2)},
    "neqr_4x4":      {"title": "NEQR 4x4 4-bit image (8 qubits)", "fn": lambda: neqr(side=4)},
    "mcqi_2x2":      {"title": "MCQI 2x2 RGB image (5 qubits)", "fn": lambda: mcqi(side=2)},
    "mcqi_4x4":      {"title": "MCQI 4x4 RGB image (7 qubits)", "fn": lambda: mcqi(side=4)},
    "afqirhsi_2x2":  {"title": "AFQIRHSI 2x2 colour image (9 qubits)", "fn": afqirhsi_2x2},
}
