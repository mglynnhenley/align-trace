"""Read the public, read-only workbook export without evaluating workbook formulas."""

import hashlib
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone

WORKBOOK = "https://docs.google.com/spreadsheets/d/11N_Sw1VJzn07w3bPbe8Um3QLCq7th7SmxEU5A2qgVQM"
EXPORT = WORKBOOK + "/export?format=xlsx"
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
SHEETS = {
    "Misalignment types": ("types", "Type ID", "Name"),
    "Circumstances": ("circumstances", "Circumstance ID", "Label"),
    "Type–circumstance mappings": ("mappings", "Mapping ID", "Type ID"),
    "Evidence ledger": ("evidence", "Evidence ID", "Observed behavior"),
    "Sources": ("sources", "Source ID", "Title"),
    "Terminology crosswalk": ("terms", "Term", "Preferred type or circumstance ID"),
    "Gaps and disagreements": ("gaps", "Issue ID", "Issue description"),
}
PREFIXES = dict(types="T", circumstances="C", mappings="M", evidence="E", sources="S", gaps="G")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def split_ids(value):
    return [item.strip() for item in value.split(";") if item.strip()]


def fetch():
    with urllib.request.urlopen(EXPORT, timeout=15) as response:
        data = response.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("The workbook export exceeds 4 MB.")
    return parse(data)


def sheet_rows(sheet, shared):
    for row in sheet.findall("s:sheetData/s:row", NS):
        cells = {}
        for cell in row:
            key = re.match(r"^[A-Z]+", cell.get("r", ""))
            if key is None:
                continue
            value = cell.findtext("s:v", "", NS)
            if cell.get("t") == "s" and value:
                value = shared[int(value)]
            if cell.get("t") == "inlineStr":
                value = "".join(t.text or "" for t in cell.findall(".//s:t", NS))
            cells[key.group()] = value.strip()
        if any(cells.values()):
            yield cells


def parse(data):
    catalog = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > 24_000_000:
            raise ValueError("The workbook export exceeds the size limit.")
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = {
            rel.get("Id"): rel.get("Target").lstrip("/")
            for rel in ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        }
        shared = (
            ["".join(t.text or "" for t in item.findall(".//s:t", NS))
             for item in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
            if "xl/sharedStrings.xml" in archive.namelist() else []
        )
        for sheet in workbook.find("s:sheets", NS):
            name = sheet.get("name")
            if name not in SHEETS:
                continue
            collection, key, required = SHEETS[name]
            target = relationships[sheet.get(REL)]
            path = target if target.startswith("xl/") else "xl/" + target
            rows = sheet_rows(ET.fromstring(archive.read(path)), shared)
            header = {col: label for col, label in next(rows, {}).items() if label}
            if not {key, required}.issubset(set(header.values())):
                raise ValueError(f"Required columns are missing from {name}.")
            records = []
            ids = set()
            for row in rows:
                record = {label: row.get(col, "") for col, label in header.items()}
                if not record[key] or not record[required]:
                    raise ValueError(f"A row in {name} is missing {key} or {required}.")
                if collection in PREFIXES:
                    pattern = r"[A-Z]+\d+" if collection == "gaps" else PREFIXES[collection] + r"\d+"
                    if record[key] in ids or not re.fullmatch(pattern, record[key]):
                        raise ValueError(f"{name} has an invalid or duplicate ID: {record[key]}.")
                    ids.add(record[key])
                records.append(record)
            catalog[collection] = records
    if set(catalog) != {spec[0] for spec in SHEETS.values()} or not catalog["types"]:
        raise ValueError("The workbook is missing one or more taxonomy tabs.")
    validate_links(catalog)
    return catalog


def validate_links(catalog):
    ids = {key: {row[column] for row in catalog[key]}
           for key, column in (("types", "Type ID"), ("circumstances", "Circumstance ID"),
                               ("evidence", "Evidence ID"), ("sources", "Source ID"))}
    links = {
        "mappings": {"Type ID": "types", "Circumstance ID": "circumstances", "Evidence IDs": "evidence"},
        "evidence": {"Type IDs": "types", "Circumstance IDs": "circumstances", "Source ID": "sources"},
    }
    for collection, fields in links.items():
        for record in catalog[collection]:
            for field, destination in fields.items():
                if field not in record:
                    raise ValueError(f"{collection} requires the {field} column.")
                unknown = set(split_ids(record[field])) - ids[destination]
                if unknown:
                    raise ValueError(f"Unrecognized {field} in {collection}: {', '.join(sorted(unknown))}.")


def digest(catalog):
    encoded = json.dumps(catalog, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(encoded.encode()).hexdigest(), encoded
