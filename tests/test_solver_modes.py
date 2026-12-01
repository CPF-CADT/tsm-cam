import unittest
from app.quantum.config import QAOA_CONFIG
from app.quantum.qaoa import build_noise_model, solve_qaoa, decode_tour
from app.schemas import RouteComparisonRequest, RouteResponse

class SolverModesTest(unittest.TestCase):
    def test_schema_accepts_noisy_mode(self):
        req = RouteComparisonRequest(depot="Phnom Penh", destinations=["Takeo"],
                                     left_solver="quantum_noisy", right_solver="quantum")
        self.assertEqual(req.left_solver, "quantum_noisy")

    def test_noise_basis(self):
        model = build_noise_model()
        self.assertTrue({"rz", "sx", "x", "cx"}.issubset(set(model.noise_instructions)))

    def test_single_destination_and_cache_isolation(self):
        matrix = [[0., 1.], [1., 0.]]
        kwargs = dict(shots=1024, beta=0.4, gamma=1.0)
        ideal = solve_qaoa(matrix, **kwargs, fresh=True)
        noisy = solve_qaoa(matrix, **kwargs, noisy=True)
        self.assertFalse(noisy.cached)
        self.assertEqual(ideal.counts, {"1": 1024})
        self.assertEqual(sum(noisy.counts.values()), 1024)
        self.assertEqual(noisy.tour, decode_tour(noisy.bitstring, 1))
        self.assertTrue(solve_qaoa(matrix, **kwargs).cached)

if __name__ == "__main__":
    unittest.main()
