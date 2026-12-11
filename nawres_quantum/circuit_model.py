"""Circuit model of Nawres Quantum.

A circuit is stored as plain JSON so the browser, the files on disk and the
Python engine all share one format:

    {
      "name": "Bell state",
      "num_qubits": 2,
      "labels": ["q0", "q1"],                # optional wire names
      "columns": [                           # time steps, left to right
        [{"g": "h"}, null],
        [{"g": "ctrl"}, {"g": "x"}],
        [{"g": "measure"}, {"g": "measure"}]
      ],
      "meta": {}                             # optional, e.g. template info
    }

Each column holds one cell per qubit. Column semantics (as in most visual
circuit editors): every "ctrl" (closed dot, control on |1>) and "actrl"
(open dot, control on |0>) in a column controls every gate in that column.
Two "swap" cells in one column form a SWAP. "measure" writes the qubit to a
classical bit. "barrier" cells form a barrier on those qubits.
"""
from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass, field

from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister
from qiskit.circuit.library import (
    HGate, PhaseGate, RXGate, RYGate, RZGate, SdgGate, SGate, SwapGate, SXGate,
    TdgGate, TGate, UGate, XGate, YGate, ZGate,
)

MAX_QUBITS = 10
MAX_COLUMNS = 200

# ----------------------------------------------------------------------------
# Gate catalogue (single source of truth for the UI and the engine)
# ----------------------------------------------------------------------------
GATES: dict[str, dict] = {
    "h":   {"label": "H",  "group": "Single-qubit", "nparams": 0, "cls": HGate,   "doc": "Hadamard: |0> -> |+>"},
    "x":   {"label": "X",  "group": "Single-qubit", "nparams": 0, "cls": XGate,   "doc": "Pauli-X (NOT)"},
    "y":   {"label": "Y",  "group": "Single-qubit", "nparams": 0, "cls": YGate,   "doc": "Pauli-Y"},
    "z":   {"label": "Z",  "group": "Single-qubit", "nparams": 0, "cls": ZGate,   "doc": "Pauli-Z (phase flip)"},
    "s":   {"label": "S",  "group": "Single-qubit", "nparams": 0, "cls": SGate,   "doc": "Phase pi/2"},
    "sdg": {"label": "S†", "group": "Single-qubit", "nparams": 0, "cls": SdgGate, "doc": "Phase -pi/2"},
    "t":   {"label": "T",  "group": "Single-qubit", "nparams": 0, "cls": TGate,   "doc": "Phase pi/4"},
    "tdg": {"label": "T†", "group": "Single-qubit", "nparams": 0, "cls": TdgGate, "doc": "Phase -pi/4"},
    "sx":  {"label": "√X", "group": "Single-qubit", "nparams": 0, "cls": SXGate,  "doc": "Square root of X"},
    "rx":  {"label": "RX", "group": "Rotations", "nparams": 1, "cls": RXGate, "defaults": ["pi/2"], "pnames": ["θ"], "doc": "Rotation about X"},
    "ry":  {"label": "RY", "group": "Rotations", "nparams": 1, "cls": RYGate, "defaults": ["pi/2"], "pnames": ["θ"], "doc": "Rotation about Y"},
    "rz":  {"label": "RZ", "group": "Rotations", "nparams": 1, "cls": RZGate, "defaults": ["pi/2"], "pnames": ["θ"], "doc": "Rotation about Z"},
    "p":   {"label": "P",  "group": "Rotations", "nparams": 1, "cls": PhaseGate, "defaults": ["pi/4"], "pnames": ["λ"], "doc": "Phase e^{iλ} on |1>"},
    "u":   {"label": "U",  "group": "Rotations", "nparams": 3, "cls": UGate, "defaults": ["pi/2", "0", "pi"], "pnames": ["θ", "φ", "λ"], "doc": "General single-qubit U(θ,φ,λ)"},
    "ctrl":  {"label": "●", "group": "Controls", "nparams": 0, "doc": "Control on |1> for every gate in this column"},
    "actrl": {"label": "○", "group": "Controls", "nparams": 0, "doc": "Anti-control on |0> for every gate in this column"},
    "swap":  {"label": "×", "group": "Multi-qubit", "nparams": 0, "doc": "Place two × in one column to swap qubits"},
    "measure": {"label": "M", "group": "Measure", "nparams": 0, "doc": "Measure to a classical bit"},
    "barrier": {"label": "┊", "group": "Measure", "nparams": 0, "doc": "Barrier (stops the transpiler merging gates)"},
}
TARGET_GATES = {k for k, v in GATES.items() if "cls" in v}

