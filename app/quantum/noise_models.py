"""Optional noise models for local Qiskit Aer simulations."""

from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, depolarizing_error


def build_calibrated_simulator(num_qubits: int) -> AerSimulator:
    """Load a saved IBM calibration with enough physical qubits for the circuit."""
    from qiskit_ibm_runtime.fake_provider import FakeGuadalupeV2, FakePerth

    if num_qubits > 16:
        raise ValueError("Calibrated noise supports routes requiring up to 16 qubits")
    device = FakePerth() if num_qubits <= 7 else FakeGuadalupeV2()
    return AerSimulator.from_backend(device)


def build_depolarizing_noise(strength: float) -> NoiseModel:
    """Apply two-qubit depolarizing noise after every CX gate."""
    if not 0 <= strength <= 1:
        raise ValueError("Depolarizing noise strength must be between 0 and 1")

    model = NoiseModel()
    model.add_all_qubit_quantum_error(depolarizing_error(strength, 2), ["cx"])
    return model
