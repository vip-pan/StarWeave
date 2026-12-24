"""Report locally installed package metadata. Run after both locked syncs."""
import csv
import sys
from importlib.metadata import distributions
from pathlib import Path


def rows():
    for spike in ("planning", "recovery"):
        venv = Path(__file__).parent / spike / ".venv"
        paths = [*venv.glob("lib/python*/site-packages"), *venv.glob("Lib/site-packages")]
        if len(paths) != 1:
            raise SystemExit(f"expected one synced environment in {spike}")
        for dist in distributions(path=paths):
            meta = dist.metadata
            license_name = meta.get("License-Expression") or meta.get("License")
            if not license_name:
                license_name = " | ".join(
                    c.split(" :: ")[-1] for c in meta.get_all("Classifier", [])
                    if c.startswith("License :: ")
                )
            yield spike, meta["Name"], dist.version, license_name or "UNDECLARED"


if __name__ == "__main__":
    entries = sorted(rows())
    writer = csv.writer(sys.stdout)
    writer.writerow(["experiment", "package", "version", "license_metadata"])
    writer.writerows(entries)
