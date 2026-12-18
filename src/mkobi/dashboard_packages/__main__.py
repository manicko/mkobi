"""CLI to validate or scaffold trusted packaged dashboard definitions."""

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.dashboard_packages.scaffold import write_scaffold


def main(argv: list[str] | None = None) -> int:
    """Validate a definition or scaffold a deterministic new package directory."""
    parser = argparse.ArgumentParser(
        description="Validate or scaffold a packaged dashboard definition"
    )
    parser.add_argument("command", choices=["validate", "scaffold"])
    parser.add_argument("package")
    parser.add_argument(
        "--destination",
        type=Path,
        default=None,
        help="Scaffold target directory (default: src/mkobi/dashboard_packages/<key>)",
    )
    arguments = parser.parse_args(argv)
    if arguments.command == "scaffold":
        destination = (
            arguments.destination
            if arguments.destination is not None
            else Path("src/mkobi/dashboard_packages") / arguments.package
        )
        try:
            payloads = write_scaffold(arguments.package, destination)
        except (ValueError, ValidationError, OSError) as error:
            sys.stderr.write(f"Dashboard package scaffold failed: {error}\n")
            return 1
        sys.stdout.write(f"Scaffolded dashboard package {arguments.package}:\n")
        for name in payloads:
            sys.stdout.write(f"  {name}\n")
        return 0
    try:
        package = load_dashboard_package(arguments.package)
    except (ValueError, ValidationError, OSError) as error:
        sys.stderr.write(f"Dashboard package validation failed: {error}\n")
        return 1
    sys.stdout.write(
        f"Validated {package.manifest.key} {package.manifest.version}: "
        f"{len(package.charts)} charts, {len(package.filters)} controls, "
        f"{len(package.metrics.measures)} measures.\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
