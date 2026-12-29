"""Download the real regulation text, cut it into pieces, embed it, save it in Firestore.

Run from the project folder:   python -m scripts.load_regulations
See the text first, no cloud:  python -m scripts.load_regulations --dry-run
Use a file you downloaded:     python -m scripts.load_regulations --file ECFR-title20.xml
Use the small demo summaries:  python -m scripts.load_regulations --sample
"""
import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import Request, urlopen

# The sections of 20 CFR Part 404 that matter for the five-step test.
SECTIONS = """404.1505 404.1509 404.1512 404.1513 404.1520 404.1520b 404.1520c 404.1521 404.1522
404.1525 404.1526 404.1529 404.1545 404.1560 404.1563 404.1564 404.1565 404.1566 404.1567
404.1568 404.1571 404.1572 404.1573 404.1574""".split()
PIECE_SIZE = 1500  # characters

ECFR = "https://www.ecfr.gov/api/versioner/v1"
GOVINFO = "https://www.govinfo.gov/bulkdata/ECFR/title-20/ECFR-title20.xml"


def download(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "hearing-assistant-demo", "Accept": "*/*"})
    with urlopen(request, timeout=180) as reply:
        return reply.read()


def get_xml() -> tuple[bytes, str]:
    """Try the eCFR website first. If it refuses, use the government's bulk file."""
    try:
        titles = json.loads(download(f"{ECFR}/titles.json"))["titles"]
        date = next(t["up_to_date_as_of"] for t in titles if t["number"] == 20)
        return download(f"{ECFR}/full/{date}/title-20.xml?part=404"), f"eCFR as of {date}"
    except Exception as error:
        print(f"eCFR did not answer ({error}). Trying govinfo.gov, this file is bigger...")
        return download(GOVINFO), "govinfo eCFR bulk file"


def clean(element) -> str:
    return " ".join("".join(element.itertext()).split())


def cut_into_pieces(xml: bytes, version: str) -> list[dict]:
    pieces = []
    for section in ET.fromstring(xml).iter("DIV8"):
        number = re.sub(r"[§\s]", "", section.get("N", ""))
        if number not in SECTIONS:
            continue
        title = f"20 CFR {number}: " + re.sub(r"^§\s*[\d.a-z]+\s*", "", clean(section.find("HEAD")))
        groups, current = [], ""
        for paragraph in (clean(p) for p in section.iter("P")):
            if current and len(current) + len(paragraph) > PIECE_SIZE:
                groups.append(current)
                current = ""
            current = f"{current}\n{paragraph}".strip()
        if current:
            groups.append(current)
        for i, text in enumerate(groups, start=1):
            pieces.append({"id": f"{number}-{i:02d}", "title": title, "text": text,
                           "source": f"https://www.ecfr.gov/current/title-20/section-{number}",
                           "version": version})
    return pieces


def main():
    options = argparse.ArgumentParser()
    options.add_argument("--file")
    options.add_argument("--sample", action="store_true")
    options.add_argument("--dry-run", action="store_true")
    args = options.parse_args()

    if args.sample:
        pieces = json.loads(Path("data/regulations_sample.json").read_text("utf-8"))
    else:
        xml, version = (Path(args.file).read_bytes(), args.file) if args.file else get_xml()
        pieces = cut_into_pieces(xml, version)
        missing = set(SECTIONS) - {p["id"].rsplit("-", 1)[0] for p in pieces}
        if missing:
            print("WARNING, sections not found:", ", ".join(sorted(missing)))
    if not pieces:
        raise SystemExit("No regulation text was found, so nothing was changed.")
    print(f"{len(pieces)} pieces ready. First one:\n{pieces[0]['title']}\n{pieces[0]['text'][:300]}\n")
    if args.dry_run:
        return

    from app.ai import GeminiAI
    from app.store import FirestoreStore
    ai = GeminiAI()
    for i, piece in enumerate(pieces, start=1):
        piece["embedding"] = ai.embed(piece["title"] + "\n" + piece["text"], is_question=False)
        print(f"embedded {i}/{len(pieces)}", end="\r")
    FirestoreStore().replace_regulations(pieces)
    print(f"\nSaved {len(pieces)} pieces in Firestore.")


if __name__ == "__main__":
    main()
