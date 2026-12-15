"""Plot error measurements saved in factor_0, factor_1, ... directories.

Expected layout (CSV or JSON per factor)::

    results/factor_0/errors.csv   # column: error
    results/factor_1/errors.csv
    ...

or ``errors.json`` with either ``{"errors": [0.1, 0.2]}`` or
``{"error": 0.1}``. Values are plotted as supplied (for example, error rate
or distance error); this module does not assign a meaning to the metric.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def _read_errors(folder: Path) -> np.ndarray:
    """Read error values from errors.csv or errors.json in a factor folder."""
    csv_path = folder / "errors.csv"
    json_path = folder / "errors.json"

    if csv_path.is_file():
        with csv_path.open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or "error" not in reader.fieldnames:
                raise ValueError(f"{csv_path} must have an 'error' column")
            values = [float(row["error"]) for row in reader if row.get("error")]
    elif json_path.is_file():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        raw = data.get("errors", data.get("error")) if isinstance(data, dict) else data
        if raw is None:
            raise ValueError(f"{json_path} must contain 'error' or 'errors'")
        values = [float(v) for v in raw] if isinstance(raw, list) else [float(raw)]
    else:
        raise FileNotFoundError(f"No errors.csv or errors.json in {folder}")

    result = np.asarray(values, dtype=float)
    if result.size == 0 or not np.all(np.isfinite(result)):
        raise ValueError(f"{folder} has no finite error measurements")
    return result


def plot_factor_errors(results_dir: str | Path, output: str | Path = "factor_error_comparison.png") -> None:
    """Plot factor means and paired differences from factor 0."""
    root = Path(results_dir)
    factors = []
    for path in root.iterdir():
        match = re.fullmatch(r"factor[_ ](\d+)", path.name, flags=re.IGNORECASE)
        if path.is_dir() and match:
            factors.append((int(match.group(1)), path))
    factors.sort()
    if not factors or factors[0][0] != 0:
        raise FileNotFoundError(f"Expected {root}/factor_0 with error measurements")

    data = {factor: _read_errors(folder) for factor, folder in factors}
    baseline = data[0]
    means = {factor: values.mean() for factor, values in data.items()}
    deltas = {}
    for factor, values in data.items():
        if factor == 0:
            deltas[factor] = 0.0
        elif values.size == baseline.size:
            # Matching sample index is treated as a paired run/seed.
            deltas[factor] = float(np.mean(values - baseline))
        else:
            # If sample counts differ, compare group averages instead.
            deltas[factor] = float(values.mean() - baseline.mean())

    x = np.asarray([factor for factor, _ in factors])
    fig, (mean_ax, delta_ax) = plt.subplots(1, 2, figsize=(11, 4.5))
    mean_ax.plot(x, [means[int(f)] for f in x], "o-", color="#008c95")
    mean_ax.set(title="Mean error by factor", xlabel="Factor", ylabel="Mean error")
    mean_ax.set_xticks(x)
    mean_ax.grid(alpha=0.25)

    delta_values = [deltas[int(f)] for f in x]
    delta_ax.bar(x, delta_values, color=["#08134d" if v <= 0 else "#b94a28" for v in delta_values])
    delta_ax.axhline(0, color="#333333", linewidth=0.8)
    delta_ax.set(title="Error change from factor 0", xlabel="Factor", ylabel="Mean error − factor 0")
    delta_ax.set_xticks(x)
    delta_ax.grid(axis="y", alpha=0.25)
    fig.suptitle("Error comparison across factors")
    fig.tight_layout()
    output_path = Path(output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=160, bbox_inches="tight")
    print(f"Saved plot: {output_path}")
    for factor in x:
        print(f"factor {factor}: mean error={means[int(factor)]:.6g}, change from factor 0={deltas[int(factor)]:+.6g}")
    plt.show()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results_dir", help="Directory containing factor_0, factor_1, ...")
    parser.add_argument("--output", default="factor_error_comparison.png", help="Output image path")
    args = parser.parse_args()
    plot_factor_errors(args.results_dir, args.output)


if __name__ == "__main__":
    main()
