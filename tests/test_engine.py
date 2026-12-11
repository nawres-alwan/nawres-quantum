import math

import numpy as np
import pytest
from qiskit import QuantumCircuit, QuantumRegister
from qiskit.circuit.library import PhaseGate, RYGate, XGate
from qiskit.quantum_info import Operator, Statevector

from nawres_quantum.circuit_model import CircuitError, build, eval_param, normalise
from nawres_quantum.exporters import to_python, to_qasm
from nawres_quantum.simulator import run
from nawres_quantum.templates_lib import (TEMPLATES, afqirhsi_2x2, hsi_to_rgb, rgb_to_hsi)


def C(g, *p):
    return {"g": g, "p": list(p)} if p else {"g": g}


def test_eval_param():
    assert eval_param("pi/4") == pytest.approx(math.pi / 4)
    assert eval_param("2*π/3") == pytest.approx(2 * math.pi / 3)
    assert eval_param("sqrt(2)/2") == pytest.approx(math.sqrt(2) / 2)
    assert eval_param(-0.5) == -0.5
    for bad in ["__import__('os')", "pi.real", "x", "1/0", "[1]", "open('f')"]:
        with pytest.raises(CircuitError):
            eval_param(bad)


def test_bell_counts():
    res = run(TEMPLATES["bell"]["fn"](), shots=2000, seed=1, include_image=False)
    assert set(res["counts"]) == {"00", "11"}
    assert sum(res["counts"].values()) == 2000
    assert res["probabilities"] == pytest.approx({"00": 0.5, "11": 0.5})


def test_anti_control_and_order():
    # X on q0, then anti-control on q1 (|0>) and control on q0 (|1>) flip q2
    m = {"num_qubits": 3, "columns": [[C("x"), None, None], [C("ctrl"), C("actrl"), C("x")]]}
    res = run(m, shots=100, seed=3, include_image=False)
    assert res["counts"] == {"101": 100}          # q2 q1 q0


def test_swap_and_errors():
    m = {"num_qubits": 2, "columns": [[C("x"), None], [C("swap"), C("swap")]]}
    assert run(m, shots=10, seed=0, include_image=False)["counts"] == {"10": 10}
    with pytest.raises(CircuitError, match="SWAP"):
        build({"num_qubits": 2, "columns": [[C("swap"), None]]})
    with pytest.raises(CircuitError, match="without a target"):
        build({"num_qubits": 2, "columns": [[C("ctrl"), None]]})
    with pytest.raises(CircuitError, match="after it was measured"):
        build({"num_qubits": 1, "columns": [[C("measure")], [C("x")]]})
    with pytest.raises(CircuitError, match="between 1 and"):
        build({"num_qubits": 11, "columns": []})


def test_partial_measure():
    m = {"num_qubits": 3, "columns": [[C("x"), C("h"), C("x")], [None, None, C("measure")]]}
    res = run(m, shots=50, seed=0, include_image=False)
    assert res["measured"] == [2] and res["counts"] == {"1": 50}
    assert res["qubit_p1"] == pytest.approx([1, 0.5, 1])


def test_noise_zero_matches_and_noise_spreads():
    g = TEMPLATES["ghz3"]["fn"]()
    clean = run(g, shots=500, seed=2, include_image=False)
    noisy = run(g, shots=4000, seed=2, noise={"p1": 0.05, "p2": 0.1, "readout": 0.02}, include_image=False)
    assert clean["purity"] == pytest.approx(1)
    assert noisy["purity"] < 0.95
    assert len(noisy["counts"]) > 2
    assert sum(noisy["counts"].values()) == 4000


@pytest.mark.parametrize("tid", list(TEMPLATES))
def test_python_export_reproduces_circuit(tid):
    model = TEMPLATES[tid]["fn"]()
    code = to_python(model)
    ns = {"__name__": "export_test"}
    exec(compile(code, "<export>", "exec"), ns)
    exported = ns["qc"].remove_final_measurements(inplace=False)
    ours = build(model).qc.remove_final_measurements(inplace=False)
    assert Statevector(exported).equiv(Statevector(ours))
    if model["num_qubits"] <= 4:
        assert Operator(exported).equiv(Operator(ours))
    assert "OPENQASM 3" in to_qasm(model, 3)
    assert "OPENQASM 2" in to_qasm(model, 2)


# ----- AFQIRHSI: same state as the reference script in talk/qiskit -----------
def _reference_afqirhsi(rgb):
    """Copy of build_circuit() from talk/qiskit/afqirhsi_2x2_qiskit.py."""
    rgb = np.array(rgb, dtype=float).reshape(2, 2, 3)
    h, s, I = rgb_to_hsi(rgb)
    dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    c = np.zeros((2, 2, 4), dtype=int)
    for y in range(2):
        for x in range(2):
            for d, (dy, dx) in enumerate(dirs):
                ny, nx = y + dy, x + dx
                if 0 <= ny < 2 and 0 <= nx < 2:
                    c[y, x, d] = int(abs(I[y, x] - I[ny, nx]) > 40)
    pos, adj, col, inten = QuantumRegister(2), QuantumRegister(4), QuantumRegister(2), QuantumRegister(1)
    qc = QuantumCircuit(pos, adj, col, inten)
    th_h, th_s = (h / 360 * np.pi / 2).flatten(), (s * np.pi / 2).flatten()
    I, c = I.flatten(), c.reshape(4, 4)
    qc.h(pos); qc.h(col[1]); qc.h(inten)
    for k in range(4):
        for d in range(4):
            if c[k, d]:
                qc.append(XGate().control(2, ctrl_state=k, annotated=False), [*pos, adj[d]])
        qc.append(PhaseGate(np.pi / 255 * I[k]).control(2, ctrl_state=k, annotated=False), [*pos, inten[0]])
    qc.h(inten)
    for k in range(4):
        qc.append(RYGate(2 * th_h[k]).control(3, ctrl_state=(k << 1) | 0, annotated=False), [col[1], *pos, col[0]])
        qc.append(RYGate(2 * th_s[k]).control(3, ctrl_state=(k << 1) | 1, annotated=False), [col[1], *pos, col[0]])
    return qc


