"""Mission YAML -> Nav2 goal. Stub.

Reads missions/home.yaml named places. TODO Nav2 action client,
status reporting back to brain interface.
"""
import pathlib

try:
    import yaml
except ImportError:
    yaml = None


def load_mission(path):
    if yaml is None:
        raise RuntimeError("pyyaml required")
    return yaml.safe_load(pathlib.Path(path).read_text())


def main():
    raise SystemExit("stub: Nav2 action client not wired yet")
