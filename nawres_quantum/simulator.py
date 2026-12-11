"""Running circuits: counts, exact probabilities, statevector, Bloch vectors, stats."""
from __future__ import annotations

import base64
import io
import time

import numpy as np
from qiskit import transpile
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import DensityMatrix, Kraus, Pauli, Statevector

from .circuit_model import CircuitError, build, normalise
from .qimage import decode as decode_image

MAX_SHOTS = 100_000
_PAULI = {k: Pauli(k).to_matrix() for k in "IXYZ"}


def _depolarizing(p: float) -> Kraus:
    """Single-qubit depolarizing channel: rho -> (1-p) rho + p I/2."""
    return Kraus([np.sqrt(1 - 3 * p / 4) * _PAULI["I"]] + [np.sqrt(p / 4) * _PAULI[k] for k in "XYZ"])


def noisy_state(core, p1: float, p2: float) -> DensityMatrix:
    """Evolve |0..0> through `core` with depolarizing noise after every gate.

    p1 is applied to the qubit of each single-qubit gate; p2 to every qubit of
    each multi-qubit gate (independent single-qubit channels, a simple model).
    """
    rho = DensityMatrix.from_label("0" * core.num_qubits)
    ch1, ch2 = _depolarizing(p1), _depolarizing(p2)
    for inst in core.data:
        if inst.operation.name == "barrier":
            continue
        qargs = [core.find_bit(q).index for q in inst.qubits]
        rho = rho.evolve(inst.operation, qargs)
        ch, p = (ch1, p1) if len(qargs) == 1 else (ch2, p2)
        if p > 0:
            for q in qargs:
                rho = rho.evolve(ch, [q])
    return rho


def circuit_text(qc) -> str:
    """Circuit diagram drawn by Qiskit as text (no extra packages needed)."""
    return str(qc.draw("text", fold=-1))


def circuit_png(qc, dpi: int = 110) -> str | None:
    """Circuit diagram drawn by Qiskit (matplotlib), as a base64 PNG.

    Returns None when matplotlib is not installed (e.g. a slim serverless build);
    the UI then shows the text drawing instead.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
    except (ImportError, AttributeError):    # not installed (or only a stray folder named matplotlib)
        return None
    import matplotlib.pyplot as plt
    fig = qc.draw("mpl", fold=-1, style={"name": "iqp"})
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def circuit_stats(qc) -> dict:
    tq = transpile(qc, basis_gates=["u", "cx"], optimization_level=1, seed_transpiler=7)
    ops = {k: int(v) for k, v in qc.count_ops().items()}
    tops = {k: int(v) for k, v in tq.count_ops().items()}
    gate_count = sum(v for k, v in ops.items() if k not in ("measure", "barrier"))
    return {
        "qubits": qc.num_qubits, "clbits": qc.num_clbits, "depth": qc.depth(lambda i: i.operation.name != "barrier"),
        "gates": gate_count, "ops": ops,
        "transpiled": {"basis": ["u", "cx"], "depth": tq.depth(lambda i: i.operation.name != "barrier"),
                       "gates": sum(v for k, v in tops.items() if k not in ("measure", "barrier")),
                       "cx": tops.get("cx", 0), "ops": tops},
    }


def draw(model: dict, auto_measure: bool = True) -> dict:
    built = build(model, auto_measure)
    return {"image": circuit_png(built.qc), "text": circuit_text(built.qc), "stats": circuit_stats(built.qc)}


def run(model: dict, shots: int = 1024, seed: int | None = None, noise: dict | None = None,
        auto_measure: bool = True, include_image: bool = True) -> dict:
    t0 = time.perf_counter()
    m = normalise(model)
    shots = int(shots)
    if not 1 <= shots <= MAX_SHOTS:
        raise CircuitError(f"Shots must be between 1 and {MAX_SHOTS}")
    seed = None if seed in (None, "") else int(seed)
    noise = noise or {}
    p1, p2, pr = (float(noise.get(k) or 0) for k in ("p1", "p2", "readout"))
    for name, p in (("p1", p1), ("p2", p2), ("readout", pr)):
        if not 0 <= p <= 1:
            raise CircuitError(f"Noise {name} must be between 0 and 1")

    built = build(m, auto_measure)
    qc, measured, n = built.qc, built.measured, m["num_qubits"]
    core = qc.remove_final_measurements(inplace=False)
    noisy = p1 > 0 or p2 > 0
    state = noisy_state(core, p1, p2) if noisy else Statevector(core)

    result: dict = {"num_qubits": n, "labels": m["labels"], "measured": measured,
                    "auto_measured": built.auto_measured, "shots": shots, "seed": seed,
                    "noise": {"p1": p1, "p2": p2, "readout": pr}}

    # exact distribution over the measured qubits (key: measured[0] is the rightmost bit)
    if measured:
        exact = state.probabilities_dict(qargs=measured, decimals=12)
        result["probabilities"] = {k: float(v) for k, v in sorted(exact.items()) if v > 1e-12}
    else:
        result["probabilities"] = {}

    # sampled counts
    if not measured:
        counts = {}
    elif not noisy and pr == 0:
        sampler = StatevectorSampler(seed=seed)
        counts = sampler.run([qc], shots=shots).result()[0].data.c.get_counts()
    else:
        rng = np.random.default_rng(seed)
        keys = list(result["probabilities"].keys())
        pv = np.array([result["probabilities"][k] for k in keys])
        idx = rng.choice(len(keys), size=shots, p=pv / pv.sum())
        bits = np.array([[int(ch) for ch in keys[i]] for i in idx], dtype=np.int8)
        if pr > 0:
            bits ^= (rng.random(bits.shape) < pr).astype(np.int8)
        strings, freq = np.unique(["".join(map(str, row)) for row in bits], return_counts=True)
        counts = dict(zip(strings.tolist(), freq.tolist()))
    result["counts"] = {k: int(v) for k, v in sorted(counts.items())}

    # per-qubit information
    result["qubit_p1"] = [float(state.probabilities([q])[1]) for q in range(n)]
    result["bloch"] = [[float(np.real(state.expectation_value(Pauli(p), [q]))) for p in "XYZ"] for q in range(n)]

    if noisy:
        result["purity"] = float(np.real(state.purity()))
        result["statevector"] = None
    else:
        amps = state.data
        order = range(len(amps)) if n <= 6 else np.argsort(-np.abs(amps))[:32]
        result["statevector"] = {
            "complete": n <= 6,
            "rows": [{"basis": format(int(i), f"0{n}b"), "re": float(amps[i].real), "im": float(amps[i].imag),
                      "prob": float(abs(amps[i]) ** 2), "phase": float(np.angle(amps[i]))}
                     for i in order if abs(amps[i]) > 1e-10 or n <= 3],
        }
        result["purity"] = 1.0

    result["stats"] = circuit_stats(qc)
    if include_image:
        result["image"] = circuit_png(qc)
        result["text"] = circuit_text(qc)

    result["image_decode"] = None
    if measured == list(range(n)) and m["meta"].get("template") in ("qimage", "afqirhsi_2x2"):
        try:
            result["image_decode"] = decode_image(m["meta"], result["counts"], result["probabilities"])
        except (KeyError, IndexError, ValueError, TypeError):
            result["image_decode"] = None     # circuit was edited into something else
    result["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return result
