"""Rebrand the gettext catalogues: Horilla -> Canopi in msgid/msgstr text.

Applies the same rewrite rules used on the source strings, so every renamed msgid
matches its new source string and keeps its existing translation. It works entry by
entry and leaves comments, references and the header alone. It then drops any entry
whose msgid now duplicates an earlier one ("Horilla", "Horilla HR" and "Horilla HRMS"
all become "Canopi"), because msgfmt rejects duplicates.

We do not run `makemessages`: the upstream catalogues are far behind the code, and
regenerating them adds ~31k unrelated lines per locale (research note in tasks.md
T027).

Run from the repo root:
    python3 specs/001-ui-style/tools/rebrand_po.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

# Order matters: specific phrases before the generic word rule. These mirror the
# template/source rewrites done for US1.
RULES = [
    (
        r"Please sign up to access the Horilla HRMS\.",
        "Please sign up to access Canopi.",
    ),
    (r"initialize the Horilla HRMS database", "initialize the Canopi database"),
    (r"\bHorilla HR version\b", "Canopi version"),
    (r"Horilla Hr Apps\. eg Dashboard", "Canopi apps, e.g. Dashboard"),
    (r"adam\.luis@horilla\.com", "adam.luis@example.com"),
    (r"\bHorilla HRMS\b", "Canopi"),
    (r"\bHorilla HRM\b", "Canopi"),
    (r"\bHorilla HR\b", "Canopi"),
    (r"\bHorilla\b", "Canopi"),
    # Translations that transliterated or misspelt the old name.
    (r"霍里拉机器人", "Canopi 机器人"),
    (r"霍里拉", "Canopi"),
    (r"الهوريلا", "Canopi"),
    (r"هوريلا", "Canopi"),
    (r"\bHorila\b", "Canopi"),
]
HEADER_FIELD = re.compile(r'^"[A-Za-z-]+: ')


def rewrite(line: str) -> str:
    for pattern, repl in RULES:
        line = re.sub(pattern, repl, line)
    return line


def msgid_of(block_lines):
    """The (msgctxt, msgid) text of an entry, joined across continuation lines."""
    key, ctxt, mid = None, [], []
    for line in block_lines:
        s = line.lstrip("#~ ").rstrip("\n")
        if s.startswith("msgctxt "):
            key = ctxt
            s = s[len("msgctxt ") :]
        elif s.startswith("msgid "):
            key = mid
            s = s[len("msgid ") :]
        elif s.startswith(("msgstr", "msgid_plural")):
            key = None
            continue
        if key is not None and s.startswith('"'):
            key.append(s[1:-1])
    return ("".join(ctxt), "".join(mid))


def process(path: Path):
    text = path.read_text(encoding="utf-8")
    blocks = re.split(r"\n\n+", text.rstrip("\n"))
    seen, out = set(), []
    changed = dropped = 0
    for i, block in enumerate(blocks):
        lines = block.split("\n")
        if i == 0 and msgid_of(lines)[1] == "":
            out.append(block)  # header entry: keep as is
            continue
        new_lines = []
        for line in lines:
            body = line.lstrip("#~ ")
            is_text = body.startswith(("msgid", "msgstr", "msgctxt", '"'))
            if is_text and not line.startswith("#:") and not HEADER_FIELD.match(body):
                new = rewrite(line)
                changed += new != line
                line = new
            new_lines.append(line)
        key = msgid_of(new_lines)
        if key[1] and key in seen:
            dropped += 1
            continue
        seen.add(key)
        out.append("\n".join(new_lines))
    path.write_text("\n\n".join(out) + "\n", encoding="utf-8")
    return changed, dropped


def main():
    files = sorted((ROOT / "horilla" / "locale").glob("*/LC_MESSAGES/*.po"))
    if not files:
        sys.exit("no catalogues found")
    for path in files:
        changed, dropped = process(path)
        print(
            f"{path.relative_to(ROOT)}: {changed} lines rewritten, {dropped} duplicates dropped"
        )


if __name__ == "__main__":
    main()
