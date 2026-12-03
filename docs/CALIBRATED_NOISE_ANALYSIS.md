# Noise analysis for the QAOA route notebook

This guide explains **Section 7. Noise Analysis** and **Section 8. Zero-noise extrapolation** in [TSM_CAM_QAOA_CVaR_HEL_KARB.ipynb](../TSM_CAM_QAOA_CVaR_HEL_KARB.ipynb). It follows the ideal-versus-noisy simulation exercise from Chapter 5 and applies it to the route through Phnom Penh, Takeo, Kampong Cham, and Siem Reap.

## What the experiment measures

The default route starts and ends in Phnom Penh. QAOA uses nine bits to describe which of the other three cities goes in each of the three visit positions. Only six bitstrings assign every city to exactly one position and fill every position exactly once. Any other bitstring is an invalid assignment.

Held–Karp computes the exact shortest route length using the same straight-line distance matrix. We use that answer to identify every optimal assignment, including a round trip and its reverse when they have equal length.

## Where the noise comes from

The default run uses Qiskit's `FakeGuadalupeV2`, a 16-qubit model backed by a saved IBM Guadalupe calibration snapshot. Aer uses the snapshot to build an approximate model of gate errors, qubit relaxation, and readout errors. A readout error can make a measured bit appear as 0 when it should be 1, or the other way around. The notebook prints the device name and the snapshot date. Smaller circuits that fit within seven qubits use `FakePerth`. [Qiskit Aer device noise tutorial](https://qiskit.github.io/qiskit-aer/tutorials/2_device_noise_simulation.html)

There is no manually chosen error rate. Both simulations run locally. The calibration is historical, so the result describes the saved model and the circuit tested here.

## How to run it

1. Open the notebook in a Python kernel with access to the project folder. Run the setup cell to install the dependencies, including `qiskit-ibm-runtime`.
2. Run the route, QAOA, and Held–Karp cells in order. QAOA first tunes its angles in ideal Aer. Keep the default city list and `RETURN_TO_START = True` to reproduce the four-city example.
3. Run Section 7. It keeps those optimized angles and compiles the measured circuit once for the simulated device. Compilation translates the circuit into the device's gates and routes operations through its qubit connections.
4. Aer runs that same compiled circuit twice, with the same shot count and simulator seed. The ideal run uses a plain `AerSimulator()`. The calibrated run uses `AerSimulator.from_backend(fake_backend)` to load the device's saved noise model. Each run collects 1,024 measurements by default, and each measurement is one **shot**.

The compiled circuit can use more physical wires than the nine assignment bits. Qiskit still reports the results in the original classical measurement register, which the route decoder reads.

## How to read the output

The notebook shows two **measurement histograms**. The first shows ideal Aer and the second shows Aer with IBM calibration noise. Both charts use the same vertical scale and list the valid bitstrings in order of their ideal shot counts. Teal bars show valid assignments, and an asterisk marks a shortest route. The gray **Invalid assignments** bar combines every bitstring that breaks the route rules. Add up the bars in either chart and you get its full shot count.

| Result | What it tells you |
| --- | --- |
| Valid shots | How often the measurement describes a route you can follow. |
| Optimal shots | How often the measurement reaches the exact Held–Karp distance. The percentage uses all shots, including invalid ones. |
| Most frequent bitstring | The individual measurement result that appeared most often. The invalid bar can be larger because it combines many different bitstrings. |
| Gap to Held–Karp | How many kilometers the most frequent route adds to the exact minimum. If the most frequent bitstring is invalid, the gap is unavailable. |

An optimal winning bitstring and a high optimal-shot percentage answer different questions. The winning bitstring tells you which single result was most frequent. The percentage tells you how reliably a randomly chosen shot gives a shortest route.

This experiment measures the effect of noise during final sampling with fixed angles. Testing the effect on angle training would require running the optimizer with the noisy sampler. The current `CVAR_ALPHA = 1` uses the mean sampled energy during ideal training.

## What the default run showed

This example used Qiskit 2.6.2, Aer 0.18.4, IBM Runtime 0.52.1, and seed 42. The Guadalupe snapshot was last updated on April 20, 2021. The device-compiled circuit had a depth of 2,318, meaning the compiler arranged its operations in 2,318 steps.

| Simulation | Valid shots | Optimal shots | Most frequent result |
| --- | ---: | ---: | --- |
| Ideal Aer | 1,024 of 1,024 (100.0%) | 682 of 1,024 (66.6%) | An optimal route at 654.16 km |
| Aer with IBM calibration noise | 8 of 1,024 (0.8%) | 4 of 1,024 (0.4%) | An invalid assignment |

