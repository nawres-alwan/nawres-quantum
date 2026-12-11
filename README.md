# Nawres Quantum

**A drag-and-drop quantum circuit studio for quantum image representations, built on Qiskit.**

Choose the number of qubits, drag gates onto the wires, set shots, seed and noise,
press **Run**, and see the circuit, counts, exact probabilities, Bloch vectors,
statevector and circuit cost (depth, gate and CX counts before and after transpiling).
Every circuit can be exported as a runnable Qiskit script or OpenQASM.

It runs in two ways: **locally** on your own computer (no internet connection or IBM account
needed) or **online** in any web browser through the hosted version.

### Local or online: which one should I use?

| | Local app (on your computer) | Online version (web browser) |
|---|---|---|
| Circuit drawing (Circuit tab) | Qiskit **matplotlib (mpl)** drawing, downloadable as PNG | Qiskit **text** drawing |
| Everything else (editor, Run, counts, probabilities, Bloch, statevector, noise, cost, image models, export) | ✓ | ✓ |
| Installation | Needed once (`run_windows.bat`) | None, just open the link |
| Works without internet | ✓ | ✗ |

**Researchers who want the matplotlib (mpl) circuit drawings**, for example for papers or slides,
should download the program and run it locally (see *Quick start* below).
**To work directly in the browser**, use the online version: everything works the same, and the
circuit is shown as Qiskit's standard text drawing instead of the mpl picture.

![MCQI image circuit and decode](docs/screenshot_mcqi.png)

## Quick start on Windows

**Option A (double-click):** open the folder and double-click `run_windows.bat`.
The first run creates a private Python environment in `.venv` and installs the
packages (a few minutes). Later runs start at once and open
`http://localhost:8000` in your browser. Close the black window to stop.

**Option B (Anaconda Prompt):**

```bat
cd "path\to\nawres_quantum"
conda env create -f environment.yml
conda activate nawres-quantum
pip install -e . --no-deps
nawres-quantum
```

Options: `nawres-quantum --port 8080` or `--no-browser`.
Tests: `pip install -r requirements-dev.txt` then `python -m pytest -q` (or `run_tests_windows.bat`).

## Using it

| Action | How |
|---|---|
| Qubits | − / + in the toolbar (1 to 10). Click a wire name to rename it. |
| Add a gate | Drag it from the palette onto a wire (or double-click a tile to append it). |
| Move / delete | Drag a placed gate; drop it on the bin, right-click it, or select it and press Delete. |
| Controls | ● (on \|1⟩) and ○ (on \|0⟩) control **every** gate in the same column. Double-click a dot to flip it. CNOT, CZ, CCX, CP tiles drop ready-made pairs. |
| SWAP | Two × in one column. |
| Angles | Double-click RX, RY, RZ, P, U and type `pi/4`, `2*pi/3`, `sqrt(2)`… |
| Run | Shots, seed (empty = random), optional noise, then ▶ Run (Ctrl+Enter). |
| Undo / redo | Ctrl+Z / Ctrl+Y. The circuit is also kept in the browser between sessions. |
| Save / open | JSON files (`*.nq.json`), see `examples/`. |
| Export | Code tab: Qiskit Python, OpenQASM 3, OpenQASM 2. PNG button: Qiskit circuit diagram. |

**Results tabs:** Circuit (Qiskit drawing + cost), Counts (measured frequency against the
exact probability), Probabilities (table), Qubits & Bloch (P(1) and reduced Bloch
vector per qubit), Statevector (amplitude and phase), Stats (operations before and after
transpiling to {u, cx}), Code, and AFQIRHSI decode when that template is loaded.

**Bit order** follows Qiskit: the rightmost bit of an outcome is the first measured qubit.

## Quantum image representations (QIR)

The sidebar panel **Quantum image (QIR)** builds the encoding circuit of a small image.
Pick a model and size, paint the pixels (or use Demo / Gradient / Checker / Random),
press **Build image circuit**, then **Run**. The **Image decode** tab shows the input,
the image read back from the shots, and the exact limit (infinite shots), with
MSE / PSNR and a per-pixel table.

