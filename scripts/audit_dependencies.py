"""Audit exactly the dependencies selected by the platform constraints."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("constraints", type=Path)
    parser.add_argument("--dev", action="store_true", help="include development dependencies")
    parser.add_argument("--output", type=Path, help="write a JSON audit artifact")
    args = parser.parse_args()

    with TemporaryDirectory() as temp:
        report = Path(temp) / "resolve.json"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--quiet",
                "--dry-run",
                "--ignore-installed",
                "--report",
                str(report),
                "--constraint",
                str(args.constraints),
                "--build-constraint",
                str(args.constraints),
                ".[dev]" if args.dev else ".",
            ],
            check=True,
        )
        resolved = json.loads(report.read_text(encoding="utf-8"))["install"]
        requirements = Path(temp) / "resolved.txt"
        requirements.write_text(
            "\n".join(
                sorted(
                    f"{package['metadata']['name']}=={package['metadata']['version']}"
                    for package in resolved
                    if not package["requested"]
                )
            )
            + "\n",
            encoding="utf-8",
        )
        command = [
            sys.executable,
            "-m",
            "pip_audit",
            "--strict",
            "--disable-pip",
            "--no-deps",
            "--requirement",
            str(requirements),
        ]
        if args.output is not None:
            command.extend(["--format", "json", "--output", str(args.output)])
        return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
