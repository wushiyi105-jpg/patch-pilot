"""Read-only unified-diff presentation; applying still uses the existing gate."""

from __future__ import annotations

import re
import shlex
from typing import Any

from patch_pilot.domain.rules import normalize_patch_text, patch_sha256

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")


def review_patch(text: str) -> dict[str, Any]:
    normalized = normalize_patch_text(text)
    files: list[dict[str, Any]] = []
    warnings: list[str] = []
    file = None
    hunk = None
    old = new = 0
    for line in normalized.splitlines():
        if line.startswith("diff --git "):
            try:
                parts = shlex.split(line)
                old_path, new_path = parts[2:4]
            except (ValueError, IndexError):
                old_path = new_path = "Unrecognized file header"
                warnings.append("A file header could not be parsed. Inspect the original diff.")
            file = {"path": new_path.removeprefix("b/"), "old_path": old_path.removeprefix("a/"),
                    "hunks": [], "added": 0, "removed": 0, "metadata": []}
            files.append(file)
            hunk = None
            continue
        if file is None:
            if line.strip():
                warnings.append("Content before the first file header is shown only in the original diff.")
            continue
        match = HUNK.match(line)
        if match:
            old, new = int(match[1]), int(match[3])
            hunk = {"header": line, "lines": [], "old_count": int(match[2] or 1),
                    "new_count": int(match[4] or 1), "old_seen": 0, "new_seen": 0}
            file["hunks"].append(hunk)
        elif hunk is not None and line[:1] in {"+", "-", " "}:
            kind = {"+": "added", "-": "removed", " ": "context"}[line[0]]
            hunk["lines"].append({"kind": kind, "text": line[1:],
                                  "old": None if kind == "added" else old,
                                  "new": None if kind == "removed" else new})
            if kind != "added":
                old += 1
                hunk["old_seen"] += 1
            if kind != "removed":
                new += 1
                hunk["new_seen"] += 1
            if kind != "context":
                file[kind] += 1
        elif line.startswith("\\ No newline") and hunk is not None:
            hunk["lines"].append({"kind": "note", "text": line, "old": None, "new": None})
        else:
            file["metadata"].append(line)
            if "Binary files" in line or "GIT binary patch" in line:
                warnings.append("Binary content cannot be reviewed as text.")
    for item in files:
        if not item["hunks"]:
            warnings.append(f"{item['path']}: no text hunks; inspect file metadata and the original diff.")
        for chunk in item["hunks"]:
            if chunk["old_seen"] != chunk["old_count"] or chunk["new_seen"] != chunk["new_count"]:
                warnings.append(f"{item['path']}: hunk line counts do not match; this is not an apply check.")
    return {"files": files, "added": sum(item["added"] for item in files),
            "removed": sum(item["removed"] for item in files), "sha256": patch_sha256(text),
            "warnings": list(dict.fromkeys(warnings)), "has_patch": bool(text.strip())}
