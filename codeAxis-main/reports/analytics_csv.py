"""CSV Analytics Explorer: validate, parse and chart uploaded CSV datasets.

Isolation guarantees:

* Uploads are parsed fully in memory and capped (5 MB, 5 000 rows,
  50 columns). Nothing is written to media storage or to any business
  table.
* The parsed dataset lives only in the requesting user's session, so it
  is never visible to other users or sessions and disappears with the
  session.
* Chart aggregation reads that session dataset only — the live analytics
  querysets are never touched, and CSV rows are never merged into them.
* Uploaded values are never evaluated as code; they are only counted,
  summed and grouped as plain strings/floats.
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any

from django.http import HttpRequest

SESSION_KEY = "analytics_csv_dataset"

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLS = 50
PREVIEW_ROWS = 50
DEFAULT_CHART_LIMIT = 20
MAX_CHART_LIMIT = 100

ALLOWED_EXTENSIONS = (".csv",)
ALLOWED_CONTENT_TYPES = frozenset(
    {
        "text/csv",
        "application/csv",
        "text/comma-separated-values",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
        "",
    }
)

CHART_TYPES = ("bar", "line", "pie", "doughnut")
AGGREGATIONS = ("count", "sum", "avg", "min", "max")
NUMERIC_AGGREGATIONS = frozenset({"sum", "avg", "min", "max"})

BLANK_LABEL = "(blank)"


class CsvExplorationError(Exception):
    """Raised with a user-safe message when a CSV cannot be processed."""


# --- Parsing -----------------------------------------------------------------

def _is_number(value: str) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return value.strip() != ""


def _is_date(value: str) -> bool:
    text = value.strip()
    try:
        date.fromisoformat(text)
        return True
    except ValueError:
        pass
    try:
        datetime.fromisoformat(text)
        return True
    except ValueError:
        return False


def _detect_dtypes(headers: list[str], rows: list[list[str]]) -> dict[str, str]:
    dtypes: dict[str, str] = {}
    for index, name in enumerate(headers):
        non_empty = [row[index] for row in rows if row[index] != ""]
        if not non_empty:
            dtypes[name] = "text"
        elif all(_is_number(value) for value in non_empty):
            dtypes[name] = "number"
        elif all(_is_date(value) for value in non_empty):
            dtypes[name] = "date"
        else:
            dtypes[name] = "text"
    return dtypes


def _resolve_headers(raw_header: list[str]) -> tuple[list[str], list[str]]:
    """Strip, default and de-duplicate headers; returns (headers, warnings)."""
    warnings: list[str] = []
    used: set[str] = set()
    headers: list[str] = []
    for position, raw in enumerate(raw_header):
        original = (raw or "").strip()
        if not original:
            name = f"column_{position + 1}"
            warnings.append(
                f"Missing header at column {position + 1}; named '{name}'."
            )
        else:
            name = original
        candidate = name
        suffix = 1
        while candidate in used:
            suffix += 1
            candidate = f"{name}_{suffix}"
        if candidate != name:
            warnings.append(
                f"Duplicate header '{name}' renamed to '{candidate}'."
            )
            name = candidate
        used.add(name)
        headers.append(name)
    return headers, warnings


def parse_uploaded_csv(uploaded_file) -> dict:
    """Validate and parse an uploaded CSV into a session-safe dataset."""
    filename = getattr(uploaded_file, "name", "") or ""
    if not filename:
        raise CsvExplorationError("The uploaded file has no filename.")
    lower_name = filename.lower()
    if not lower_name.endswith(ALLOWED_EXTENSIONS):
        raise CsvExplorationError("Only .csv files can be explored.")

    content_type = (getattr(uploaded_file, "content_type", "") or "").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise CsvExplorationError(
            "The file type could not be verified as CSV. "
            "Upload a plain .csv file."
        )

    size = getattr(uploaded_file, "size", None)
    if size is not None and size > MAX_UPLOAD_BYTES:
        raise CsvExplorationError(
            f"The file is too large. The maximum size is "
            f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )

    data = uploaded_file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise CsvExplorationError(
            f"The file is too large. The maximum size is "
            f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    if not data:
        raise CsvExplorationError("The uploaded file is empty.")

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvExplorationError(
            "The file is not valid UTF-8 text. Re-export it as UTF-8 CSV."
        ) from None

    if "\x00" in text:
        raise CsvExplorationError(
            "The file appears to be binary rather than a CSV document."
        )

    try:
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        raw_header = next(reader, None)
        if raw_header is None:
            raise CsvExplorationError("The uploaded file is empty.")

        headers, warnings = _resolve_headers(raw_header)
        if not any((cell or "").strip() for cell in raw_header):
            raise CsvExplorationError(
                "The file has no header row. The first row must contain "
                "column names."
            )
        if len(headers) > MAX_COLS:
            raise CsvExplorationError(
                f"Too many columns: the explorer accepts at most "
                f"{MAX_COLS} columns."
            )

        rows: list[list[str]] = []
        for line_number, row in enumerate(reader, start=2):
            if not row or all(not (cell or "").strip() for cell in row):
                continue
            if len(row) > len(headers):
                raise CsvExplorationError(
                    f"Row {line_number} has {len(row)} columns but only "
                    f"{len(headers)} headers."
                )
            if len(rows) >= MAX_ROWS:
                raise CsvExplorationError(
                    f"Too many rows: the explorer accepts at most "
                    f"{MAX_ROWS:,} data rows."
                )
            cells = list(row) + [""] * (len(headers) - len(row))
            rows.append([str(cell).strip() for cell in cells])
    except csv.Error as exc:
        raise CsvExplorationError(
            "The file is not a well-formed CSV document."
        ) from exc

    dtypes = _detect_dtypes(headers, rows)
    return {
        "filename": filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:255],
        "columns": headers,
        "dtypes": dtypes,
        "rows": rows,
        "row_count": len(rows),
        "column_count": len(headers),
        "warnings": warnings,
    }


# --- Session storage ---------------------------------------------------------

def get_dataset(request: HttpRequest) -> dict | None:
    dataset = request.session.get(SESSION_KEY)
    if not isinstance(dataset, dict) or not dataset.get("columns"):
        return None
    return dataset


def store_dataset(request: HttpRequest, dataset: dict) -> None:
    request.session[SESSION_KEY] = dataset


def clear_dataset(request: HttpRequest) -> None:
    request.session.pop(SESSION_KEY, None)


def dataset_state(dataset: dict | None) -> dict:
    """JSON-safe metadata + capped preview for the explorer panel."""
    if not dataset:
        return {"loaded": False}
    columns = dataset["columns"]
    rows = dataset["rows"]
    return {
        "loaded": True,
        "filename": dataset.get("filename", ""),
        "columns": columns,
        "dtypes": dataset.get("dtypes", {}),
        "row_count": dataset.get("row_count", len(rows)),
        "column_count": dataset.get("column_count", len(columns)),
        "warnings": dataset.get("warnings", []),
        "preview": {
            "columns": columns,
            "rows": rows[:PREVIEW_ROWS],
            "truncated": len(rows) > PREVIEW_ROWS,
        },
    }


# --- Chart aggregation -------------------------------------------------------

def _to_float(value: str) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_int(value, default: int) -> int:
    try:
        number = int(str(value))
    except (TypeError, ValueError):
        return default
    return max(1, min(number, MAX_CHART_LIMIT))


def build_csv_chart(dataset: dict | None, params) -> dict:
    """Aggregate the session dataset into a chart payload.

    ``params`` is a query/multipart mapping with ``chart_type``,
    ``category_column``, optional ``value_column``, ``aggregation``,
    ``limit`` and an optional ``filter_column``/``filter_value`` pair.
    """
    if not dataset:
        raise CsvExplorationError("Upload a CSV file first.")

    columns: list[str] = dataset["columns"]
    dtypes: dict[str, str] = dataset.get("dtypes", {})
    rows: list[list[str]] = dataset.get("rows", [])

    chart_type = str(params.get("chart_type") or "bar").strip().lower()
    if chart_type not in CHART_TYPES:
        raise CsvExplorationError(
            "Choose a chart type of bar, line, pie or doughnut."
        )

    category_column = str(params.get("category_column") or "").strip()
    if category_column not in columns:
        raise CsvExplorationError("Choose a valid category column.")

    value_column = str(params.get("value_column") or "").strip() or None
    aggregation = str(params.get("aggregation") or "count").strip().lower()
    if aggregation not in AGGREGATIONS:
        raise CsvExplorationError(
            "Choose an aggregation of count, sum, avg, min or max."
        )

    if aggregation in NUMERIC_AGGREGATIONS:
        if not value_column:
            raise CsvExplorationError(
                f"The '{aggregation}' aggregation needs a numeric value column."
            )
        if value_column not in columns:
            raise CsvExplorationError("Choose a valid value column.")
        if dtypes.get(value_column) != "number":
            raise CsvExplorationError(
                f"Column '{value_column}' is not numeric, so '{aggregation}' "
                "cannot be applied to it."
            )
    elif value_column and value_column not in columns:
        raise CsvExplorationError("Choose a valid value column.")

    filter_column = str(params.get("filter_column") or "").strip() or None
    filter_value = params.get("filter_value")
    if filter_column and filter_column not in columns:
        raise CsvExplorationError("Choose a valid filter column.")
    if filter_column and filter_value is None:
        raise CsvExplorationError("Enter a value to filter on.")

    cat_index = columns.index(category_column)
    val_index = columns.index(value_column) if value_column else None
    filter_index = columns.index(filter_column) if filter_column else None
    needle = str(filter_value or "").strip().lower() if filter_column else ""

    counts: dict[str, int] = {}
    groups: dict[str, list[float]] = {}
    analyzed = 0

    for row in rows:
        if filter_index is not None and row[filter_index].strip().lower() != needle:
            continue
        analyzed += 1
        label = row[cat_index].strip() or BLANK_LABEL
        if aggregation == "count":
            counts[label] = counts.get(label, 0) + 1
            continue
        number = _to_float(row[val_index]) if val_index is not None else None
        if number is None:
            continue
        groups.setdefault(label, []).append(number)

    if aggregation == "count":
        pairs = [(label, count) for label, count in counts.items()]
    else:
        pairs = []
        for label, numbers in groups.items():
            if not numbers:
                continue
            if aggregation == "sum":
                result = sum(numbers)
            elif aggregation == "avg":
                result = sum(numbers) / len(numbers)
            elif aggregation == "min":
                result = min(numbers)
            else:
                result = max(numbers)
            pairs.append((label, result))

    category_dtype = dtypes.get(category_column, "text")
    if category_dtype == "date":

        def _sort_key(pair):
            try:
                return (0, datetime.fromisoformat(pair[0]), pair[0])
            except (ValueError, TypeError):
                return (1, datetime.max, pair[0])

        pairs.sort(key=_sort_key)
        limit = _parse_int(params.get("limit"), DEFAULT_CHART_LIMIT)
        truncated = len(pairs) > limit
        if truncated:
            pairs = pairs[:limit]
    else:
        pairs.sort(key=lambda pair: (-pair[1], pair[0]))
        limit = _parse_int(params.get("limit"), DEFAULT_CHART_LIMIT)
        truncated = len(pairs) > limit
        if truncated:
            pairs = pairs[:limit]

    labels = [label for label, _value in pairs]
    values = [
        round(value, 4) if isinstance(value, float) else value
        for _label, value in pairs
    ]

    return {
        "ok": True,
        "chart_type": chart_type,
        "aggregation": aggregation,
        "category_column": category_column,
        "value_column": value_column,
        "filter_column": filter_column,
        "filter_value": str(filter_value) if filter_column else "",
        "labels": labels,
        "values": values,
        "points": len(labels),
        "analyzed_rows": analyzed,
        "truncated": truncated,
        "empty": len(labels) == 0 or all(value in (0, 0.0) for value in values),
    }
