# Solver modes

Both map panels independently offer Classical (Held–Karp), Quantum (QAOA · Ideal), and Quantum (QAOA · With noise). All use the same fixed-depot closed tour and Haversine distance matrix.

- `quantum`: legacy API value, ideal Aer sampling.
- `quantum_noisy`: same ideal COBYLA angle optimization, then noisy final Aer sampling. The noise parameters are from section 7 of the companion `TSM_CAM_QAOA_CVaR_HEL_KARB copy.ipynb`: single-qubit depolarizing probability 0.0002, two-qubit probability 0.0008; no readout noise. Both final circuits are transpiled into rz/sx/x/cx gates. This is synthetic noise, not real quantum hardware.
- `classical`: exact Held–Karp baseline.

The most frequent measured assignment is selected, even if invalid; an invalid winner is reported as failure without repair or classical fallback. Cache keys distinguish noise modes. CVaR alpha remains 1.0, matching the original notebook code. ZNE is not included. The ideal and noisy results may coincide.

Run `python -m unittest discover -s tests` with the project dependencies installed. For the browser demo, select any two modes and click Optimize route.

```mermaid
flowchart TD
    A[Select depot and destinations] --> B[Haversine distance matrix]
    B --> C{Solver mode}
    C --> D[Held-Karp dynamic programming]
    C --> E[QUBO and Ising Hamiltonian]
    E --> F[QAOA and ideal COBYLA optimization]
    F --> G{Final sampling mode}
    G --> H[Ideal Aer]
    G --> I[Noisy Aer]
    H --> J[Highest-frequency bitstring]
    I --> J
    J --> K{Valid tour?}
    K -->|Yes| L[Route and performance metrics]
    K -->|No| M[Report infeasible result]
    D --> L
    L --> N[Map visualization]
```
