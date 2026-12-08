# TSM-CAM

TSM-CAM compares quantum and classical route optimization for Cambodia. Choose a depot and up to three destinations, then click **Optimize route** to see both round trips on separate maps. The app uses straight-line Haversine distances and shows each solver's route, distance, estimated flight time, and compute time.

## AI Usage Declaration

Artificial intelligence tools were used during the development of this project. For details about the tools refer to
[AI_USAGE.md](./AI_USAGE.md).

**[Try the cloud demo](https://tsm-cam.onrender.com/)** · [Health check](https://tsm-cam.onrender.com/api/health)

## Solvers

| Engine | How it works |
| --- | --- |
| Quantum · QAOA | Uses Qiskit Aer to simulate a circuit with a permutation-swap mixer. It decodes the most frequently measured bitstring into a route. |
| Classical · Held–Karp | Uses dynamic programming to find the exact shortest tour on the same distance matrix. |

## Core Application Structure

This tree shows the core backend and frontend files. The quantum and classical implementations are in `app/quantum/` and `app/classical/`, respectively. `app/main.py` is the entry point that connects these components. Other files omitted from this tree are used for testing.

```text
tsm-cam/
├── app/                      # Python backend
│   ├── main.py               # FastAPI setup, solver dispatch, and route endpoints
│   ├── schemas.py            # Request and response models
│   ├── map/                  # Map services and route display data
│   │   ├── api.py            # Map page, tiles, and location endpoints
│   │   ├── locations.py      # Geocoding, boundaries, and OSRM adapters
│   │   ├── places.py         # Offline place search
│   │   └── routes.py         # Route geometry and leg formatting
│   ├── classical/            # Input preparation and classical optimization
│   │   ├── preparation.py    # Input names/pins → coordinates → distance matrix
│   │   ├── distances.py      # Haversine formula and weighted adjacency matrix
│   │   └── held_karp.py      # Exact shortest round trip
│   └── quantum/              # Quantum route optimization
│       ├── qaoa.py           # QAOA optimization, sampling, and results
│       ├── config.py         # Quantum experiment settings
│       ├── hamiltonian.py    # Graph, QUBO, and Ising encoding
│       ├── mixer.py          # Feasibility-preserving permutation mixer
│       ├── decoding.py       # Bitstring validation and tour decoding
│       └── noise.py          # Noise model, circuit folding, and ZNE
├── templates/                # Frontend HTML
│   └── index.html
└── static/                   # Frontend styles and JavaScript
    ├── style.css
    ├── scripts/
    │   ├── app.js
    │   ├── config.js
    │   ├── state.js
    │   ├── map.js
    │   ├── markers.js
    │   ├── route_layers.js
    │   ├── animation.js
    │   ├── form.js
    │   ├── locations.js
    │   └── ui.js
    └── vendor/               # Bundled map libraries
        ├── leaflet/
        └── maplibre/
```

## Run locally

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
TSM_OFFLINE=1 python -m uvicorn app.main:app --reload
```

Open [localhost:8000](http://127.0.0.1:8000/). QAOA settings are in [config.py](app/quantum/config.py).

![TSM-CAM solver comparison](demo.jpg)
