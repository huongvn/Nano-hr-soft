"""Replace Horilla coral literals with the Canopi value of the same role.

The mapping is horilla_theme.brand.LEGACY_TO_CANOPI (data-model.md, "Static colour
mapping"). Matching is case-insensitive, and the case style of each original literal
is kept.

It prints a per-file count and lists rgb()/hsl() coral occurrences for manual review
without changing them. It refuses theme data and migrations.

Usage (repo root):
    python3 specs/001-ui-style/tools/remap_colours.py FILE [FILE ...]
    python3 specs/001-ui-style/tools/remap_colours.py --dry-run FILE [FILE ...]
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REFUSED = ("horilla_theme/models.py", "horilla_theme/brand.py")


def load_mapping():
    tree = ast.parse((ROOT / "horilla_theme/brand.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "LEGACY_TO_CANOPI" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise SystemExit("LEGACY_TO_CANOPI not found")


MAPPING = load_mapping()
HEX = re.compile(
    "(" + "|".join(re.escape(k) for k in MAPPING) + r")(?![0-9a-fA-F])", re.I
)
# Function-form coral (rgb/hsl), mapped to the same roles as the hex table:
# rgb(229,79,56) == #e54f38 -> #4661dd (70,97,221); hsl(8,77%,56%) is the same coral;
# the darker hsl variants are hover/pressed shades -> primary 700 / 800.
FUNC_RULES = [
    (
        re.compile(r"(rgba?\(\s*)229(\s*,\s*)79(\s*,\s*)56", re.I),
        r"\g<1>70\g<2>97\g<3>221",
    ),
    (
        re.compile(r"(hsla?\(\s*)8(\s*,\s*)77%(\s*,\s*)56%", re.I),
        r"\g<1>229\g<2>69%\g<3>57%",
    ),
    (
        re.compile(r"(hsla?\(\s*)8(\s*,\s*)77%(\s*,\s*)48%", re.I),
        r"\g<1>229\g<2>53%\g<3>48%",
    ),
    (
        re.compile(r"(hsla?\(\s*)8(\s*,\s*)61%(\s*,\s*)50%", re.I),
        r"\g<1>229\g<2>53%\g<3>48%",
    ),
    (
        re.compile(r"(hsla?\(\s*)8(\s*,\s*)61%(\s*,\s*)45%", re.I),
        r"\g<1>229\g<2>54%\g<3>39%",
    ),
]
REVIEW = re.compile(r"rgba?\(\s*229\s*,\s*79\s*,\s*56|hsla?\(\s*8(\.\d+)?\s*,", re.I)


def replace(match):
    old = match.group(0)
    new = MAPPING[old.lower()]
    return new.upper() if old[1:].isupper() else new


def main(argv):
    dry = "--dry-run" in argv
    files = [a for a in argv if a != "--dry-run"]
    total = 0
    for name in files:
        path = (ROOT / name).resolve()
        rel = path.relative_to(ROOT).as_posix()
        if rel in REFUSED or "/migrations/" in f"/{rel}":
            print(f"REFUSED {rel}")
            continue
        text = path.read_text(encoding="utf-8")
        new, count = HEX.subn(replace, text)
        for pattern, repl in FUNC_RULES:
            new, n = pattern.subn(repl, new)
            count += n
        for m in REVIEW.finditer(new):
            line = new.count("\n", 0, m.start()) + 1
            print(f"  REVIEW {rel}:{line}: {m.group(0)}")
        if count:
            total += count
            print(f"{count:5d}  {rel}")
            if not dry:
                path.write_text(new, encoding="utf-8")
    print(f"{total} literals {'would be ' if dry else ''}replaced")


if __name__ == "__main__":
    main(sys.argv[1:])