# Palette shortcuts that drop several cells at once: (row offset, cell)
COMPOSITES: dict[str, dict] = {
    "cnot":    {"label": "CNOT",    "group": "Multi-qubit", "cells": [[0, {"g": "ctrl"}], [1, {"g": "x"}]], "doc": "Controlled-X"},
    "cz":      {"label": "CZ",      "group": "Multi-qubit", "cells": [[0, {"g": "ctrl"}], [1, {"g": "z"}]], "doc": "Controlled-Z"},
    "swap2":   {"label": "SWAP",    "group": "Multi-qubit", "cells": [[0, {"g": "swap"}], [1, {"g": "swap"}]], "doc": "Swap two neighbouring qubits"},
    "toffoli": {"label": "CCX",     "group": "Multi-qubit", "cells": [[0, {"g": "ctrl"}], [1, {"g": "ctrl"}], [2, {"g": "x"}]], "doc": "Toffoli (CCNOT)"},
    "cp":      {"label": "CP",      "group": "Multi-qubit", "cells": [[0, {"g": "ctrl"}], [1, {"g": "p", "p": ["pi/2"]}]], "doc": "Controlled phase"},
}


def catalogue() -> dict:
    """Gate catalogue for the browser (no Python classes)."""
    gates = {k: {kk: vv for kk, vv in v.items() if kk != "cls"} for k, v in GATES.items()}
    return {"gates": gates, "composites": COMPOSITES, "max_qubits": MAX_QUBITS}


class CircuitError(ValueError):
    """A problem in the user's circuit, shown to the user as is."""


# ----------------------------------------------------------------------------
# Safe parameter expressions: "pi/4", "2*pi/3", "-0.5", "sqrt(2)/2"
# ----------------------------------------------------------------------------
_NAMES = {"pi": math.pi, "e": math.e, "tau": math.tau}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
          "arcsin": math.asin, "arccos": math.acos, "arctan": math.atan, "exp": math.exp, "log": math.log}
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow}
_UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def eval_param(expr) -> float:
    """Evaluate a numeric expression with pi, e and a few math functions only."""
    if isinstance(expr, (int, float)) and not isinstance(expr, bool):
        return float(expr)
    text = str(expr).strip().replace("π", "pi").replace("^", "**")
    if not text or len(text) > 120:
        raise CircuitError(f"Invalid parameter '{expr}'")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in _NAMES:
            return _NAMES[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            return _BIN[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
            return _UN[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS
                and len(node.args) == 1 and not node.keywords):
            return _FUNCS[node.func.id](ev(node.args[0]))
        raise ValueError

    try:
        value = ev(ast.parse(text, mode="eval"))
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError):
        raise CircuitError(f"Invalid parameter '{expr}'. Use numbers, pi and + - * / ** sqrt sin cos.") from None
    if not math.isfinite(value):
        raise CircuitError(f"Parameter '{expr}' is not finite")
    return value


# ----------------------------------------------------------------------------
# Normalising the JSON
# ----------------------------------------------------------------------------
_LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,15}$")


def normalise(model: dict) -> dict:
    """Validate the JSON and return a clean copy (padded columns, checked gates)."""
    if not isinstance(model, dict):
        raise CircuitError("Circuit must be a JSON object")
    try:
        n = int(model.get("num_qubits", 0))
    except (TypeError, ValueError):
        raise CircuitError("num_qubits must be an integer") from None
    if not 1 <= n <= MAX_QUBITS:
        raise CircuitError(f"Number of qubits must be between 1 and {MAX_QUBITS}")
    columns = model.get("columns") or []
    if not isinstance(columns, list) or len(columns) > MAX_COLUMNS:
        raise CircuitError(f"columns must be a list of at most {MAX_COLUMNS} steps")

    clean_cols = []
    for ci, col in enumerate(columns):
        if not isinstance(col, list):
            raise CircuitError(f"Column {ci + 1} must be a list")
        cells = []
        for q in range(n):
            cell = col[q] if q < len(col) else None
            if cell is None:
                cells.append(None)
                continue
            if not isinstance(cell, dict) or cell.get("g") not in GATES:
                raise CircuitError(f"Unknown gate in column {ci + 1}, qubit {q}: {cell!r}")
            g = cell["g"]
            spec = GATES[g]
            out = {"g": g}
            if spec["nparams"]:
                params = cell.get("p") or spec.get("defaults")
                if not isinstance(params, list) or len(params) != spec["nparams"]:
                    raise CircuitError(f"{spec['label']} in column {ci + 1} needs {spec['nparams']} parameter(s)")
                for prm in params:
                    eval_param(prm)
                out["p"] = [str(prm) for prm in params]
            cells.append(out)
        clean_cols.append(cells)
    # drop trailing empty columns
    while clean_cols and all(c is None for c in clean_cols[-1]):
        clean_cols.pop()

    labels = model.get("labels") or []
    labels = [str(x) for x in labels][:n] if isinstance(labels, list) else []
    labels += [f"q{i}" for i in range(len(labels), n)]
    if len(set(labels)) != n or not all(_LABEL_RE.match(x) for x in labels):
        labels = [f"q{i}" for i in range(n)]

    return {
        "name": str(model.get("name") or "Untitled circuit")[:80],
        "num_qubits": n,
        "labels": labels,
        "columns": clean_cols,
        "meta": model.get("meta") if isinstance(model.get("meta"), dict) else {},
    }


