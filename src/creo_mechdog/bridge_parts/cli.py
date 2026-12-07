"""Command-line entry for ``bridge.py`` (DEV-119).

``bridge.main`` binds this function with the live runtime, so the root
``bridge.py`` shim and the detached runner keep the same ``run-job`` contract.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from creo_mechdog.bridge_runtime import BridgeRuntime


def main(runtime: BridgeRuntime, argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["build", "status", "environment", "run-job"])
    parser.add_argument("job_id", nargs="?")
    parser.add_argument("--log-file", default=None)
    args = parser.parse_args(argv)
    if args.action == "run-job":
        if args.log_file:
            with Path(args.log_file).open("ab") as log_stream:
                os.dup2(log_stream.fileno(), 1)
                os.dup2(log_stream.fileno(), 2)
                runtime.module.run_job(args.job_id)
        else:
            runtime.module.run_job(args.job_id)
    elif args.action == "build":
        with runtime.module.toolkit_lock(operation="build_native"):
            print(runtime.module.build_native())
    else:
        print(
            json.dumps(
                runtime.module.session_status()
                if args.action == "status"
                else runtime.module.check_environment(),
                ensure_ascii=False,
                indent=2,
            )
        )
