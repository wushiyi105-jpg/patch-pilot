"""Pure rules for workspace paths, patch boundaries, evidence, and config identity."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Iterable

from .errors import ValidationError

TEXT_SUFFIXES = {".py", ".toml", ".txt", ".md", ".json", ".cfg", ".ini", ".yaml", ".yml", ".rst"}
MAX_TEXT_FILES = 200
MAX_IMPORT_BYTES = 2_000_000
MAX_FILE_BYTES = 400_000
MAX_PATCH_BYTES = 60_000
MAX_READ_BYTES = 20_000
MAX_LOG_CHARS = 20_000

_PATCH_FILE_RE = re.compile(r"^(?:---|\+\+\+) [ab]/(.+)$", re.MULTILINE)
_DIFF_GIT_RE = re.compile(r"^diff --git a/(.+) b/(.+)$", re.MULTILINE)


def now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def mask_key(key: str) -> str:
    cleaned = key.strip()
    if len(cleaned) <= 8:
        return "••••"
    return f"{cleaned[:3]}…{cleaned[-4:]}"


def config_fingerprint(base_url: str, model: str, key_last4: str, version: int) -> str:
    material = f"{base_url.strip()}|{model.strip()}|{key_last4}|{version}".encode("utf-8")
    return "sha256:" + hashlib.sha256(material).hexdigest()


def text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_patch_text(patch_text: str) -> str:
    """Normalize browser textarea CRLF without changing the diff meaning."""
    return (patch_text or "").replace("\r\n", "\n").replace("\r", "\n")


def patch_sha256(patch_text: str) -> str:
    return text_sha256(normalize_patch_text(patch_text).strip() + "\n")


def host_of(base_url: str) -> str:
    from urllib.parse import urlparse

    parsed = urlparse(base_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValidationError("API Base URL must start with http:// or https:// and include a host")
    return parsed.netloc


def normalize_rel(value: str) -> str:
    raw = (value or "").strip().replace("\\", "/")
    if not raw:
        raise ValidationError("A relative path is required")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValidationError("Absolute paths are not allowed")
    parts = [part for part in raw.split("/") if part not in {"", "."}]
    if any(part == ".." for part in parts):
        raise ValidationError("Parent-directory paths are not allowed")
    if not parts or parts[0] == ".git":
        raise ValidationError("The .git directory is not readable from the workbench")
    return "/".join(parts)


def resolve_under(workspace: Path, relative: str) -> Path:
    relative = normalize_rel(relative)
    base = workspace.resolve()
    target = (base / relative).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValidationError("The path leaves the case workspace") from exc
    return target


def read_text_file(workspace: Path, relative: str, *, limit: int = MAX_READ_BYTES) -> str:
    target = resolve_under(workspace, relative)
    if not target.is_file():
        raise ValidationError(f"File not found: {relative}")
    if target.stat().st_size > limit:
        raise ValidationError(f"File is larger than {limit} bytes: {relative}")
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"File is not UTF-8 text: {relative}") from exc


def list_text_files(workspace: Path) -> list[str]:
    root = workspace.resolve()
    files: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            path.resolve().relative_to(root)
        except ValueError:
            continue
        files.append(path.relative_to(root).as_posix())
        if len(files) > MAX_TEXT_FILES:
            break
    return files


def validate_patch(patch_text: str) -> list[str]:
    text = normalize_patch_text(patch_text).strip()
    if not text:
        raise ValidationError("Patch is empty")
    if len(text.encode("utf-8")) > MAX_PATCH_BYTES:
        raise ValidationError("Patch is larger than 60 KB")
    if "GIT binary patch" in text or "Binary files" in text:
        raise ValidationError("Binary patches are not supported")
    if "diff --git" not in text:
        raise ValidationError("Patch must be a unified git diff")
    paths: list[str] = []
    for match in _DIFF_GIT_RE.finditer(text):
        for value in match.groups():
            paths.append(normalize_rel(value))
    for match in _PATCH_FILE_RE.finditer(text):
        paths.append(normalize_rel(match.group(1)))
    if not paths:
        raise ValidationError("Patch does not contain a file path")
    if any(path.endswith(".pyc") for path in paths):
        raise ValidationError("Compiled files are not supported")
    return sorted(set(paths))


def check_evidence(
    workspace: Path,
    evidence: Iterable[dict[str, Any]],
    *,
    allowed_paths: Iterable[str] | None = None,
    provided_excerpts: dict[str, str] | None = None,
    provided_lines: dict[str, dict[int | str, str]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    checked: list[dict[str, Any]] = []
    problems: list[str] = []
    allowed = {normalize_rel(path) for path in allowed_paths} if allowed_paths is not None else None
    for item in list(evidence)[:12]:
        if not isinstance(item, dict):
            problems.append("Evidence entry is not an object")
            continue
        path = str(item.get("path", ""))
        quote = str(item.get("quote", "")).strip()
        try:
            normalized = normalize_rel(path)
        except ValidationError as exc:
            problems.append(str(exc))
            continue
        if allowed is not None and normalized not in allowed:
            problems.append(f"Evidence path was not in the confirmed scope: {normalized}")
            continue
        try:
            line_number = int(item.get("line", 0))
        except (TypeError, ValueError):
            line_number = 0
        try:
            text = read_text_file(workspace, normalized, limit=MAX_FILE_BYTES)
        except ValidationError as exc:
            problems.append(str(exc))
            continue
        lines = text.splitlines()
        if line_number < 1 or line_number > len(lines):
            problems.append(f"Evidence line is outside {normalized}: {line_number}")
            continue
        if provided_lines is not None:
            sent_lines = provided_lines.get(normalized)
            if sent_lines is None:
                problems.append(f"Evidence path was not provided to the model: {normalized}")
                continue
            sent_line = sent_lines.get(line_number)
            if sent_line is None:
                sent_line = sent_lines.get(str(line_number))
            if sent_line is None:
                problems.append(f"Evidence line was not provided to the model: {normalized}:{line_number}")
                continue
            if not quote or quote not in sent_line:
                problems.append(f"Quote was not present in the provided excerpt: {normalized}:{line_number}")
                continue
        elif provided_excerpts is not None:
            excerpt = provided_excerpts.get(normalized)
            if excerpt is None:
                problems.append(f"Evidence path was not provided to the model: {normalized}")
                continue
            excerpt_lines = excerpt.splitlines()
            if line_number > len(excerpt_lines):
                problems.append(f"Evidence line was not provided to the model: {normalized}:{line_number}")
                continue
            if not quote or quote not in excerpt_lines[line_number - 1]:
                problems.append(f"Quote was not present in the provided excerpt: {normalized}:{line_number}")
                continue
        if not quote or quote not in lines[line_number - 1]:
            problems.append(f"Quote was not found on {normalized}:{line_number}")
            continue
        checked.append({"path": normalized, "line": line_number, "quote": quote})
    return checked, problems


def summarize_pytest(log: str) -> str:
    for line in reversed((log or "").splitlines()):
        stripped = line.strip().strip("=").strip()
        if re.search(r"\b(?:passed|failed|error|errors|no tests ran)\b", stripped, re.IGNORECASE):
            return stripped[:240]
    return "No pytest summary found"


def truncate(value: str, limit: int = MAX_LOG_CHARS) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + f"\n… truncated {len(value) - limit} characters"
