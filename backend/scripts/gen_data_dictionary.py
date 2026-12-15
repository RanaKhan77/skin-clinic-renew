"""Generate Docs/DATA_DICTIONARY.md from the models (REQ-DM-008).

python scripts/gen_data_dictionary.py          write the file
python scripts/gen_data_dictionary.py --check  exit 1 if the file is out of date (used by tests/CI)
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from typing import Any  # noqa: E402

from sqlalchemy import Column  # noqa: E402
from sqlalchemy.dialects import postgresql  # noqa: E402

from app.models.registry import Base  # noqa: E402

TARGET = ROOT.parent / "Docs" / "DATA_DICTIONARY.md"


def _type(col: Column[Any]) -> str:
    try:
        return str(col.type.compile(dialect=postgresql.dialect()))  # type: ignore[no-untyped-call]
    except Exception:  # noqa: BLE001
        return type(col.type).__name__


def render() -> str:
    lines = [
        "# Data dictionary",
        "",
        "Generated from the models by `backend/scripts/gen_data_dictionary.py`. Do not edit by hand;",
        "a test fails when it is out of date (REQ-DM-008). **Source** names the field of the current",
        "application that fills the column during migration.",
        "",
    ]
    for table in sorted(Base.metadata.sorted_tables, key=lambda t: t.name):
        model_doc = ""
        for mapper in Base.registry.mappers:
            if mapper.local_table is table and mapper.class_.__doc__:
                model_doc = mapper.class_.__doc__.strip().splitlines()[0]
        lines += [f"## {table.name}", ""]
        if model_doc:
            lines += [model_doc, ""]
        lines += ["| Column | Type | Null | Links to | Meaning | Source |", "|---|---|---|---|---|---|"]
        for col in table.c:
            fks = ", ".join(sorted(f"{fk.column.table.name}.{fk.column.name}" for fk in col.foreign_keys))
            meaning = (col.comment or "").replace("|", "/")
            source = str(col.info.get("source", "")).replace("|", "/")
            null = "yes" if col.nullable else "no"
            lines.append(f"| {col.name} | {_type(col)} | {null} | {fks} | {meaning} | {source} |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    content = render()
    if "--check" in sys.argv:
        current = TARGET.read_text(encoding="utf-8").replace("\r\n", "\n") if TARGET.exists() else ""
        if current != content:
            print("Docs/DATA_DICTIONARY.md is out of date: run python backend/scripts/gen_data_dictionary.py")
            return 1
        return 0
    TARGET.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
