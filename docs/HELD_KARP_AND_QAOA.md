# Held–Karp and QAOA in TSM-CAM

You start at a **depot**, visit every destination exactly once, and return to the depot. Both solvers receive the same table of straight-line distances. **Held–Karp** finds the shortest possible tour for that table. **QAOA** tunes a simulated quantum circuit and returns the tour encoded by its most frequent final measurement, if that measurement is valid.

## From the browser to the two maps

Read from top to bottom. The two branches show what each selected solver does with the shared distance table. The server processes the selected solvers in sequence.

```mermaid
flowchart TD
    A["Choose stops and click Optimize route"] --> B["Build one distance table in km"]
    B --> C["Held–Karp: find the exact shortest tour"]
    B --> D["QAOA: sample a tour"]
    C --> E["Show each route or solver error"]
    D --> E
```

Use this as the main activity diagram in a report or presentation. In the implementation section, give each solver its own small diagram. Keep the tuning details with the QAOA diagram so the reader can follow the browser request without first learning how the circuit works.

## One input for both solvers

Suppose A is the depot and you enter B, C, and D in that order. The app gives A index `0` and the destinations indices `1`, `2`, and `3`. So `[0, 1, 2, 3, 0]` means **A → B → C → D → A**. For a real request, the server builds a distance table from the selected coordinates using the Haversine formula. We’ll use these made-up distances in kilometers.

| From / to | A (0) | B (1) | C (2) | D (3) |
| --- | ---: | ---: | ---: | ---: |
| **A (0)** | 0 | 2 | 6 | 4 |
| **B (1)** | 2 | 0 | 3 | 5 |
| **C (2)** | 6 | 3 | 0 | 2 |
| **D (3)** | 4 | 5 | 2 | 0 |

To check a tour by hand, read one cell per leg. A → B → C → D → A costs `2 + 3 + 2 + 4 = 11 km`.

## How Held–Karp builds the shortest tour

At each step, ask **“What is the cheapest way to visit this exact group of stops, finishing at this particular stop?”** The code saves the answer in `best`, along with the previous stop. Two partial trips that cover the same stops and finish at the same place have the same options from there, so Held–Karp only needs to keep the cheaper one. This reuse of partial answers is called **dynamic programming**.

```mermaid
flowchart TD
    H1["Save the cost from A to each stop"] --> H2["For each group and last stop, try each possible previous stop"]
    H2 --> H3["Add the return to A and pick the lowest total"]
    H3 --> H4["Follow saved previous stops to recover the tour"]
```

Follow the branch where **D is the last destination**.

| Stops visited | Last stop | Cheapest partial trip | Distance so far |
| --- | --- | --- | ---: |
| B | B | A → B | 2 km |
| B, C | C | A → B → C | 5 km |
| B, C, D | D | A → B → C → D | 7 km |

To fill the last row, the code tries arriving at D from C or B. Arriving from C costs `5 + 2 = 7 km`. Arriving from B costs `9 + 5 = 14 km` because the cheapest way to visit B and C and end at B is A → C → B. It saves the 7 km cost with C as D’s previous stop.

Once every destination has been visited, the code tries each final leg back to A. Ending at D gives `7 + 4 = 11 km`, ending at C gives `9 + 6 = 15 km`, and ending at B gives `9 + 2 = 11 km`. The code picks B in the tie because it checks the destination indices in input order. It then works backward through the saved previous stops and returns **A → D → C → B → A**.

