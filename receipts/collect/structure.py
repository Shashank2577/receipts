"""
Static structure analysis: function length, nesting depth, duplication, comments.

This is the "AST complexity and duplication" layer, implemented without a
language toolchain per language. It uses a real character scanner — one that
understands strings, escapes, and both comment styles — rather than naive regex
over raw lines, because brace counting that trips over a `"}"` inside a string
literal produces numbers that are worse than none.

It is explicitly a *proxy*, and every metric derived from it carries that label
plus the `CAVEAT_NO_AST` caveat. The trade-off is deliberate: a full parser per
language would be more accurate and would also mean shipping a toolchain for
Java, C#, TypeScript, Go, Python and Kotlin before the first number appears.
Trend accuracy is what leadership decisions need here, and a scanner delivers
that at a fraction of the cost.

Analysis runs against the current checkout of the default branch only, not every
historical revision. Re-parsing every version of every file across four years is
the kind of cost this system exists to avoid.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..model import StructureStats
from ..pathrules import PathClassifier
from .clone import list_tree, read_file

#: Languages whose blocks are delimited by braces.
_BRACE_EXTENSIONS = frozenset(
    {".java", ".cs", ".js", ".jsx", ".ts", ".tsx", ".go", ".kt", ".kts", ".scala", ".rs",
     ".c", ".h", ".cc", ".cpp", ".hpp", ".m", ".mm", ".swift", ".php", ".dart", ".groovy"}
)

#: Languages whose blocks are delimited by indentation.
_INDENT_EXTENSIONS = frozenset({".py", ".rb", ".ex", ".exs"})

#: Function/method declaration patterns, tried in order.
_FUNCTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*(?:async\s+)?def\s+\w+\s*\("),                       # Python
    re.compile(r"^\s*def\s+\w+"),                                          # Ruby
    re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?\w+\s*\("),                   # Go
    re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+\w+\s*[<(]"),            # Rust
    re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*\w*\s*\("),
    re.compile(                                                            # arrow function
        r"^\s*(?:export\s+)?(?:const|let|var)\s+\w+\s*(?::[^=]+)?=\s*(?:async\s*)?\([^)]*\)\s*(?::[^=]+)?=>"
    ),
    re.compile(                                                            # Java / C# / Kotlin
        # Modifiers are optional (`void go()` is a method), but a return type
        # *and* a name must both precede the parentheses. That two-word
        # requirement is what keeps `if (x) {`, `for (...) {` and `while (a) {`
        # out, since each has only one word before its bracket.
        r"^\s*(?:@\w+(?:\([^)]*\))?\s+)*"
        r"(?:(?:public|private|protected|internal|static|final|abstract|override|virtual|"
        r"async|sealed|partial|suspend|open|inline|extern|unsafe|new|synchronized|default)\s+)*"
        r"[\w<>\[\],\.\?]+\s+\w+\s*\([^;{]*\)\s*(?:where[^{]*)?(?:throws [\w<>, \.]+)?\s*(?:\{|=>|$)"
    ),
    re.compile(                                                            # constructor
        r"^\s*(?:public|private|protected|internal)\s+[A-Z]\w*\s*\([^;{]*\)\s*\{"
    ),
)

#: Lines this short after normalisation are structural noise, not duplication.
_MIN_DUP_LINE_LENGTH = 14


@dataclass(slots=True)
class _FileScan:
    lines: int = 0
    comment_lines: int = 0
    functions: list[tuple[str, int, int]] = field(default_factory=list)  # name, length, depth
    normalised: list[tuple[int, str]] = field(default_factory=list)      # line number, code


def analyse_repo(
    repo_path: Path,
    ref: str,
    classifier: PathClassifier,
    max_files: int = 1500,
    long_function_lines: int = 60,
    duplicate_window: int = 6,
) -> tuple[StructureStats, list[str]]:
    """Scan the default-branch checkout of one repository.

    `max_files` bounds the work on very large repositories. When the bound bites,
    a note is returned so the dashboard can state that the scan was partial —
    silently sampling and presenting the result as complete is the failure mode
    this whole system is built to avoid.
    """
    notes: list[str] = []
    tree = list_tree(repo_path, ref)
    if not tree:
        return StructureStats(), ["could not read the default-branch file tree; structure metrics omitted"]

    candidates = [p for p in tree if classifier.is_source_like(p)
                  and not classifier.classify(p).excluded]
    total_candidates = len(candidates)
    if total_candidates > max_files:
        # Deterministic stride sampling: reproducible between runs, and spread
        # across the tree rather than concentrated in whichever directory sorts first.
        stride = (total_candidates // max_files) + 1
        candidates = candidates[::stride]
        notes.append(
            f"structure scan sampled {len(candidates)} of {total_candidates} source files "
            f"(every {stride}th file, in path order) to bound run time. Rates are "
            "representative; absolute counts are not."
        )

    total = _FileScan()
    long_examples: list[tuple[str, str, int]] = []
    all_depths: list[int] = []
    windows: dict[str, list[tuple[str, int]]] = defaultdict(list)
    scanned_files = 0

    for path in candidates:
        content = read_file(repo_path, ref, path)
        if content is None:
            continue
        scan = scan_source(content, path)
        scanned_files += 1
        total.lines += scan.lines
        total.comment_lines += scan.comment_lines
        for name, length, depth in scan.functions:
            all_depths.append(depth)
            if length > long_function_lines:
                long_examples.append((path, name, length))
        total.functions.extend(scan.functions)

        for start in range(0, max(0, len(scan.normalised) - duplicate_window + 1)):
            chunk = scan.normalised[start : start + duplicate_window]
            digest = hashlib.blake2b(
                "\n".join(code for _, code in chunk).encode("utf-8"), digest_size=12
            ).hexdigest()
            windows[digest].append((path, chunk[0][0]))

    duplicated_positions: set[tuple[str, int]] = set()
    duplicate_blocks: list[tuple[str, str, int]] = []
    for occurrences in windows.values():
        if len(occurrences) < 2:
            continue
        for path, first_line in occurrences:
            for offset in range(duplicate_window):
                duplicated_positions.add((path, first_line + offset))
        first, second = occurrences[0], occurrences[1]
        duplicate_blocks.append(
            (f"{first[0]}:{first[1]}", f"{second[0]}:{second[1]}", len(occurrences))
        )

    duplicate_blocks.sort(key=lambda entry: entry[2], reverse=True)
    long_examples.sort(key=lambda entry: entry[2], reverse=True)

    stats = StructureStats(
        files_scanned=scanned_files,
        lines_scanned=total.lines,
        comment_lines=total.comment_lines,
        functions=len(total.functions),
        long_functions=sum(1 for _, length, _ in total.functions if length > long_function_lines),
        nesting_depths=tuple(all_depths),
        duplicated_lines=len(duplicated_positions),
        duplicate_blocks=tuple(duplicate_blocks[:25]),
        long_function_examples=tuple(long_examples[:25]),
        long_function_threshold=long_function_lines,
        duplicate_window=duplicate_window,
    )
    return stats, notes


def scan_source(content: str, path: str) -> _FileScan:
    """Scan one file for comments, functions, nesting, and duplication windows."""
    suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    code_lines, comment_count = strip_comments(content, suffix)
    scan = _FileScan(lines=len([line for line in content.splitlines() if line.strip()]),
                     comment_lines=comment_count)

    for index, line in enumerate(code_lines, start=1):
        stripped = line.strip()
        if len(stripped) >= _MIN_DUP_LINE_LENGTH:
            scan.normalised.append((index, re.sub(r"\s+", " ", stripped)))

    if suffix in _INDENT_EXTENSIONS:
        scan.functions = _indent_functions(code_lines)
    elif suffix in _BRACE_EXTENSIONS:
        scan.functions = _brace_functions(code_lines)
    return scan


def strip_comments(content: str, suffix: str) -> tuple[list[str], int]:
    """Blank out comments and string contents, and count comment lines.

    Strings are blanked as well as comments because a brace or keyword inside a
    string literal must not affect nesting depth or duplication hashing.
    """
    hash_comments = suffix in {".py", ".rb", ".sh", ".bash", ".yml", ".yaml", ".ex", ".exs", ".r", ".pl"}
    output: list[str] = []
    comment_lines = 0
    in_block = False
    in_docstring: str | None = None

    for raw in content.splitlines():
        line = raw
        result: list[str] = []
        index = 0
        had_comment = False
        had_code = False
        in_string: str | None = None

        while index < len(line):
            char = line[index]
            pair = line[index : index + 2]

            if in_block:
                if pair == "*/":
                    in_block = False
                    index += 2
                    continue
                had_comment = True
                index += 1
                continue

            if in_docstring is not None:
                if line[index : index + 3] == in_docstring:
                    in_docstring = None
                    index += 3
                    continue
                had_comment = True
                index += 1
                continue

            if in_string is not None:
                if char == "\\":
                    index += 2
                    continue
                if char == in_string:
                    in_string = None
                result.append(" ")
                index += 1
                continue

            if hash_comments and line[index : index + 3] in ('"""', "'''"):
                in_docstring = line[index : index + 3]
                had_comment = True
                index += 3
                continue
            if pair == "/*" and not hash_comments:
                in_block = True
                had_comment = True
                index += 2
                continue
            if pair == "//" and not hash_comments:
                had_comment = True
                break
            if char == "#" and hash_comments:
                had_comment = True
                break
            if char in "\"'`":
                in_string = char
                result.append(char)
                index += 1
                continue

            result.append(char)
            if not char.isspace():
                had_code = True
            index += 1

        if had_comment and not had_code:
            comment_lines += 1
        elif had_comment and had_code:
            comment_lines += 1  # a trailing comment still carries explanation
        output.append("".join(result))

    return output, comment_lines


