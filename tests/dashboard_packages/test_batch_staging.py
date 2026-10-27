"""Batch filesystem identity rejects traversal and symlink ownership escapes."""

from uuid import uuid4

import pytest

from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException


@pytest.mark.parametrize(
    "reference",
    [
        "",
        "/outside.csv",
        "../other.csv",
        "originals/../../other.csv",
        "C:/secret.csv",
        "originals\\other.csv",
        "./original.csv",
        "originals//file.csv",
    ],
)
def test_rejects_unowned_references(tmp_path, reference):
    staging = BatchStaging(tmp_path, uuid4())
    with pytest.raises(AppException):
        staging.resolve(reference)


def link_directory(link, target):
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Directory symlinks unavailable: {exc}")


@pytest.mark.parametrize("escape", ["batch-sibling", "base-outside", "child-outside"])
def test_symlink_escape_preserves_sentinel(tmp_path, escape):
    owned = tmp_path / "staging"
    sibling_id = uuid4()
    batch_id = uuid4()
    staging = BatchStaging(owned, batch_id)
    outside = tmp_path / "outside"
    outside.mkdir()
    if escape == "batch-sibling":
        staging.base.mkdir(parents=True)
        sibling = staging.base / str(sibling_id)
        sibling.mkdir()
        sentinel = sibling / "sentinel.csv"
        sentinel.write_text("protected")
        link_directory(staging.root, sibling)
        reference = "sentinel.csv"
    elif escape == "base-outside":
        owned.mkdir()
        (outside / str(batch_id)).mkdir()
        sentinel = outside / str(batch_id) / "sentinel.csv"
        sentinel.write_text("protected")
        link_directory(staging.base, outside)
        reference = "sentinel.csv"
    else:
        staging.root.mkdir(parents=True)
        sentinel = outside / "sentinel.csv"
        sentinel.write_text("protected")
        link_directory(staging.root / "originals", outside)
        reference = "originals/sentinel.csv"
    with pytest.raises(AppException):
        staging.remove(reference)
    with pytest.raises(AppException):
        staging.create_parent(reference)
    assert sentinel.read_text() == "protected"


def test_atomic_partial_publication_and_generation_isolation(tmp_path):
    staging = BatchStaging(tmp_path, uuid4())
    partial = staging.create_parent("originals/input.csv.partial")
    partial.write_text("source")
    staging.publish_partial("originals/input.csv.partial", "originals/input.csv")
    assert not partial.exists()
    assert staging.resolve("originals/input.csv").read_text() == "source"
    another_partial = staging.create_parent("originals/replacement.csv.partial")
    another_partial.write_text("replacement")
    with pytest.raises(AppException):
        staging.publish_partial(
            "originals/replacement.csv.partial", "originals/input.csv"
        )
    token = uuid4()
    first = staging.generation_reference(1, token, "part.parquet")
    second = staging.generation_reference(2, uuid4(), "part.parquet")
    staging.create_parent(first).write_text("first")
    staging.create_parent(second).write_text("second")
    staging.remove(first)
    assert staging.resolve(second).read_text() == "second"
    assert staging.resolve("originals/input.csv").read_text() == "source"