In the code, a **bit mask** represents the visited group. For example, `0b011` means B and C have been visited. The second part of the key stores the last stop, so `best[0b011, 2]` is `(5, 1)` for this table. That means 5 km so far, with B as the stop before C. [Follow `held_karp_tour()`](../app/classical/held_karp.py#L4).

## How QAOA turns a measured bit string into a tour

QAOA stands for **Quantum Approximate Optimization Algorithm**. For three destinations, the implementation uses a 3 × 3 grid of bits, with one qubit for each cell. A row is a destination. A column is its visit position. Each row and each column must have exactly one `1`. The depot is already fixed at both ends.

```mermaid
flowchart TD
    Q1["Prepare a valid starting order"] --> Q2["Build the cost model and swap mixer"]
    Q2 --> Q3["COBYLA tries circuit settings and evaluates their sampled costs"]
    Q3 --> Q4["Measure the circuit using the tuned settings"]
    Q4 --> Q5["Decode the most frequent bit string"]
    Q5 -->|Valid| Q6["Return the tour"]
    Q5 -->|Invalid| Q7["Report a QAOA error"]
```

1. **Build the model.** The circuit starts with D → C → B, the reverse of the input order. The cost includes leaving A, traveling between destinations, and returning to A. The code scales the distances for the circuit and adds a penalty when a row or column has zero or multiple ones. Qiskit turns this model into a circuit cost operator called a *Hamiltonian*. [See how the model is built](../app/quantum/qaoa.py#L63).
2. **Tune the circuit.** The cost step uses the Hamiltonian. The *swap mixer* lets the circuit explore different visit orders by exchanging two destinations. COBYLA, a classical optimizer, tries different angle settings called `gamma` and `beta`. With the default settings, it evaluates each attempt using the mean sampled cost. [See how the mixer swaps two destinations](../app/quantum/qaoa.py#L99).
3. **Read the result.** Qiskit Aer measures the tuned circuit 1,024 times by default. The code picks the most frequent bit string and checks the grid rules. With one destination, it measures the only possible order directly and skips the tuning step. [Follow `_run_qaoa()`](../app/quantum/qaoa.py#L160) and [check the default settings](../app/quantum/config.py#L7).

### Read the grid by columns

Suppose the most frequent bit string is `001100010`. The code reverses it into `010001100` before filling the grid row by row.

| Destination | First | Second | Third |
| --- | ---: | ---: | ---: |
| B | 0 | **1** | 0 |
| C | 0 | 0 | **1** |
| D | **1** | 0 | 0 |

Read across the **column headers**. The `1` in **First** belongs to D, **Second** to B, and **Third** to C. The decoder inserts A at both ends and returns `[0, 3, 1, 2, 0]`, which costs `4 + 5 + 3 + 6 = 18 km`. This tour is valid because it visits every destination once and returns to A. Its distance is **7 km longer** than the 11 km optimum. If the measurement were all zeros, the decoder would reject it because the rows and columns are empty. [Follow `decode_tour()`](../app/quantum/qaoa.py#L118).

## Compare the results

The browser’s comparison request uses Held–Karp as the exact baseline when both solvers return a tour. The **optimality gap** is the extra distance traveled by QAOA as a percentage of the exact minimum. The 18 km decoding example would give `(18 − 11) / 11 × 100 ≈ 63.6%`. In a run of the example table using the defaults, QAOA returned **A → B → C → D → A**. It cost 11 km, giving a **0%** gap. Held–Karp returned the reverse order. Both directions cost the same because the table is symmetric. [Follow the gap calculation](../app/main.py#L350).

## Follow the implementation in your editor

| Activity in the diagram | Where to start | What to look for |
| --- | --- | --- |
| Click **Optimize route** | [Form submit handler](../static/scripts/form.js#L32) | Sends the depot, destinations, and selected solvers to `POST /api/routes/compare`. |
| Build one distance table | [`compare_routes()`](../app/main.py#L330) → [`_prepare_route()`](../app/main.py#L196) → [`build_straight_distance_matrix()`](../app/classical/locations.py#L250) | Resolves the coordinates once and stores the table in `problem.distances`. |
| Run Held–Karp or QAOA | [`_solve_route()`](../app/main.py#L242) → [`held_karp_tour()`](../app/classical/held_karp.py#L4) or [`solve_qaoa()`](../app/quantum/qaoa.py#L130) | Held–Karp fills `best`. QAOA chooses the largest entry in `counts` and calls `decode_tour()` on a fresh run. |
| Show results | [Route formatting](../app/main.py#L284) → [Browser rendering](../static/scripts/form.js#L64) | The server turns each tour into ordered names, distance in meters, and map geometry. The browser draws each successful route. |

To follow a real click in a debugger, start at `compare_routes()`. Step over `_prepare_route()` and inspect `problem.distances`. Then step into `_solve_route()` for each solver. Look at `best` after Held–Karp fills it, and `counts` before QAOA decodes a tour. If an identical QAOA request is already cached, restart the local server before tracing the circuit again.

### Run the example without the browser

From the repository root, with the project’s Python environment active, run the following. The example supplies the distance table directly so you can focus on the solvers.

```bash
python - <<'PY'
from itertools import pairwise

from app.classical.held_karp import held_karp_tour
from app.quantum.config import QAOA_CONFIG
from app.quantum.qaoa import solve_qaoa

distances = [[0, 2, 6, 4], [2, 0, 3, 5], [6, 3, 0, 2], [4, 5, 2, 0]]
exact = held_karp_tour(distances)
sampled = solve_qaoa(
    distances,
    shots=QAOA_CONFIG.shots,
    gamma=QAOA_CONFIG.initial_gamma,
    beta=QAOA_CONFIG.initial_beta,
    fresh=True,
)

for name, tour in [("Held–Karp", exact), ("QAOA", sampled.tour)]:
    if tour is None:
        print(name, "returned an invalid measurement")
        continue
    total_km = sum(distances[start][end] for start, end in pairwise(tour))
    print(name, tour, f"{total_km} km")

print("Most frequent QAOA bit string:", sampled.bitstring)
PY
```
