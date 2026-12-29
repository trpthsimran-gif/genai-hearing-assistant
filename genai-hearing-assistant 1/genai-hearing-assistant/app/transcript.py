"""Turn raw transcript text into clean, numbered lines."""
import re

# Accepts "[00:01:20] JUDGE: text" and also "JUDGE: text".
LINE = re.compile(r"^(?:\[(?P<time>[\d:]+)\]\s*)?(?P<speaker>[A-Z][A-Z .'\-]{1,40}):\s*(?P<text>.+)$")

# Private details we hide BEFORE the text goes to the AI or the database.
PRIVATE = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN HIDDEN]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "[EMAIL HIDDEN]"),
    (re.compile(r"(?<!\d)(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\d)"), "[PHONE HIDDEN]"),
]


class BadTranscript(ValueError):
    """The file itself is wrong, so trying again will not help."""


def hide_private_details(text: str) -> str:
    for pattern, replacement in PRIVATE:
        text = pattern.sub(replacement, text)
    return text


def parse(raw: str) -> list[dict]:
    lines: list[dict] = []
    for row in hide_private_details(raw).splitlines():
        row = row.strip()
        if not row:
            continue
        match = LINE.match(row)
        if match:
            lines.append({"line": len(lines) + 1, "time": match["time"] or "",
                          "speaker": match["speaker"].strip(), "text": match["text"].strip()})
        elif lines:  # no speaker name: this row continues the previous person's words
            lines[-1]["text"] += " " + row
    if len(lines) < 2:
        raise BadTranscript("No lines like 'JUDGE: text' were found in this file.")
    return lines


def as_text(lines: list[dict]) -> str:
    return "\n".join(f"{x['line']}. {x['speaker']}: {x['text']}" for x in lines)