# ----------------------------------------------------------------------------
# Column -> operations
# ----------------------------------------------------------------------------
@dataclass
class Op:
    """One operation produced from a column."""
    kind: str                     # gate name in GATES, or "measure" / "barrier"
    targets: list[int]            # target qubit(s); swap has two
    params: list[str] = field(default_factory=list)
    controls: list[tuple[int, int]] = field(default_factory=list)   # (qubit, state 0/1)


def column_ops(model: dict) -> list[Op]:
    """Turn the normalised columns into an ordered list of operations."""
    ops: list[Op] = []
    measured: set[int] = set()
    for ci, col in enumerate(model["columns"]):
        cells = [(q, c) for q, c in enumerate(col) if c is not None]
        if not cells:
            continue
        where = f"Column {ci + 1}"
        barrier = [q for q, c in cells if c["g"] == "barrier"]
        if barrier:
            if len(barrier) != len(cells):
                raise CircuitError(f"{where}: a barrier must be alone in its column")
            ops.append(Op("barrier", barrier))
            continue
        controls = [(q, 1 if c["g"] == "ctrl" else 0) for q, c in cells if c["g"] in ("ctrl", "actrl")]
        swaps = [q for q, c in cells if c["g"] == "swap"]
        meas = [q for q, c in cells if c["g"] == "measure"]
        targets = [(q, c) for q, c in cells if c["g"] in TARGET_GATES]

        if meas and controls:
            raise CircuitError(f"{where}: a measurement cannot be controlled")
        if len(swaps) not in (0, 2):
            raise CircuitError(f"{where}: SWAP needs exactly two × cells in the same column")
        if controls and not swaps and not targets:
            raise CircuitError(f"{where}: control dot(s) without a target gate")
        for q, _ in cells:
            if q in measured:
                raise CircuitError(f"{where}: qubit {q} is used after it was measured "
                                   "(measurements must be the last step on a qubit)")
        for q, c in targets:
            ops.append(Op(c["g"], [q], list(c.get("p", [])), list(controls)))
        if swaps:
            ops.append(Op("swap", swaps, [], list(controls)))
        for q in meas:
            ops.append(Op("measure", [q]))
            measured.add(q)
    return ops


def ctrl_state_int(controls: list[tuple[int, int]]) -> int:
    """Qiskit ctrl_state: bit i is the required state of control i."""
    return sum(state << i for i, (_, state) in enumerate(controls))


@dataclass
class Built:
    qc: QuantumCircuit
    measured: list[int]          # qubit measured into classical bit j = measured[j]
    auto_measured: bool


def build(model: dict, auto_measure: bool = True) -> Built:
    """Build a Qiskit QuantumCircuit from the (raw or normalised) JSON model."""
    m = normalise(model)
    n = m["num_qubits"]
    ops = column_ops(m)

    qregs = [QuantumRegister(1, name) for name in m["labels"]]
    qc = QuantumCircuit(*qregs, name=re.sub(r"\W+", "_", m["name"])[:30] or "circuit")
    qubits = list(qc.qubits)

    measured = sorted({op.targets[0] for op in ops if op.kind == "measure"})
    auto = False
    if not measured and auto_measure:
        measured, auto = list(range(n)), True
    creg = ClassicalRegister(len(measured), "c") if measured else None
    if creg is not None:
        qc.add_register(creg)
    clbit_of = {q: j for j, q in enumerate(measured)}

    for op in ops:
        if op.kind == "barrier":
            qc.barrier(*[qubits[q] for q in op.targets])
        elif op.kind == "measure":
            qc.measure(qubits[op.targets[0]], creg[clbit_of[op.targets[0]]])
        else:
            gate = SwapGate() if op.kind == "swap" else GATES[op.kind]["cls"](*[eval_param(p) for p in op.params])
            if op.controls:
                gate = gate.control(len(op.controls), ctrl_state=ctrl_state_int(op.controls), annotated=False)
            qc.append(gate, [qubits[q] for q, _ in op.controls] + [qubits[q] for q in op.targets])
    if auto:
        qc.barrier()
        qc.measure(qubits, list(creg))
    return Built(qc, measured, auto)
