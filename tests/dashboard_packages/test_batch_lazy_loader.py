"""Checked lazy reader byte ceilings and deferred error classification."""

import gzip

import polars as pl
import pytest
from polars.exceptions import PanicException

from mkobi.data.loaders.loader import CSVLoader
from mkobi.models.data import LoaderConfig
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException


@pytest.mark.parametrize("compressed", [False, True])
def test_text_scan_and_exact_byte_ceiling(tmp_path, compressed):
    content = b"name;rating\nA;1,25\nB;2,5\n"
    path = tmp_path / ("input.csv.gz" if compressed else "input.csv")
    path.write_bytes(gzip.compress(content) if compressed else content)
    source, size = CSVLoader(LoaderConfig(max_file_size=len(content))).checked_scan(
        path, separator=";", encoding="utf-8"
    )
    assert isinstance(source, pl.LazyFrame) and size == len(content)
    chunks = list(CSVLoader.checked_batches(source, 1))
    assert pl.concat(chunks)["rating"].to_list() == ["1,25", "2,5"]
    assert all(c.schema["rating"] == pl.String for c in chunks)
    with pytest.raises(AppException) as raised:
        CSVLoader(LoaderConfig(max_file_size=len(content) - 1)).checked_scan(
            path, separator=";"
        )
    assert raised.value.code == ErrorCode.FILE_TOO_LARGE


def test_every_gzip_member_measured_and_parsed(tmp_path):
    first, second = b"name;rating\nA;1\n", b"B;2\n"
    path = tmp_path / "input.csv.gz"
    path.write_bytes(gzip.compress(first) + gzip.compress(second))
    loader = CSVLoader(LoaderConfig(max_file_size=len(first) + len(second)))
    source, size = loader.checked_scan(path, separator=";")
    assert size == len(first) + len(second)
    assert pl.concat(list(loader.checked_batches(source, 1)))["name"].to_list() == [
        "A",
        "B",
    ]
    path.write_bytes(gzip.compress(first) + gzip.compress(second)[:-5])
    with pytest.raises(AppException) as raised:
        loader.checked_scan(path, separator=";")
    assert raised.value.code == ErrorCode.INVALID_FILE_TYPE


@pytest.mark.parametrize("stage", ["schema", "iteration"])
@pytest.mark.parametrize(
    "failure,code",
    [
        (PanicException("panic"), ErrorCode.INVALID_FILE_TYPE),
        (ValueError("bad"), ErrorCode.VALIDATION_ERROR),
        (pl.exceptions.ComputeError("bad CSV"), ErrorCode.VALIDATION_ERROR),
    ],
)
def test_immediate_and_deferred_errors_are_typed(
    tmp_path, monkeypatch, stage, failure, code
):
    path = tmp_path / "input.csv"
    path.write_text("name\nA\n", encoding="utf-8")

    def broken(*args, **kwargs):
        raise failure

    if stage == "schema":
        monkeypatch.setattr(pl.LazyFrame, "collect_schema", broken)
        operation = lambda: CSVLoader().checked_scan(path)
    else:
        monkeypatch.setattr(pl.LazyFrame, "collect_batches", broken)
        operation = lambda: list(
            CSVLoader.checked_batches(pl.DataFrame({"a": [1]}).lazy(), 1)
        )
    with pytest.raises(AppException) as raised:
        operation()
    assert raised.value.code == code


def test_io_fault_is_not_a_malformed_archive(tmp_path, monkeypatch):
    path = tmp_path / "input.csv.gz"
    path.write_bytes(gzip.compress(b"a\n1\n"))

    def denied(*args, **kwargs):
        raise PermissionError("Synthetic permission fault")

    monkeypatch.setattr(gzip, "open", denied)
    with pytest.raises(PermissionError):
        CSVLoader().checked_scan(path)
    monkeypatch.setattr(pl.LazyFrame, "collect_batches", denied)
    with pytest.raises(PermissionError):
        list(CSVLoader.checked_batches(pl.DataFrame({"a": [1]}).lazy(), 1))


def test_missing_source_and_schema_remain_explicit(tmp_path):
    with pytest.raises(FileNotFoundError):
        CSVLoader().checked_scan(tmp_path / "missing.csv")
    path = tmp_path / "source.csv"
    path.write_text("a\n1\n", encoding="utf-8")
    with pytest.raises(AppException) as raised:
        CSVLoader(LoaderConfig(required_columns=["missing"])).checked_scan(path)
    assert raised.value.code == ErrorCode.VALIDATION_ERROR


def test_deferred_iterator_failure_closes_resources(monkeypatch):
    closed = []

    def failing_iterator(*args, **kwargs):
        try:
            yield pl.DataFrame({"a": [1]})
            raise PanicException("Deferred synthetic panic")
        finally:
            closed.append(True)

    monkeypatch.setattr(pl.LazyFrame, "collect_batches", failing_iterator)
    checked = CSVLoader.checked_batches(pl.DataFrame({"a": [1]}).lazy(), 1)
    assert next(checked).height == 1
    with pytest.raises(AppException) as raised:
        next(checked)
    assert raised.value.code == ErrorCode.INVALID_FILE_TYPE and closed == [True]
