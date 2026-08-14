"""
Tests for the static structure scanner.

The scanner deliberately uses a character-level scan rather than a language
parser, and the risk that buys is a brace inside a string literal throwing off
every nesting and duplication number. These tests pin exactly that behaviour
across the languages actually present in the repositories being analysed — Java,
C#, TypeScript and Python.
"""

from __future__ import annotations

import pytest

from receipts.collect.structure import scan_source, strip_comments

JAVA = """\
package app;

// A service that does billing.
public class BillingService {

    /* Block comment
       spanning lines. */
    public int calculate(int a, int b) {
        if (a > 0) {
            for (int i = 0; i < b; i++) {
                if (i % 2 == 0) {
                    a += i;
                }
            }
        }
        return a;
    }

    private String label() {
        return "a } brace inside a string";
    }
}
"""

CSHARP = """\
namespace Api.Services;

public class OrderService
{
    // Trailing comment style
    public async Task<int> ProcessAsync(int id)
    {
        if (id > 0)
        {
            return await Task.FromResult(id);
        }
        return 0;
    }
}
"""

PYTHON = '''\
"""Module docstring."""


def compute(values):
    # a comment
    total = 0
    for v in values:
        if v > 0:
            total += v
    return total


async def fetch(url):
    return url
'''

TYPESCRIPT = """\
export function parse(input: string): number {
  // parse it
  if (!input) {
    return 0;
  }
  return Number(input);
}

export const format = (n: number): string => {
  return `value: ${n}`;
};
"""


def names(scan):
    return [f[0] for f in scan.functions]


def test_java_functions_are_found_with_lengths_and_depth():
    scan = scan_source(JAVA, "BillingService.java")
    assert "calculate" in names(scan)
    calculate = next(f for f in scan.functions if f[0] == "calculate")
    assert calculate[1] > 8, "function length looks too short"
    assert calculate[2] >= 4, f"nesting depth should reflect if/for/if, got {calculate[2]}"


def test_a_brace_inside_a_string_does_not_corrupt_the_scan():
    """The specific failure mode a naive brace counter has."""
    scan = scan_source(JAVA, "BillingService.java")
    assert "label" in names(scan)
    label = next(f for f in scan.functions if f[0] == "label")
    assert label[1] <= 4, f"the `}}` in the string literal broke the length: {label[1]}"


def test_csharp_async_methods_are_found():
    scan = scan_source(CSHARP, "OrderService.cs")
    assert "ProcessAsync" in names(scan)


def test_python_functions_use_indentation():
    scan = scan_source(PYTHON, "service.py")
    assert set(names(scan)) >= {"compute", "fetch"}
    compute = next(f for f in scan.functions if f[0] == "compute")
    assert compute[2] >= 2, "for/if nesting should register"


def test_typescript_functions_and_arrows_are_found():
    scan = scan_source(TYPESCRIPT, "parse.ts")
    assert "parse" in names(scan)
    assert "format" in names(scan)


def test_control_keywords_are_not_mistaken_for_functions():
    source = """\
public class A {
    void go() {
        if (x) { y(); }
        for (int i = 0; i < 3; i++) { z(); }
        while (a) { b(); }
        switch (c) { default: break; }
    }
}
"""
    scan = scan_source(source, "A.java")
    assert names(scan) == ["go"], f"picked up control flow as functions: {names(scan)}"


@pytest.mark.parametrize(
    "source,suffix,expected_min",
    [
        ("// one\n// two\nint x = 1;\n", ".java", 2),
        ("/* a\n b */\nint x = 1;\n", ".java", 2),
        ("# one\n# two\nx = 1\n", ".py", 2),
        ('"""doc\nstring"""\nx = 1\n', ".py", 2),
        ("int x = 1; // trailing\n", ".java", 1),
    ],
)
def test_comment_counting(source: str, suffix: str, expected_min: int):
    _, comments = strip_comments(source, suffix)
    assert comments >= expected_min


def test_string_contents_are_blanked_so_they_cannot_be_hashed_as_duplicates():
    code, _ = strip_comments('String a = "hello world this is text";\n', ".java")
    assert "hello world" not in code[0]
    assert "String a" in code[0]


def test_hash_is_not_treated_as_a_comment_in_brace_languages():
    """`#` starts a preprocessor directive in C#, not a comment."""
    code, comments = strip_comments("#region Setup\nint x = 1;\n", ".cs")
    assert comments == 0
    assert "region" in code[0]


def test_duplication_windows_skip_structural_noise():
    """Short lines like `}` must not be counted as duplicated code."""
    source = "public class A {\n}\n"
    scan = scan_source(source, "A.java")
    for _, code in scan.normalised:
        assert len(code) >= 14, f"short structural line entered the duplication index: {code!r}"


def test_unknown_language_yields_no_functions_but_still_counts_lines():
    scan = scan_source("some text\nmore text\n", "notes.txt")
    assert scan.functions == []
    assert scan.lines == 2


def test_empty_file_is_handled():
    scan = scan_source("", "Empty.java")
    assert scan.lines == 0
    assert scan.functions == []
