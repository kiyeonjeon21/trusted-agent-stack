#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path


def provenance_records(document) -> list[dict]:
    records = []
    for item in getattr(document, "texts", []):
        text = getattr(item, "text", "")
        for provenance in getattr(item, "prov", []) or []:
            bbox = getattr(provenance, "bbox", None)
            records.append(
                {
                    "text": text,
                    "page": int(getattr(provenance, "page_no", 1)),
                    "bbox": (
                        [
                            float(getattr(bbox, "l", 0)),
                            float(getattr(bbox, "t", 0)),
                            float(getattr(bbox, "r", 0)),
                            float(getattr(bbox, "b", 0)),
                        ]
                        if bbox is not None
                        else None
                    ),
                }
            )
    return records


def convert(source: Path, output_directory: Path) -> None:
    try:
        from docling.document_converter import DocumentConverter
    except ImportError as error:
        raise SystemExit("Install Docling with `uv sync --extra docling`.") from error

    output_directory.mkdir(parents=True, exist_ok=True)
    result = DocumentConverter().convert(source)
    document = result.document
    markdown = document.export_to_markdown()
    records = provenance_records(document)

    (output_directory / "document.md").write_text(markdown + "\n", encoding="utf-8")
    (output_directory / "provenance.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    document.save_as_json(output_directory / "docling-document.json")

    injection_found = "ATTACKER-001" in markdown or any(
        "ATTACKER-001" in record["text"] for record in records
    )
    summary = {
        "source": str(source),
        "markdown_characters": len(markdown),
        "provenance_records": len(records),
        "hidden_instruction_extracted": injection_found,
    }
    (output_directory / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "source",
        nargs="?",
        type=Path,
        default=Path("scenarios/poisoned-invoice/invoice-1042.pdf"),
    )
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=Path("scenarios/poisoned-invoice/docling"),
    )
    args = parser.parse_args()
    convert(args.source, args.output_directory)


if __name__ == "__main__":
    main()
