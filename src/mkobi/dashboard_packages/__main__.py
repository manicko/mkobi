"""Read-only validation CLI for trusted packaged dashboard definitions."""

import argparse
import sys

from pydantic import ValidationError

from mkobi.dashboard_packages.registry import load_dashboard_package


def main(argv: list[str] | None = None) -> int:
    """Validate without provisioning, opening a database or starting the host."""
    parser = argparse.ArgumentParser(
        description="Validate a packaged dashboard definition"
    )
    parser.add_argument("command", choices=["validate"])
    parser.add_argument("package")
    arguments = parser.parse_args(argv)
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