The noise model produced 1,016 invalid measurements. Four of the eight valid measurements reached the exact shortest distance. The most frequent noisy result was itself invalid, so that result has no route distance or gap to compare. These numbers come from one run per condition and can change with the seed, software versions, or circuit layout.

## Zero-noise extrapolation (ZNE)

### Why try it?

Section 7 tells us how often QAOA found the shortest route under the saved IBM noise model. Section 8 asks whether we can make a better estimate of the circuit's success rate by measuring how it changes as we add more gate noise. The ideal simulation gives us a reference for checking whether the estimate moves in the right direction. This is an experiment in error mitigation. [IBM Quantum guide to gate folding and ZNE](https://quantum.cloud.ibm.com/docs/en/addons/qiskit-mitigation/guides/gate-folding-with-custom-extrapolation)

We measure one simple thing. A shot scores **1** if its bitstring encodes a route with the exact Held–Karp distance, including either direction of the shortest round trip. Every other shot scores **0**. The average is the fraction of all shots that found a shortest route. Using all shots lets us see the effect of invalid assignments as well as longer routes.

### Where the three scales come from

We keep the same circuit layout, optimized QAOA angles, and saved IBM calibration. The simulator still gets its error settings from that calibration. The number we choose is how many extra CX gates to run.

| Target scale | What we run |
| --- | --- |
| 1.00× | The original device-compiled circuit. |
| About 1.25× | The same circuit with about 25% more CX gates. |
| About 1.50× | The same circuit with about 50% more CX gates. |

We choose CX gates in a reproducible random order. At each chosen spot, we add two identical CX gates on the same wires. A CX gate undoes itself, so the two added gates cancel in ideal math. Under the saved noise model, the extra gates give errors more chances to occur. We run the folded circuit directly so the compiler cannot remove the added pairs. The displayed scale is the actual CX gate count divided by the original count. The values can differ slightly from the targets because gates are added in pairs. [IBM Quantum lesson on error mitigation](https://quantum.cloud.ibm.com/learning/en/courses/tools-for-quantum-advantage/error-mitigation)

We increase the number of CX gates because this lets us keep the intended calculation and the backend's calibration fixed while changing how often the circuit runs its two-qubit gates. A 1.50× scale describes the **gate count**. It does not specify how much every kind of error increased. Single-qubit gates and measurement stay in the same places, and readout errors stay active.

### How to run it and read the chart

1. Run through Section 7, then run both code cells in Section 8. If the compiled circuit has too few CX gates to make three distinct scales, the notebook skips the fit.
2. Each of the three noisy runs collects 4,096 shots by default. We use more shots than in Section 7 because shortest-route outcomes were rare in the noisy run. The 1.00× run samples the original circuit again with the larger shot count, so its percentage can differ from the Section 7 result.
3. The teal bars show the percentage of shots that found a shortest route for the ideal run and each noisy scale. The label above each measured bar shows both the percentage and the number of shortest-route shots out of the total. Percentages let you compare runs with different shot totals. The output also prints 95% Wilson intervals for the measured noisy rates. These intervals show uncertainty from sampling and do not tell us how well the fit works all the way back to zero.
4. The notebook fits a straight line to the three noisy rates and evaluates it at zero on the CX scale. A usable estimate appears as a gray bar labeled with its percentage. If the fit gives a value outside 0–100%, the chart marks it as out of range. When the estimate is usable, the notebook reports how much of the gap to the ideal result it closes.

The estimate answers a question about a **probability**. It does not repair measured bitstrings or produce a new route. This experiment varies CX counts while the other errors stay active, so extrapolating to zero on this scale can still differ from the fully noiseless reference. A small change can also come from sampling variation, especially when only a few shots find the shortest route.

### What the default ZNE run showed

| Actual CX scale | CX gates | Shortest-route shots |
| --- | ---: | ---: |
| 1.000× | 1,914 | 13 of 4,096 (0.32%) |
| 1.250× | 2,392 | 13 of 4,096 (0.32%) |
| 1.499× | 2,870 | 19 of 4,096 (0.46%) |

The ideal reference was **66.60%**. The three noisy rates were close and their sampling intervals overlapped. Extending the fitted line to zero gave **−0.0003%**, just below the range of a valid probability. The notebook prints the raw intercept and marks the estimate as out of range on the chart. This experiment gave no evidence that linear CX folding recovered the ideal success rate for the default circuit and calibration.