| Model | Sizes | Qubits | Idea | Reference |
|---|---|---|---|---|
| **FRQI** | 2×2, 4×4 | 2n + 1 | gray value as the angle of an RY on one colour qubit | Le, Dong & Hirota, *Quantum Inf. Process.* 10 (2011) |
| **NEQR** | 2×2 (8-bit), 4×4 (up to 6-bit) | 2n + q | gray value as a q-bit basis string (exact read-out) | Zhang, Lu, Gao & Wang, *Quantum Inf. Process.* 12 (2013) |
| **MCQI** | 2×2, 4×4 | 2n + 3 | R, G, B, α as RY angles, channel chosen by 2 selector qubits | Sun, Iliyasu, Yan, Dong & Hirota, *J. Adv. Comput. Intell.* 17 (2013) |
| **AFQIRHSI** | 2×2 | 9 | position, 4 adjacency (edge) qubits, HSI colour, Fourier-phase intensity | this project |

Pixel index k = y·side + x; position qubits are `x0, x1, …, y0, y1, …` (least significant first).
Every circuit is tested: FRQI against its analytic state, NEQR against exact basis
counts, AFQIRHSI against `talk/qiskit/afqirhsi_2x2_qiskit.py`, and all models decode
the exact image from exact probabilities.

![AFQIRHSI decode, dark theme](docs/screenshot_afqirhsi_dark.png)

## Templates

Bell, GHZ (3), uniform superposition (4), QFT (3), Grover (2 qubits), and every image
model above. The same circuits are in `examples/` as JSON files you can **Open**.

## Noise model

Optional and simple, for robustness experiments: single-qubit depolarizing
channel with probability p₁ after each single-qubit gate, p₂ on every qubit of
each multi-qubit gate, and a classical readout bit-flip probability. Noisy runs
use a density matrix (Qiskit `DensityMatrix`), so purity Tr(ρ²) is reported.

## Online version (Vercel, free, no card)

The app also runs as a serverless function on [Vercel](https://vercel.com)'s free Hobby plan.
`pyproject.toml` tells Vercel where the app is (`[tool.vercel] entrypoint`), and every push
to `main` redeploys it:

1. Sign in at [vercel.com](https://vercel.com/signup) with **Continue with GitHub** (Hobby plan, no card).
2. **Add New → Project**, import `nawres-quantum`, keep the detected settings, press **Deploy**.
3. The app is live at `https://nawres-quantum.vercel.app` (or the address Vercel shows).

To stay within the serverless size limit the online build skips matplotlib, so the Circuit tab shows
Qiskit's text drawing there. For matplotlib (mpl) drawings, run the app locally
(`run_windows.bat` or `requirements.txt`); see *Local or online* above.
The GitHub Action in `.github/workflows/ci.yml` runs the tests on every push.

Docker is still supported: `docker build -t nawres-quantum . && docker run -p 7860:7860 nawres-quantum`.

## Architecture

```
browser (HTML/CSS/JS, native drag-and-drop)
        │  JSON circuit: columns × qubits
        ▼
FastAPI server (nawres_quantum/app.py)
        │
        ├─ circuit_model.py   JSON → validated Qiskit QuantumCircuit
        ├─ simulator.py       StatevectorSampler counts, Statevector / DensityMatrix,
        │                     Bloch vectors, transpile stats, Qiskit mpl drawing
        ├─ exporters.py       Qiskit Python script, OpenQASM 2/3
        ├─ qimage.py          FRQI, NEQR, MCQI, AFQIRHSI builders and decoders
        └─ templates_lib.py   Bell, GHZ, QFT, Grover + image templates
```

Circuit JSON (one cell per qubit per column):

```json
{"name": "Bell state", "num_qubits": 2, "labels": ["q0", "q1"],
 "columns": [[{"g": "h"}, null], [{"g": "ctrl"}, {"g": "x"}], [{"g": "measure"}, {"g": "measure"}]]}
```

Gates: `h x y z s sdg t tdg sx rx ry rz p u ctrl actrl swap measure barrier`.
Parameters are strings evaluated safely (numbers, `pi`, `e`, + − × ÷ **, sqrt, sin, cos…).

---
Nawres Quantum 0.2.0 · Python · Qiskit 2.6 · FastAPI.
