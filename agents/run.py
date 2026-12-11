"""Run the agent behind a workflow contract.

    python agents/run.py <workflow> [--evidence certified-sql] [--resume]

<workflow> is the name of a contract in workflows/. The contract names the
module that holds the workflow's logic; the tiered loop itself is runtime.py.

Run through the tools container:  .\\scripts\\run_agent.ps1 [-Workflow <name>]
"""

from __future__ import annotations

import importlib.util
import sys

import runtime


def main() -> int:
    known = sorted(p.stem for p in (runtime.CONTENT / "workflows").glob("*.yaml"))
    if len(sys.argv) < 2 or sys.argv[1] not in known:
        print(f"usage: python agents/run.py <workflow> [--evidence certified-sql] [--resume]\nworkflows: {', '.join(known)}")
        return 2
    path = runtime.CONTENT / runtime.contract(sys.argv.pop(1))["agent"]["module"]
    loaded = importlib.util.spec_from_file_location(path.stem, path)
    agent = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(agent)
    return runtime.main(agent)


if __name__ == "__main__":
    sys.exit(main())
