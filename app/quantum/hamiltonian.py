"""Build weighted graphs and TSP cost Hamiltonians."""

import networkx as nx
import numpy as np
from qiskit.quantum_info import SparsePauliOp
from qiskit_optimization import QuadraticProgram
from qiskit_optimization.applications import Tsp
from qiskit_optimization.converters import QuadraticProgramToQubo
from qiskit_optimization.translators import to_ising


def create_graph(distance_matrix):
    """Build the weighted graph used by the earlier notebook examples."""
    distances = np.asarray(distance_matrix, dtype=float)
    n = len(distances)
    if distances.shape != (n, n):
        raise ValueError("Distance matrix must be square")
    graph = nx.complete_graph(n)
    for i, j in graph.edges:
        graph[i][j]["weight"] = distances[i, j]
    return graph


def create_hamiltonian(graph):
    """Build the full-city TSP Hamiltonian used by the earlier notebooks."""
    quadratic_program = Tsp(graph).to_quadratic_program()
    qubo = QuadraticProgramToQubo().convert(quadratic_program)
    return to_ising(qubo)


def fixed_depot_hamiltonian(distances: np.ndarray) -> SparsePauliOp:
    """Encode only destination positions, with depot edges in the linear cost."""
    destinations = len(distances) - 1
    weights = distances / (float(distances.max()) or 1.0)
    problem = QuadraticProgram("Route with fixed departure")
    variables = [
        [f"x_{city}_{position}" for position in range(destinations)]
        for city in range(destinations)
    ]
    for row in variables:
        for variable in row:
            problem.binary_var(name=variable)

    linear = {}
    quadratic = {}
    for city, row in enumerate(variables):
        linear[row[0]] = float(weights[0, city + 1])
        linear[row[-1]] = linear.get(row[-1], 0.0) + float(weights[city + 1, 0])
    for position in range(destinations - 1):
        for first, row in enumerate(variables):
            for second, next_row in enumerate(variables):
                if first != second:
                    pair = row[position], next_row[position + 1]
                    quadratic[pair] = float(weights[first + 1, second + 1])

    problem.minimize(linear=linear, quadratic=quadratic)
    for city, row in enumerate(variables):
        problem.linear_constraint(dict.fromkeys(row, 1), "==", 1, f"city_{city}")
    for position, column in enumerate(zip(*variables)):
        problem.linear_constraint(dict.fromkeys(column, 1), "==", 1, f"position_{position}")

    qubo = QuadraticProgramToQubo(penalty=float(len(distances))).convert(problem)
    hamiltonian, _ = to_ising(qubo)
    return hamiltonian
