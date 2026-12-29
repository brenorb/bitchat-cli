"""Verify stored workbook contents against the canonical generator."""
import tempfile
from pathlib import Path

import openpyxl

import create_feature_tracker as tracker


def snapshot(path):
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["Features", "Summary", "Errors"]
    features = book["Features"]
    assert [row[0].value for row in list(features.rows)[1:]] == [f"CLI-{i:03d}" for i in range(1, 59)]
    for sheet in (features, book["Errors"]):
        for row in list(sheet.rows)[1:]:
            assert row[5].value
            if row[5].value not in {"Passed", "Fixed"}:
                assert row[7].hyperlink.target.startswith("https://github.com/brenorb/bitchat-cli/issues/")
    return {sheet.title: [(cell.value, cell.hyperlink.target if cell.hyperlink else None)
                          for row in sheet.rows for cell in row] for sheet in book}


if __name__ == "__main__":
    stored = snapshot(tracker.OUTPUT)
    with tempfile.TemporaryDirectory() as tmp:
        tracker.OUTPUT = Path(tmp) / "tracker.xlsx"
        tracker.build()
        assert snapshot(tracker.OUTPUT) == stored, "Regenerate the feature tracker"
    print("Verified all 58 features, summary formulas and issue links.")
