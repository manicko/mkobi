"""Demo package preparation through the shared declaration-driven leaf."""

from importlib.resources import files

import polars as pl

from mkobi.dashboard_packages.declarative import prepare_declared_source
from mkobi.dashboard_packages.models import PackageProcessingDefinition


def processing_definition() -> PackageProcessingDefinition:
    """Load this package's declared processing contract."""
    document = files("mkobi.dashboard_packages.demo").joinpath("processing.json")
    definition: PackageProcessingDefinition = (
        PackageProcessingDefinition.model_validate_json(
            document.read_text(encoding="utf-8")
        )
    )
    return definition


def prepare_source(source: pl.LazyFrame) -> pl.LazyFrame:
    """Version 1: refuse a blank declared numeric cell."""
    return prepare_declared_source(
        source, processing_definition(), blank_numeric_is_null=False
    )


def prepare_source_v2(source: pl.LazyFrame) -> pl.LazyFrame:
    """Version 2: record a blank declared numeric cell as null."""
    return prepare_declared_source(
        source, processing_definition(), blank_numeric_is_null=True
    )
