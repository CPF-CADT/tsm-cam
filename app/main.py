from math import isclose
from pathlib import Path
import logging
import time

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from .map.api import router as map_router
from .classical.preparation import DuplicateLocationsError, RouteProblem, prepare_route
from .classical.held_karp import held_karp_tour
from .map.routes import make_leg_results, make_mock_route
from .quantum.config import QAOA_CONFIG
from .quantum.qaoa import solve_qaoa
from .schemas import (
    QuantumRun,
    RouteComparisonRequest,
    RouteComparisonResponse,
    RouteInputs,
    RouteRequest,
    RouteResponse,
    SolverComparisonResult,
    SolverMode,
)


logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent.parent
app = FastAPI(title="TSM-CAM Route Optimizer", version="0.1.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(map_router)


@app.get("/api/health")
@app.get("/health")
def health():
    return {"status": "ok"}


def _solve_route(
    request: RouteInputs, problem: RouteProblem, solver: SolverMode, *, fresh_quantum: bool = False,
) -> RouteResponse:
    locations, distances, durations = problem.locations, problem.distances, problem.durations
    selected_bitstring = None
    counts = {}
    quantum_run = None
    quantum_ms = 0.0
    classical_solver_ms = 0.0
    if solver in ("quantum", "quantum_error"):
        result = solve_qaoa(
            distances, gamma=request.gamma, beta=request.beta, shots=request.shots, fresh=fresh_quantum,
            with_error=solver == "quantum_error",
        )
        if result.tour is None:
            raise HTTPException(
                status_code=422,
                detail="The most frequent quantum measurement did not encode a valid tour.",
            )
        tour = result.tour
        selected_bitstring = result.bitstring
        counts = result.counts
        quantum_ms = result.compute_ms
        quantum_run = QuantumRun(
            layers=result.layers,
            cvar_alpha=QAOA_CONFIG.cvar_alpha if result.layers else None,
            qubits=result.qubits,
            shots=sum(counts.values()),
            selected_count=counts[selected_bitstring],
            objective_evaluations=result.evaluations,
            seed=QAOA_CONFIG.seed,
            cached=result.cached,
        )
        message = (
            ("Noisy QAOA with ZNE selected the mitigated most likely tour" if solver == "quantum_error" else "Ideal QAOA selected the most frequently measured tour")
            if result.layers else "Sampled the only possible tour on one qubit"
        )
    else:
        classical_solver_started = time.perf_counter()
        tour = held_karp_tour(distances)
        classical_solver_ms = (time.perf_counter() - classical_solver_started) * 1000
        message = "Held–Karp selected the shortest tour by straight-line distance"

    route = make_mock_route(locations, tour, distances, durations)
    ordered_names = [locations[index]["query"] for index in tour]
    legs = make_leg_results(route, locations, tour)
    timings_ms = {
        "classical_solver": round(classical_solver_ms, 3),
        "quantum_qaoa": round(quantum_ms, 3),
    }
    return RouteResponse(
        status="success",
        solver=solver,
        message=message,
        locations=locations,
        order=tour,
        ordered_names=ordered_names,
        distance_meters=route["distance"],
        duration_seconds=route["duration"],
        geometry=route.get("geometry"),
        legs=legs,
        selected_bitstring=selected_bitstring,
        top_measurements=dict(sorted(counts.items(), key=lambda item: item[1], reverse=True)[:10]),
        quantum_run=quantum_run,
        winner=solver,
        quantum_ordered_names=ordered_names if solver in ("quantum", "quantum_error") else [],
        quantum_distance_meters=route["distance"] if solver in ("quantum", "quantum_error") else None,
        quantum_bitstring=selected_bitstring,
        classical_ordered_names=ordered_names if solver == "classical" else [],
        classical_distance_meters=route["distance"] if solver == "classical" else None,
        timings_ms=timings_ms,
    )


@app.post("/api/routes/optimize", response_model=RouteResponse)
def optimize_route(request: RouteRequest):
    started = time.perf_counter()
    try:
        problem = prepare_route(request)
        route = _solve_route(request, problem, request.solver_mode)
        route.timings_ms.update(problem.preparation_ms, total=round((time.perf_counter() - started) * 1000, 2))
        return route
    except DuplicateLocationsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/routes/compare", response_model=RouteComparisonResponse)
def compare_routes(request: RouteComparisonRequest):
    started = time.perf_counter()
    try:
        problem = prepare_route(request)
    except DuplicateLocationsError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    results = {}
    for solver in dict.fromkeys((request.left_solver, request.right_solver)):
        try:
            route = _solve_route(request, problem, solver, fresh_quantum=request.fresh_quantum)
            results[solver] = SolverComparisonResult(solver=solver, route=route)
        except HTTPException as exc:
            results[solver] = SolverComparisonResult(solver=solver, error=exc.detail)
        except Exception:
            logger.exception("Comparison solver failed: %s", solver)
            results[solver] = SolverComparisonResult(solver=solver, error="The solver could not complete this route.")

    gap = None
    quantum_key = next((key for key in ("quantum", "quantum_error") if key in results), None)
    if "classical" in results and quantum_key:
        classical = results["classical"].route
        quantum = results[quantum_key].route
        if classical and quantum:
            exact = classical.distance_meters
            sampled = quantum.distance_meters
            if exact is not None and sampled is not None:
                if isclose(exact, sampled, rel_tol=1e-12, abs_tol=1e-8):
                    gap = 0.0
                elif exact > 0:
                    gap = 100 * (sampled - exact) / exact

    return RouteComparisonResponse(
        left=results[request.left_solver],
        right=results[request.right_solver],
        optimality_gap_pct=gap,
        timings_ms={
            **problem.preparation_ms,
            "total": round((time.perf_counter() - started) * 1000, 2),
        },
    )