def _brace_functions(lines: list[str]) -> list[tuple[str, int, int]]:
    """Find functions in a brace language and measure their length and depth."""
    functions: list[tuple[str, int, int]] = []
    index = 0
    total = len(lines)

    while index < total:
        line = lines[index]
        if not _looks_like_function(line):
            index += 1
            continue

        # Find the opening brace, which may be on a following line.
        open_index = index
        while open_index < min(index + 3, total) and "{" not in lines[open_index]:
            open_index += 1
        if open_index >= total or "{" not in lines[open_index]:
            index += 1
            continue

        depth = 0
        max_depth = 0
        end = open_index
        started = False
        for cursor in range(open_index, total):
            for char in lines[cursor]:
                if char == "{":
                    depth += 1
                    started = True
                    max_depth = max(max_depth, depth)
                elif char == "}":
                    depth -= 1
            end = cursor
            if started and depth <= 0:
                break
        length = end - index + 1
        if 0 < length <= 2000:
            functions.append((_function_name(line), length, max(1, max_depth)))
        index = max(end + 1, index + 1)

    return functions


def _indent_functions(lines: list[str]) -> list[tuple[str, int, int]]:
    """Find functions in an indentation-delimited language."""
    functions: list[tuple[str, int, int]] = []
    total = len(lines)
    for index, line in enumerate(lines):
        if not re.match(r"^\s*(?:async\s+)?(?:def|fn)\s+\w+", line) and not re.match(
            r"^\s*def\s+\w+", line
        ):
            continue
        base_indent = len(line) - len(line.lstrip())
        end = index
        max_indent = base_indent
        for cursor in range(index + 1, total):
            candidate = lines[cursor]
            if not candidate.strip():
                continue
            indent = len(candidate) - len(candidate.lstrip())
            if indent <= base_indent:
                break
            max_indent = max(max_indent, indent)
            end = cursor
        length = end - index + 1
        # Four spaces per level is the overwhelming convention; two-space code
        # will read as shallower, which is a known and documented imprecision.
        depth = max(1, (max_indent - base_indent) // 4)
        functions.append((_function_name(line), length, depth))
    return functions


def _looks_like_function(line: str) -> bool:
    stripped = line.strip()
    if not stripped or stripped.startswith(("if", "for", "while", "switch", "catch", "else",
                                            "return", "using", "import", "package", "namespace")):
        return False
    if stripped.endswith(";"):
        return False
    return any(pattern.match(line) for pattern in _FUNCTION_PATTERNS)


def _function_name(line: str) -> str:
    match = re.search(r"(\w+)\s*\(", line)
    if match:
        return match.group(1)
    match = re.search(r"(?:const|let|var)\s+(\w+)", line)
    return match.group(1) if match else "anonymous"


def find_ai_artifacts(repo_path: Path, ref: str, patterns: tuple[tuple[str, str], ...]) -> list[str]:
    """Locate AI tool configuration files present on the default branch.

    These matter because, unlike a commit trailer, they cannot be switched off
    without deleting them — so a repository with a `CLAUDE.md` and a zero
    trace-rate is evidence that traces are being suppressed, not that the tool
    is unused.
    """
    tree = set(list_tree(repo_path, ref))
    if not tree:
        return []
    found: list[str] = []
    for _tool, pattern in patterns:
        if pattern in tree:
            found.append(pattern)
            continue
        # Directory-style entries such as `.cursor/rules` may hold files beneath them.
        prefix = pattern.rstrip("/") + "/"
        matches = [path for path in tree if path.startswith(prefix)]
        if matches:
            found.append(pattern)
    return sorted(set(found))
