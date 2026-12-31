"""Record the numerical stack alongside each model evaluation."""
from importlib.metadata import version
from platform import python_version


def runtime_versions():
    packages = ("duckdb", "numpy", "pandas", "pyarrow", "scikit-learn", "scipy")
    return {"python": python_version(), **{name: version(name) for name in packages}}