@pytest.mark.parametrize("rgb", [None, [[10, 20, 30], [200, 40, 90], [90, 90, 90], [255, 255, 0]]])
def test_afqirhsi_matches_reference(rgb):
    model = afqirhsi_2x2(rgb)
    ref = _reference_afqirhsi(rgb if rgb else [[250, 120, 100], [40, 60, 150], [60, 200, 80], [240, 230, 90]])
    ours = build(model).qc.remove_final_measurements(inplace=False)
    assert np.allclose(Statevector(ours).data, Statevector(ref).data, atol=1e-9)


def test_afqirhsi_decode():
    model = afqirhsi_2x2()
    res = run(model, shots=200_00, seed=7, include_image=False)
    dec = res["image_decode"]
    assert dec["model"] == "AFQIRHSI"
    for p in dec["pixels"]:
        f = {x["name"]: x for x in p["fields"]}
        assert abs(f["I"]["est"] - f["I"]["true"]) < 25
        assert f["adj U,D,L,R"]["est"] == f["adj U,D,L,R"]["true"]
        assert abs(f["S"]["est"] - f["S"]["true"]) < 0.1
    assert dec["exact"]["mse"] < 1.0           # exact probabilities give the image back


def test_hsi_roundtrip():
    for rgb in [(250, 120, 100), (40, 60, 150), (60, 200, 80), (240, 230, 90), (10, 200, 220)]:
        h, s, i = rgb_to_hsi(np.array(rgb, dtype=float))
        assert np.allclose(hsi_to_rgb(h, s, i), rgb, atol=1)


def test_normalise_pads_and_trims():
    m = normalise({"num_qubits": 2, "columns": [[C("h")], [None, None]], "labels": ["a", "a"]})
    assert m["columns"] == [[{"g": "h"}, None]]
    assert m["labels"] == ["q0", "q1"]


# ----- FRQI / NEQR / MCQI ------------------------------------------------------
from nawres_quantum.qimage import build_image_circuit, to_gray  # noqa: E402

IMG4 = [[(17 * k) % 256, (40 * k) % 256, (255 - 13 * k) % 256] for k in range(16)]


@pytest.mark.parametrize("side", [2, 4])
def test_frqi_state(side):
    img = IMG4[: side * side]
    model = build_image_circuit("FRQI", img, side)
    sv = Statevector(build(model).qc.remove_final_measurements(inplace=False)).data
    npos = 2 * (side.bit_length() - 1)
    gray = to_gray(np.array(img, float))
    for k in range(side * side):
        t = gray[k] / 255 * np.pi / 2
        amp = 1 / np.sqrt(side * side)
        assert sv[k] == pytest.approx(amp * np.cos(t), abs=1e-9)                 # colour |0>
        assert sv[k + (1 << npos)] == pytest.approx(amp * np.sin(t), abs=1e-9)   # colour |1>


@pytest.mark.parametrize("model,side", [("FRQI", 2), ("FRQI", 4), ("NEQR", 2), ("NEQR", 4),
                                        ("MCQI", 2), ("MCQI", 4), ("AFQIRHSI", 2)])
def test_image_models_decode(model, side):
    m = build_image_circuit(model, IMG4[: side * side], side)
    assert m["num_qubits"] <= 10
    res = run(m, shots=20000, seed=11, include_image=False)
    dec = res["image_decode"]
    assert dec["model"] == model and len(dec["pixels"]) == side * side
    assert dec["exact"]["mse"] < 1.0                     # infinite shots: exact image back
    assert dec["mse"] < (1.0 if model == "NEQR" else 200)   # NEQR is deterministic
    code = to_python(m)                                   # export still reproduces it
    ns = {"__name__": "x"}
    exec(compile(code, "<e>", "exec"), ns)
    assert Statevector(ns["qc"].remove_final_measurements(inplace=False)).equiv(
        Statevector(build(m).qc.remove_final_measurements(inplace=False)))


def test_neqr_counts_are_exact_values():
    img = IMG4[:4]
    m = build_image_circuit("NEQR", img, 2)
    res = run(m, shots=500, seed=1, include_image=False)
    gray = to_gray(np.array(img, float)).astype(int)
    expected = {format((gray[k] << 2) | k, "010b") for k in range(4)}
    assert set(res["counts"]) == expected


def test_image_errors():
    with pytest.raises(ValueError):
        build_image_circuit("AFQIRHSI", IMG4, 4)
    with pytest.raises(ValueError):
        build_image_circuit("NEQR", IMG4, 4, bits=8)
    with pytest.raises(ValueError):
        build_image_circuit("XYZ", IMG4[:4], 2)
