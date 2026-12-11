"""FastAPI server: serves the drag-and-drop UI and runs circuits with Qiskit."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Serverless hosts (e.g. Vercel) have a read-only home: keep matplotlib's cache in /tmp
os.environ.setdefault("MPLCONFIGDIR", os.path.join(tempfile.gettempdir(), "nawres_quantum_mplconfig"))

import qiskit
from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .circuit_model import CircuitError, catalogue
from .exporters import safe_filename, to_python, to_qasm
from .simulator import draw, run
from .qimage import build_image_circuit, models_info
from .templates_lib import TEMPLATES, afqirhsi_2x2

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="Nawres Quantum", version=__version__)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.exception_handler(CircuitError)
async def _circuit_error(_, exc: CircuitError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/info")
def info():
    return {"name": "Nawres Quantum", "version": __version__, "qiskit": qiskit.__version__}


@app.get("/api/gates")
def gates():
    return catalogue()


@app.get("/api/templates")
def templates():
    return [{"id": k, "title": v["title"]} for k, v in TEMPLATES.items()]


@app.get("/api/templates/{template_id}")
def template(template_id: str):
    if template_id not in TEMPLATES:
        raise HTTPException(404, f"Unknown template '{template_id}'")
    return TEMPLATES[template_id]["fn"]()


@app.post("/api/templates/afqirhsi_2x2")
def template_afqirhsi(body: dict = Body(...)):
    try:
        return afqirhsi_2x2(body.get("rgb"), float(body.get("edge_threshold", 40)))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, f"AFQIRHSI input: {exc}") from None


@app.get("/api/qimage/models")
def qimage_models():
    return models_info()


@app.post("/api/qimage")
def qimage(body: dict = Body(...)):
    try:
        return build_image_circuit(str(body.get("model", "FRQI")), body.get("rgb"), int(body.get("side", 2)),
                                   float(body.get("edge_threshold", 40)), body.get("bits"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, f"Image input: {exc}") from None


@app.post("/api/draw")
def api_draw(body: dict = Body(...)):
    return draw(body.get("circuit") or {}, bool(body.get("auto_measure", True)))


@app.post("/api/run")
def api_run(body: dict = Body(...)):
    opts = body.get("options") or {}
    return run(body.get("circuit") or {}, shots=opts.get("shots", 1024), seed=opts.get("seed"),
               noise=opts.get("noise"), auto_measure=bool(opts.get("auto_measure", True)))


@app.post("/api/export")
def api_export(body: dict = Body(...)):
    circuit = body.get("circuit") or {}
    fmt = body.get("format", "python")
    auto = bool(body.get("auto_measure", True))
    name = circuit.get("name") or "circuit"
    if fmt == "python":
        opts = body.get("options") or {}
        seed = opts.get("seed")
        text = to_python(circuit, auto, int(opts.get("shots", 1024)), None if seed in (None, "") else int(seed))
        return {"text": text, "filename": safe_filename(name, "py")}
    if fmt in ("qasm3", "qasm2"):
        text = to_qasm(circuit, 3 if fmt == "qasm3" else 2, auto)
        return {"text": text, "filename": safe_filename(name, "qasm")}
    raise HTTPException(400, f"Unknown export format '{fmt}'")
