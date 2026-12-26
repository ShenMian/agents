#!/usr/bin/env python3
"""Heuristic first pass for the Rust API Guidelines checklist.

The checks in this script are grep/AST-light heuristics. They produce leads for
a human or model to verify against the code, not definitive compliance results.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
COMMON_METADATA = ("authors", "description", "license", "repository", "keywords", "categories")


@dataclass
class Finding:
    guideline: str
    severity: str
    file: str
    line: int
    item: str
    message: str
    suggestion: str


@dataclass
class Inventory:
    package: dict = field(default_factory=dict)
    public_types: list[str] = field(default_factory=list)
    public_traits: list[str] = field(default_factory=list)
    exported_macros: list[str] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    metadata_present: list[str] = field(default_factory=list)
    metadata_missing: list[str] = field(default_factory=list)
    metadata_inherited: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


ITEM_RE = re.compile(
    r"^\s*pub\s+(?:"
    r"(?:(?:async|const|unsafe)\s+)*(?:extern\s+(?:\"[^\"]*\"\s+)?)?fn\s+(?P<fn>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<kind>struct|enum|trait|type|const|static|mod)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r")\b"
)
MACRO_RULES_RE = re.compile(r"^\s*(?:pub\s+)?macro_rules!\s*(?P<name>[A-Za-z_][A-Za-z0-9_]*)")
IMPL_RE = re.compile(
    r"\bimpl\b(?P<header>[^{;]*?)\bfor\s+(?P<ty>[A-Za-z_][A-Za-z0-9_:]*)",
    re.S,
)
MANUAL_INTO_RE = re.compile(
    r"\bimpl(?:\s*<[^>{;]*>)?\s+(?:[A-Za-z_][A-Za-z0-9_]*::)*\b(?P<trait>TryInto|Into)\s*<"
)
RESULT_UNIT_RE = re.compile(r"\bResult\s*<.*,\s*\(\s*\)\s*>", re.S)
DOC_UNWRAP_RE = re.compile(r"\.unwrap\s*\(|\btry!\s*\(")
HEADING_RE = {
    "errors": re.compile(r"^\s*#+\s*errors\b", re.I | re.M),
    "safety": re.compile(r"^\s*#+\s*safety\b", re.I | re.M),
}
KNOWN_COMMON_TRAITS = {
    "Copy",
    "Clone",
    "Eq",
    "PartialEq",
    "Ord",
    "PartialOrd",
    "Hash",
    "Debug",
    "Display",
    "Default",
}
DERIVABLE_BOUNDS = {
    "Clone",
    "PartialEq",
    "PartialOrd",
    "Debug",
    "Display",
    "Default",
    "Error",
    "Serialize",
    "Deserialize",
    "DeserializeOwned",
}
PERMISSIVE_HINTS = ("mit", "apache", "bsd", "isc", "zlib", "0bsd", "unlicense", "cc0", "llvm")
COPYLEFT_HINTS = ("gpl", "agpl", "lgpl", "mpl", "sspl", "eupl", "cddl", "osl")


def rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def load_cargo(crate_dir: Path) -> tuple[dict, list[str]]:
    notes: list[str] = []
    manifest = crate_dir / "Cargo.toml"
    if not manifest.is_file():
        notes.append(f"No Cargo.toml found in {crate_dir}; Cargo checks skipped.")
        return {}, notes
    text = manifest.read_text(encoding="utf-8-sig", errors="replace")
    try:
        import tomllib
    except ModuleNotFoundError:
        notes.append("tomllib unavailable; using reduced Cargo.toml fallback parser.")
        return _fallback_cargo(text), notes
    try:
        return tomllib.loads(text), notes
    except Exception as exc:  # malformed manifests should not abort the scan
        notes.append(f"Could not parse Cargo.toml with tomllib ({exc}); using fallback parser.")
        return _fallback_cargo(text), notes


def _fallback_cargo(text: str) -> dict:
    data: dict = {"package": {}, "features": {}, "dependencies": {}}
    section = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0] if not raw.lstrip().startswith("#") else ""
        line = line.strip()
        if not line:
            continue
        match = re.match(r"^\[([^\]]+)\]$", line)
        if match:
            section = match.group(1).strip()
            continue
        if "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        key = key.strip('"').strip("'")
        if section == "package":
            data["package"][key] = value.strip('"').strip("'")
        elif section == "features":
            names = re.findall(r'"([^"]+)"', value)
            data["features"][key] = names
        elif section == "dependencies":
            data["dependencies"][key] = value
    return data


def mask_rust(text: str) -> str:
    """Blank comments and string contents while preserving line count."""
    out = list(text)
    i = 0
    n = len(text)
    state = "code"
    block_depth = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                state = "line_comment"
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if ch == "/" and nxt == "*":
                state = "block_comment"
                block_depth = 1
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if ch == '"':
                state = "string"
                i += 1
                continue
            i += 1
            continue
        if state == "line_comment":
            if ch == "\n":
                state = "code"
            else:
                out[i] = " "
            i += 1
            continue
        if state == "block_comment":
            if ch == "/" and nxt == "*":
                block_depth += 1
                out[i] = out[i + 1] = " "
                i += 2
                continue
            if ch == "*" and nxt == "/":
                block_depth -= 1
                out[i] = out[i + 1] = " "
                i += 2
                if block_depth == 0:
                    state = "code"
                continue
            if ch != "\n":
                out[i] = " "
            i += 1
            continue
        if state == "string":
            if ch == "\\":
                out[i] = " "
                if i + 1 < n and text[i + 1] != "\n":
                    out[i + 1] = " "
                i += 2
                continue
            if ch == '"':
                state = "code"
                i += 1
                continue
            if ch != "\n":
                out[i] = " "
            i += 1
            continue
    return "".join(out)


def collect_attr(lines: list[str], start: int) -> tuple[str, int]:
    depth = 0
    parts: list[str] = []
    i = start
    while i < len(lines):
        line = lines[i]
        parts.append(line.strip())
        depth += sum(line.count(ch) for ch in "([{") - sum(line.count(ch) for ch in ")]}")
        i += 1
        if depth <= 0:
            break
    return " ".join(parts), i


def declaration_header(lines: list[str], start: int) -> str:
    parts: list[str] = []
    for i in range(start, min(len(lines), start + 60)):
        line = lines[i]
        cut = None
        for pos, ch in enumerate(line):
            if ch in "{;":
                cut = pos
                break
        if cut is not None:
            parts.append(line[: cut + 1])
            break
        parts.append(line)
    return " ".join(parts).strip()


def struct_body(lines: list[str], start: int) -> tuple[str | None, int]:
    text = "\n".join(lines[start : min(len(lines), start + 500)])
    open_idx = text.find("{")
    semi_idx = text.find(";")
    if open_idx == -1 or (semi_idx != -1 and semi_idx < open_idx):
        return None, 0
    depth = 0
    end_idx = None
    for pos in range(open_idx, len(text)):
        if text[pos] == "{":
            depth += 1
        elif text[pos] == "}":
            depth -= 1
            if depth == 0:
                end_idx = pos
                break
    if end_idx is None:
        return None, 0
    body = text[open_idx + 1 : end_idx]
    body_start_line = start + 1 + text[: open_idx + 1].count("\n")
    return body, body_start_line


def parse_derives(attrs: list[str]) -> set[str]:
    traits: set[str] = set()
    for attr in attrs:
        for match in re.finditer(r"\bderive\s*\(([^)]*)\)", attr, re.S):
            for part in match.group(1).split(","):
                name = part.strip().split("::")[-1].strip()
                name = re.sub(r"\s.*$", "", name)
                if name:
                    traits.add(name)
    return traits


def strip_leading_generics(text: str) -> str:
    text = text.lstrip()
    if not text.startswith("<"):
        return text
    depth = 0
    for pos, ch in enumerate(text):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
            if depth == 0:
                return text[pos + 1 :].lstrip()
    return text


def last_segment(path: str) -> str:
    return path.split("::")[-1].strip()


def collect_impl_traits(files: list[Path]) -> dict[str, set[str]]:
    impls: dict[str, set[str]] = {}
    for file in files:
        text = mask_rust(file.read_text(encoding="utf-8-sig", errors="replace"))
        for match in IMPL_RE.finditer(text):
            header = match.group("header").strip()
            header = re.sub(r"^impl\b", "", header, count=1).strip()
            header = strip_leading_generics(header)
            trait_match = re.match(r"([A-Za-z_][A-Za-z0-9_:]*)", header)
            if not trait_match:
                continue
            trait = last_segment(trait_match.group(1))
            ty = last_segment(match.group("ty"))
            if trait and ty:
                impls.setdefault(ty, set()).add(trait)
    return impls


def nearest_impl_type(lines: list[str], idx: int) -> str | None:
    for j in range(idx - 1, max(-1, idx - 200), -1):
        stripped = lines[j].strip()
        if not re.match(r"^impl\b", stripped):
            continue
        header = declaration_header(lines, j)
        header = re.sub(r"^impl\b", "", header, count=1).strip()
        header = strip_leading_generics(header)
        header = header.split("{", 1)[0]
        header = re.split(r"\bwhere\b", header, maxsplit=1)[0].strip()
        if " for " in header:
            header = header.rsplit(" for ", 1)[1]
        type_match = re.search(r"([A-Za-z_][A-Za-z0-9_:]*)", header)
        return last_segment(type_match.group(1)) if type_match else None
    return None


def find_crate_docs(text: str) -> str:
    docs: list[str] = []
    started = False
    lines = text.splitlines()
    i = 0
    while i < min(len(lines), 400):
        stripped = lines[i].strip()
        if stripped.startswith("/*!"):
            chunk = stripped[3:]
            while "*/" not in chunk and i + 1 < len(lines):
                i += 1
                chunk += "\n" + lines[i].strip()
            docs.append(chunk.split("*/", 1)[0].strip())
            started = True
            i += 1
            continue
        i += 1
        if stripped.startswith("//!"):
            docs.append(stripped[3:].strip())
            started = True
            continue
        if stripped.startswith("#![doc"):
            docs.append(stripped)
            started = True
            continue
        if stripped.startswith("#![") or stripped.startswith("//") or not stripped:
            continue
        if started:
            break
        # Inner attributes may precede docs; the first real item ends the header.
        if re.match(
            r"^(pub|mod|fn|struct|enum|trait|impl|use|const|static|type|extern|unsafe|async|macro_rules!)\b",
            stripped,
        ):
            break
    return "\n".join(docs)


def scan_rust_file(
    path: Path,
    root: Path,
    inventory: Inventory,
    derives_by_type: dict[str, set[str]],
    error_candidates: dict[str, Finding],
    new_candidates: list[dict],
) -> list[Finding]:
    findings: list[Finding] = []
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.splitlines()
    file_rel = rel(path, root)
    pending_attrs: list[str] = []
    pending_docs: list[str] = []

    masked = mask_rust(text)
    for match in MANUAL_INTO_RE.finditer(masked):
        line = masked.count("\n", 0, match.start()) + 1
        trait = match.group("trait")
        findings.append(
            Finding(
                guideline="C-CONV-TRAITS",
                severity="high",
                file=file_rel,
                line=line,
                item=f"impl {trait}<...>",
                message=f"Manual `impl {trait}<...>` found; `{trait}` has a blanket impl from "
                f"`{'TryFrom' if trait == 'TryInto' else 'From'}`.",
                suggestion=f"Implement `{'TryFrom' if trait == 'TryInto' else 'From'}` instead.",
            )
        )

    i = 0
    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        line_no = i + 1

        if not stripped:
            i += 1
            continue
        if stripped.startswith("///") or stripped.startswith("//!"):
            pending_docs.append(stripped[3:].strip())
            i += 1
            continue
        if stripped.startswith("/**") and not stripped.startswith("/***"):
            chunk = stripped[3:]
            parts: list[str] = []
            while "*/" not in chunk and i + 1 < len(lines):
                parts.append(chunk)
                i += 1
                nxt = lines[i].strip()
                if nxt.startswith("*/"):
                    chunk = nxt
                elif nxt.startswith("*"):
                    chunk = nxt.lstrip("*").strip()
                else:
                    chunk = nxt
            parts.append(chunk.split("*/", 1)[0])
            pending_docs.extend(part.strip() for part in parts if part.strip())
            i += 1
            continue
        if stripped.startswith("#[") or stripped.startswith("#!["):
            attr, next_i = collect_attr(lines, i)
            pending_attrs.append(attr)
            doc_attr = re.match(r'#\[\s*doc\s*=\s*"((?:\\.|[^"])*)"\s*\]', attr, re.S)
            if doc_attr:
                pending_docs.append(doc_attr.group(1))
            i = next_i
            continue
        if stripped.startswith("//"):
            i += 1
            continue

        macro_match = MACRO_RULES_RE.match(raw)
        if macro_match:
            name = macro_match.group("name")
            if any("macro_export" in attr for attr in pending_attrs):
                inventory.exported_macros.append(name)
            pending_attrs = []
            pending_docs = []
            i += 1
            continue

        item_match = ITEM_RE.match(raw)
        if not item_match:
            pending_attrs = []
            pending_docs = []
            i += 1
            continue

        if item_match.group("fn"):
            kind, name = "fn", item_match.group("fn")
        else:
            kind, name = item_match.group("kind"), item_match.group("name")

        attrs = pending_attrs
        doc_text = "\n".join(pending_docs)
        has_docs = bool(doc_text.strip())
        attr_text = " ".join(attrs)
        derives = parse_derives(attrs)
        sig = declaration_header(lines, i)
        item_label = f"{kind} {name}"
        pending_attrs = []
        pending_docs = []

        is_doc_hidden = bool(re.search(r"doc\s*\(\s*hidden\s*\)", attr_text))
        cfg_test = bool(re.search(r"cfg\s*\(\s*test\s*\)", attr_text))

        if not is_doc_hidden and not cfg_test and kind != "mod":
            if not has_docs:
                findings.append(
                    Finding(
                        guideline="C-EXAMPLE",
                        severity="medium",
                        file=file_rel,
                        line=line_no,
                        item=item_label,
                        message="Public item has no doc comment; the guidelines ask every public "
                        "item to be documented with an example (within reason).",
                        suggestion="Add rustdoc explaining why the item exists, with a short example "
                        "or a link to an example on a related item.",
                    )
                )
            else:
                if kind in {"fn", "struct", "enum", "trait", "type"} and not re.search(
                    r"```|~~~", doc_text
                ):
                    findings.append(
                        Finding(
                            guideline="C-EXAMPLE",
                            severity="low",
                            file=file_rel,
                            line=line_no,
                            item=item_label,
                            message="Docs contain no code example; an example (or a link to one) "
                            "shows users why to reach for the item.",
                            suggestion="Add a runnable rustdoc example or link to an existing one.",
                        )
                    )
                unwrap_match = DOC_UNWRAP_RE.search(doc_text)
                if unwrap_match:
                    findings.append(
                        Finding(
                            guideline="C-QUESTION-MARK",
                            severity="medium",
                            file=file_rel,
                            line=line_no,
                            item=item_label,
                            message="Doc example uses `unwrap()` or `try!`; examples are often copied "
                            "verbatim, so they should show `?` error handling.",
                            suggestion="Use `?` and a hidden `fn main() -> Result<(), Box<dyn Error>>` wrapper.",
                        )
                    )

        if kind == "struct":
            inventory.public_types.append(name)
            derives_by_type.setdefault(name, set()).update(derives)
            body, body_start = struct_body(lines, i)
            public_fields: list[str] = []
            field_line = line_no
            if body is not None:
                for offset, body_line in enumerate(body.splitlines()):
                    field_match = re.match(r"^\s*pub\s+([A-Za-z_][A-Za-z0-9_]*)\s*:", body_line)
                    if field_match:
                        if not public_fields:
                            field_line = body_start + offset
                        public_fields.append(field_match.group(1))
            else:
                tuple_match = re.search(
                    r"\bstruct\s+" + re.escape(name) + r"\b[^(;]*\((.*?)\)\s*;?", sig, re.S
                )
                if tuple_match:
                    for tuple_field in re.finditer(
                        r"\bpub\s+(?!\()(?=[A-Za-z_#\[])", tuple_match.group(1)
                    ):
                        public_fields.append(f"tuple field #{len(public_fields) + 1}")
            if public_fields and not is_doc_hidden and not cfg_test:
                findings.append(
                    Finding(
                        guideline="C-STRUCT-PRIVATE",
                        severity="medium",
                        file=file_rel,
                        line=field_line,
                        item=item_label,
                        message="Struct exposes public field(s) "
                        + ", ".join(f"`{field}`" for field in public_fields[:8])
                        + ("..." if len(public_fields) > 8 else "")
                        + "; this fixes the representation and prevents enforcing invariants "
                        "unless it is deliberately passive C-style data.",
                        suggestion="Make fields private and expose accessors/constructors that preserve "
                        "invariants, unless a passive data bundle is intended.",
                    )
                )
        elif kind == "enum":
            inventory.public_types.append(name)
            derives_by_type.setdefault(name, set()).update(derives)
        elif kind == "trait":
            inventory.public_traits.append(name)
        elif kind == "type":
            derives_by_type.setdefault(name, set()).update(derives)

        if kind in {"struct", "enum"}:
            bound_traits = sorted(
                set(
                    re.findall(
                        r"[:+]\s*(?:[A-Za-z_][A-Za-z0-9_]*::)*("
                        + "|".join(sorted(DERIVABLE_BOUNDS))
                        + r")\b",
                        sig,
                    )
                )
            )
            if bound_traits and not is_doc_hidden and not cfg_test:
                traits_text = ", ".join(f"`{trait}`" for trait in bound_traits)
                findings.append(
                    Finding(
                        guideline="C-STRUCT-BOUNDS",
                        severity="medium",
                        file=file_rel,
                        line=line_no,
                        item=item_label,
                        message=f"Generic declaration repeats derivable trait bound(s) {traits_text}; "
                        "derive emits its own impl and a manual bound is unnecessary and a future "
                        "breaking-change hazard.",
                        suggestion="Remove derivable trait bounds from the type definition; keep only "
                        "bounds required by associated types, `?Sized`, or a `Drop` impl.",
                    )
                )
            if not is_doc_hidden and not cfg_test:
                error_candidates[name] = Finding(
                    guideline="C-GOOD-ERR",
                    severity="high",
                    file=file_rel,
                    line=line_no,
                    item=item_label,
                    message="Public type appears to be an error type but no `std::error::Error` "
                    "implementation or derive was detected.",
                    suggestion="Implement `std::error::Error` (plus `Debug` and `Display`) or derive "
                    "it via a crate such as `thiserror`.",
                )

        if kind == "fn":
            before_return = sig.split("->", 1)[0]
            has_receiver = bool(re.search(r"\bself\b", before_return))
            has_borrowed_receiver = bool(
                re.search(r"&\s*(?:'[A-Za-z_][A-Za-z0-9_]*\s+)?(?:mut\s+)?self\b", before_return)
            )
            excluded_getters = {"get_mut", "get_unchecked", "get_unchecked_mut"}
            if (
                name.startswith("get_")
                and name not in excluded_getters
                and not name.startswith("get_or_")
                and has_receiver
                and not cfg_test
            ):
                findings.append(
                    Finding(
                        guideline="C-GETTER",
                        severity="medium",
                        file=file_rel,
                        line=line_no,
                        item=item_label,
                        message="Getter uses a `get_` prefix; Rust convention omits `get_` for direct "
                        "field-like getters.",
                        suggestion=f"Rename to `{name[4:]}` (or `{name[4:]}_mut` for a mutable getter) "
                        "unless `get` names a fallible lookup.",
                    )
                )
            if name.startswith("into_") and has_borrowed_receiver:
                findings.append(
                    Finding(
                        guideline="C-CONV",
                        severity="medium",
                        file=file_rel,
                        line=line_no,
                        item=item_label,
                        message="`into_*` conversion takes a borrowed receiver; `into_` means "
                        "owned-to-owned consumption.",
                        suggestion="Take `self` by value for `into_*`, or rename to `to_*`/`as_*` "
                        "to match the cost and ownership.",
                    )
                )
            if "->" in sig:
                return_type = sig.split("->", 1)[1]
            else:
                return_type = ""
            if "Result" in return_type:
                if RESULT_UNIT_RE.search(return_type) and not cfg_test:
                    findings.append(
                        Finding(
                            guideline="C-GOOD-ERR",
                            severity="high",
                            file=file_rel,
                            line=line_no,
                            item=item_label,
                            message="Returns `Result<_, ()>`; unit error types lose `Error`, `Display`, "
                            "`?` conversion, and source chaining.",
                            suggestion="Return a named error type implementing `std::error::Error`.",
                        )
                    )
                if has_docs and not HEADING_RE["errors"].search(doc_text):
                    findings.append(
                        Finding(
                            guideline="C-FAILURE",
                            severity="medium",
                            file=file_rel,
                            line=line_no,
                            item=item_label,
                            message="Fallible function lacks an `# Errors` section in its docs.",
                            suggestion="Document which error conditions can occur and what the error "
                            "means in an `# Errors` section.",
                        )
                    )
            if (
                re.match(
                    r"^\s*pub\s+(?:(?:const|async)\s+)*unsafe\s+(?:extern\s+(?:\"[^\"]*\"\s+)?)?fn\b",
                    raw,
                )
                and not cfg_test
            ):
                if not HEADING_RE["safety"].search(doc_text):
                    findings.append(
                        Finding(
                            guideline="C-FAILURE",
                            severity="high",
                            file=file_rel,
                            line=line_no,
                            item=item_label,
                            message="Unsafe public function lacks a `# Safety` section documenting "
                            "the caller's obligations.",
                            suggestion="Add `# Safety` explaining every invariant callers must uphold.",
                        )
                    )
            if name == "new" and not has_receiver and re.search(r"\bnew\s*\(\s*\)", sig):
                impl_type = nearest_impl_type(lines, i)
                if impl_type:
                    new_candidates.append(
                        {
                            "type": impl_type,
                            "file": file_rel,
                            "line": line_no,
                            "item": item_label,
                        }
                    )

        i += 1

    return findings


def check_cargo(crate_dir: Path, cargo: dict, inventory: Inventory) -> list[Finding]:
    findings: list[Finding] = []
    root_rel = "Cargo.toml"
    package = cargo.get("package") or {}
    inventory.package = {
        "name": package.get("name", "<unknown>"),
        "version": package.get("version", "<unknown>"),
    }

    for field_name in COMMON_METADATA:
        value = package.get(field_name)
        if isinstance(value, dict) and value.get("workspace") is True:
            inventory.metadata_inherited.append(field_name)
            continue
        if value is None or value == "" or value == []:
            if field_name == "license" and isinstance(package.get("license-file"), str):
                inventory.metadata_present.append("license-file")
                continue
            inventory.metadata_missing.append(field_name)
            if field_name in {"description", "license", "repository"}:
                severity = "medium"
            elif field_name == "authors":
                severity = "low"
            else:
                severity = "low"
            note = (
                " (the guideline lists `authors`, though modern Cargo treats it as optional)"
                if field_name == "authors"
                else ""
            )
            findings.append(
                Finding(
                    guideline="C-METADATA",
                    severity=severity,
                    file=root_rel,
                    line=0,
                    item=f"package.{field_name}",
                    message=f"`[package]` is missing `{field_name}`{note}.",
                    suggestion=f"Add `{field_name}` to `[package]` metadata.",
                )
            )
        else:
            inventory.metadata_present.append(field_name)

    license_value = package.get("license")
    if isinstance(license_value, dict):
        license_value = None
    if isinstance(license_value, str) and license_value.strip():
        lowered = license_value.lower()
        if any(hint in lowered for hint in COPYLEFT_HINTS):
            findings.append(
                Finding(
                    guideline="C-PERMISSIVE",
                    severity="medium",
                    file=root_rel,
                    line=0,
                    item="package.license",
                    message=f"License `{license_value}` is not permissive (or is weak copyleft); "
                    "check compatibility with the Rust ecosystem and dependencies.",
                    suggestion="Prefer a permissive license such as `MIT OR Apache-2.0`.",
                )
            )
        elif "apache" in lowered and not any(
            hint in lowered for hint in ("mit", "bsd", "isc", "zlib", "llvm")
        ):
            findings.append(
                Finding(
                    guideline="C-PERMISSIVE",
                    severity="low",
                    file=root_rel,
                    line=0,
                    item="package.license",
                    message=f"License `{license_value}` is Apache-only; the guidelines note dual "
                    "`MIT OR Apache-2.0` maximizes ecosystem compatibility.",
                    suggestion="Consider dual-licensing as `MIT OR Apache-2.0`.",
                )
            )
        elif not any(hint in lowered for hint in PERMISSIVE_HINTS):
            findings.append(
                Finding(
                    guideline="C-PERMISSIVE",
                    severity="low",
                    file=root_rel,
                    line=0,
                    item="package.license",
                    message=f"Could not recognize `{license_value}` as a permissive license; verify "
                    "compatibility manually.",
                    suggestion="Use a permissive license compatible with the Rust ecosystem.",
                )
            )

    features = cargo.get("features") or {}
    inventory.features = sorted(features.keys()) if isinstance(features, dict) else []
    for feature in inventory.features:
        lowered = feature.lower()
        if re.match(r"^(?:use|with|no)[-_]", lowered):
            findings.append(
                Finding(
                    guideline="C-FEATURE",
                    severity="medium",
                    file=root_rel,
                    line=0,
                    item=f"features.{feature}",
                    message=f"Feature name `{feature}` uses a placeholder or negative prefix; feature "
                    "names should be the meaningful name itself and features must be additive.",
                    suggestion="Rename to the plain capability name (for example `std` or `serde`).",
                )
            )
        if "serde" in lowered and feature != "serde":
            findings.append(
                Finding(
                    guideline="C-SERDE",
                    severity="medium",
                    file=root_rel,
                    line=0,
                    item=f"features.{feature}",
                    message=f"Serde-related feature is named `{feature}`; ecosystem convention is the "
                    "exact feature name `serde`.",
                    suggestion="Rename the feature to `serde`.",
                )
            )

    changelog_hits = []
    for pattern in ("CHANGELOG*", "CHANGES*", "RELEASE*", "NEWS*", "HISTORY*"):
        changelog_hits.extend(p for p in crate_dir.glob(pattern) if p.is_file())
    if not changelog_hits:
        readme_text = ""
        for readme in crate_dir.glob("README*"):
            if readme.is_file():
                readme_text += readme.read_text(encoding="utf-8-sig", errors="replace")
        mentions = re.search(r"changelog|change log|release notes|/releases", readme_text, re.I)
        if not mentions:
            findings.append(
                Finding(
                    guideline="C-RELNOTES",
                    severity="low",
                    file=root_rel,
                    line=0,
                    item="release notes",
                    message="No changelog/release-notes file or README reference was found; release "
                    "notes should document significant changes and breaking changes.",
                    suggestion="Maintain release notes (e.g. `CHANGELOG.md`) or link the repository's "
                    "release page from the crate docs.",
                )
            )

    return findings


def check_crate_docs(crate_dir: Path, cargo: dict) -> list[Finding]:
    findings: list[Finding] = []
    lib = None
    lib_section = cargo.get("lib") or {}
    if isinstance(lib_section, dict) and isinstance(lib_section.get("path"), str):
        candidate = crate_dir / lib_section["path"]
        if candidate.is_file():
            lib = candidate
    if lib is None:
        default_lib = crate_dir / "src" / "lib.rs"
        if default_lib.is_file():
            lib = default_lib
    if lib is None:
        return findings

    text = lib.read_text(encoding="utf-8-sig", errors="replace")
    docs = find_crate_docs(text)
    file_rel = rel(lib, crate_dir)
    if not docs.strip():
        findings.append(
            Finding(
                guideline="C-CRATE-DOC",
                severity="high",
                file=file_rel,
                line=1,
                item="crate docs",
                message="No crate-level docs found in the library root; users need an overview and "
                "an example to understand and adopt the crate.",
                suggestion="Add `//!` crate docs covering purpose, a runnable example, and links to "
                "key items or feature flags.",
            )
        )
    elif "```" not in docs and "include_str!" not in docs:
        findings.append(
            Finding(
                guideline="C-CRATE-DOC",
                severity="low",
                file=file_rel,
                line=1,
                item="crate docs",
                message="Crate-level docs contain no code example (or included README example).",
                suggestion="Add a short crate-level example showing the main use case.",
            )
        )
    return findings


def evaluate_collected(
    inventory: Inventory,
    derives_by_type: dict[str, set[str]],
    impl_traits: dict[str, set[str]],
    error_candidates: dict[str, Finding],
    new_candidates: list[dict],
) -> list[Finding]:
    findings: list[Finding] = []
    for name in sorted(set(inventory.public_types)):
        traits = derives_by_type.get(name, set()) | impl_traits.get(name, set())
        if "Debug" not in traits:
            findings.append(
                Finding(
                    guideline="C-DEBUG",
                    severity="high",
                    file="",
                    line=0,
                    item=f"type {name}",
                    message=f"Public type `{name}` has no detected `Debug` implementation/derive; "
                    "exceptions are rare.",
                    suggestion="Derive or implement `Debug` (and ensure the output is never empty).",
                )
            )

    for name, candidate in sorted(error_candidates.items()):
        if not re.search(r"Error$", name):
            continue
        traits = derives_by_type.get(name, set()) | impl_traits.get(name, set())
        if "Error" not in traits:
            findings.append(candidate)
        if "Display" not in traits:
            findings.append(
                Finding(
                    guideline="C-GOOD-ERR",
                    severity="medium",
                    file=candidate.file,
                    line=candidate.line,
                    item=candidate.item,
                    message=f"Error type `{name}` has no detected `Display` implementation; "
                    "`std::error::Error` requires `Debug + Display`.",
                    suggestion="Implement `Display` with a concise lowercase message, without trailing punctuation.",
                )
            )

    for candidate in new_candidates:
        name = candidate["type"]
        if name not in inventory.public_types:
            continue
        traits = derives_by_type.get(name, set()) | impl_traits.get(name, set())
        if "Default" not in traits:
            findings.append(
                Finding(
                    guideline="C-COMMON-TRAITS",
                    severity="medium",
                    file=candidate["file"],
                    line=candidate["line"],
                    item=candidate["item"],
                    message=f"`{name}::new()` takes no arguments but no `Default` impl/derive was "
                    "detected; an empty `new` and `Default` should usually both exist with the same behavior.",
                    suggestion=f"Implement `Default` for `{name}` (it may delegate to `new`).",
                )
            )
    return findings


def build_inventory(crate_dir: Path, cargo: dict, inventory: Inventory) -> None:
    package = cargo.get("package") or {}
    inventory.public_types = sorted(set(inventory.public_types))
    inventory.public_traits = sorted(set(inventory.public_traits))
    inventory.exported_macros = sorted(set(inventory.exported_macros))
    if package.get("name"):
        inventory.package.setdefault("name", package.get("name"))
    if package.get("version"):
        inventory.package.setdefault("version", package.get("version"))


def render_markdown(crate_dir: Path, inventory: Inventory, findings: list[Finding], notes: list[str]) -> str:
    package = inventory.package
    title = f"{package.get('name', '<unknown>')} {package.get('version', '')}".strip()
    out: list[str] = []
    out.append(f"# Rust API Guidelines heuristic scan: {title}")
    out.append("")
    out.append(
        "> Heuristic first pass generated by `scripts/audit_public_api.py`. These are candidate "
        "leads, not definitive compliance results; verify each against the code. A clean scan is "
        "not proof of compliance, and many semantic guidelines are not checked by this script."
    )
    out.append("")
    out.append("## Inventory")
    out.append("")
    if package:
        out.append(f"- Package: `{package.get('name', '<unknown>')}` {package.get('version', '')}")
    types = inventory.public_types
    traits = inventory.public_traits
    macros = inventory.exported_macros

    def preview(names: list[str], limit: int = 25) -> str:
        if not names:
            return "none"
        shown = ", ".join(f"`{name}`" for name in names[:limit])
        return shown + (f" (+{len(names) - limit} more)" if len(names) > limit else "")

    out.append(f"- Public types ({len(types)}): {preview(types)}")
    out.append(f"- Public traits ({len(traits)}): {preview(traits)}")
    out.append(f"- Exported macros ({len(macros)}): {preview(macros)}")
    out.append(f"- Features: {preview(inventory.features)}")
    if inventory.metadata_present or inventory.metadata_missing or inventory.metadata_inherited:
        out.append(
            "- Cargo metadata present: "
            + (", ".join(inventory.metadata_present) or "none")
            + "; missing: "
            + (", ".join(inventory.metadata_missing) or "none")
            + ("; inherited from workspace: " + ", ".join(inventory.metadata_inherited) if inventory.metadata_inherited else "")
        )
    for note in notes + inventory.notes:
        out.append(f"- Note: {note}")
    out.append("")

    out.append(f"## Candidate findings ({len(findings)})")
    out.append("")
    if not findings:
        out.append("No heuristic candidates found. This does not mean the crate conforms: check the manual families below.")
        out.append("")
    labels = {"high": "High priority", "medium": "Medium priority", "low": "Low priority / polish"}
    for severity in ("high", "medium", "low"):
        group = [f for f in findings if f.severity == severity]
        if not group:
            continue
        out.append(f"### {labels[severity]} ({len(group)})")
        out.append("")
        out.append("| ID | Location | Item | Finding | Suggested check |")
        out.append("| --- | --- | --- | --- | --- |")
        for finding in group:
            location = f"`{finding.file}:{finding.line}`" if finding.line else f"`{finding.file}`"
            message = finding.message.replace("|", "\\|").replace("\n", " ")
            suggestion = finding.suggestion.replace("|", "\\|").replace("\n", " ")
            out.append(
                f"| {finding.guideline} | {location} | `{finding.item}` | {message} | {suggestion} |"
            )
        out.append("")

    out.append("## Not checked by this script (manual / semantic review)")
    out.append("")
    out.append(
        "- **Naming:** casing, conversion prefixes beyond `get_`/`into_` receivers, "
        "`C-ITER`/`C-ITER-TY`, word order, feature semantics.\n"
        "- **Interoperability:** applicability of common traits beyond `Debug`, `Default`+`new`, "
        "conversion trait coverage, `FromIterator`/`Extend`, Serde coverage, `Send`/`Sync`, "
        "numeric formatting, by-value `Read`/`Write`, public dependency stability.\n"
        "- **Macros:** `C-EVOCATIVE`, `C-MACRO-ATTR`, `C-ANYWHERE`, `C-MACRO-VIS`, `C-MACRO-TY`.\n"
        "- **Documentation:** link correctness, `C-LINK`, `C-HIDDEN`, panic docs, crate-level depth, "
        "release-note content (only file presence is checked).\n"
        "- **Predictability & flexibility:** `C-SMART-PTR`, `C-CONV-SPECIFIC`, `C-METHOD`, "
        "`C-NO-OUT`, `C-OVERLOAD`, `C-DEREF`, `C-INTERMEDIATE`, `C-CALLER-CONTROL`, `C-GENERIC`, "
        "`C-OBJECT`.\n"
        "- **Type safety, dependability, future proofing:** `C-NEWTYPE`, `C-CUSTOM-TYPE`, "
        "`C-BITFLAG`, `C-BUILDER`, `C-VALIDATE`, `C-DTOR-FAIL`, `C-DTOR-BLOCK`, `C-DEBUG-NONEMPTY`, "
        "`C-SEALED`, `C-NEWTYPE-HIDE`, trait/struct intent.\n"
        "- **Necessities:** dependency licenses and stability of public dependencies."
    )
    out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crate_dir", nargs="?", default=".", help="Path to the crate directory (default: .)")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args(argv)

    crate_dir = Path(args.crate_dir).resolve()
    if not crate_dir.exists():
        print(f"error: {crate_dir} does not exist", file=sys.stderr)
        return 2

    cargo, notes = load_cargo(crate_dir)
    inventory = Inventory()
    src_dir = crate_dir / "src"
    files = sorted(p for p in src_dir.rglob("*.rs")) if src_dir.is_dir() else []
    if not files:
        notes.append(f"No Rust source files found under {src_dir}.")

    impl_traits = collect_impl_traits(files)
    derives_by_type: dict[str, set[str]] = {}
    error_candidates: dict[str, Finding] = {}
    new_candidates: list[dict] = []
    findings: list[Finding] = []

    for file in files:
        findings.extend(
            scan_rust_file(
                file,
                crate_dir,
                inventory,
                derives_by_type,
                error_candidates,
                new_candidates,
            )
        )

    findings.extend(check_cargo(crate_dir, cargo, inventory))
    findings.extend(check_crate_docs(crate_dir, cargo))
    findings.extend(
        evaluate_collected(inventory, derives_by_type, impl_traits, error_candidates, new_candidates)
    )
    build_inventory(crate_dir, cargo, inventory)

    # Fill in locations for type-level findings using first public type occurrence.
    type_locations: dict[str, tuple[str, int]] = {}
    for file in files:
        file_rel = rel(file, crate_dir)
        for idx, raw in enumerate(file.read_text(encoding="utf-8-sig", errors="replace").splitlines(), start=1):
            match = ITEM_RE.match(raw)
            if match and match.group("name"):
                type_locations.setdefault(match.group("name"), (file_rel, idx))
    for finding in findings:
        if not finding.file and finding.item.startswith("type "):
            name = finding.item[5:].strip()
            location = type_locations.get(name)
            if location:
                finding.file, finding.line = location
        if not finding.file:
            finding.file = "<unknown>"

    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.guideline, f.file, f.line, f.item))

    if args.format == "json":
        payload = {
            "tool": "audit_public_api.py",
            "disclaimer": "Heuristic first pass only; verify all findings and check semantic guidelines manually.",
            "crate": str(crate_dir),
            "package": inventory.package,
            "inventory": asdict(inventory),
            "findings": [asdict(finding) for finding in findings],
            "notes": notes,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=True))
    else:
        print(render_markdown(crate_dir, inventory, findings, notes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
