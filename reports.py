"""Who signed a fund's annual report, read from the audit opinion itself."""
import re
from datetime import date

NETWORKS = {
    "Deloitte": r"deloitte", "KPMG": r"kpmg", "PwC": r"pricewaterhouse\s*coopers|\bpwc\b",
    "EY": r"ernst\s*(?:&|and)\s*young", "Grant Thornton": r"grant thornton", "BDO": r"\bbdo\b",
    "Forvis Mazars": r"mazars", "RSM": r"\brsm\b",
}
TITLE = (r"chartered accountants|statutory audit(?:ors?|\s+firm)|registered auditors|cabinet de r[ée]vision agr[ée][ée]"
         r"|for and on behalf of|opinions? we have formed|r[ée]viseurs? d.entreprises agr[ée][ée]")
HEADING = (r"independent auditor.{0,3}s.{0,3} report|report of the r[ée]viseur|audit report|report on the audit"
           r"|statutory auditor.{0,3}s.{0,3} report")
MONTHS = "january february march april may june july august september october november december".split()
DAY = (r"(?:(\d{1,2})(?:st|nd|rd|th)?\s+(%s),?\s+(20\d\d)|(%s)\s+(\d{1,2}),?\s+(20\d\d)|(\d\d)/(\d\d)/(20\d\d|\d\d)\b)"
       % ("|".join(MONTHS), "|".join(MONTHS)))


def pages(body):
    import pymupdf
    with pymupdf.open(stream=body, filetype="pdf") as doc:
        return [" ".join(page.get_text().split()) for page in doc]


def plain(text):
    text = re.sub(r"public limited company", "PLC", text, flags=re.I).upper()
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", text).split())


def year_end(text, words=r"ended|ending|\bto"):
    """The latest year end the text names, never a future day."""
    found = []
    for m in re.finditer(r"(?:%s)\s*:?\s+" % words + DAY, text, re.I):
        g = m.groups()[-9:]
        try:
            if g[0]: day = date(int(g[2]), MONTHS.index(g[1].lower()) + 1, int(g[0]))
            elif g[3]: day = date(int(g[5]), MONTHS.index(g[3].lower()) + 1, int(g[4]))
            else: day = date(int(g[8]) + (2000 if len(g[8]) == 2 else 0), int(g[7]), int(g[6]))
        except ValueError:
            continue
        if day <= date.today(): found.append(day)
    return max(found).isoformat() if found else None


def names(text, umbrella):
    """Invesco Markets plc is not Invesco Markets II plc. A plc may since have become an ICAV."""
    base = re.sub(r" (?:PLC|ICAV)$", "", plain(umbrella))
    ending = r" (?:PLC|ICAV)\b" if base != plain(umbrella) else r"(?! (?:II|III|IV|V|VI|VII|IE)\b)"
    return bool(re.search(r"\b" + re.escape(base) + ending, plain(text)))


def signer(text, umbrella):
    """(auditor, year end), or None unless one firm signs and the report is this umbrella's."""
    for i, page in enumerate(text):
        low = page.lower()
        if not (re.search(HEADING, low) and "opinion" in low
                and re.search(r"we have audited|our opinion|in our opinion", low)):
            continue
        firms = set()
        for later in text[i:i + 14]:
            for firm, pattern in NETWORKS.items():
                for m in re.finditer(pattern, later, re.I):
                    if re.search(TITLE, later[max(0, m.start() - 130):m.end() + 130], re.I): firms.add(firm)
        if not firms: continue
        opinion, cover = " ".join(text[i:i + 3]), " ".join(text[:4])
        if len(firms) != 1 or not names(cover + " " + opinion, umbrella): return None
        end = (max(filter(None, [year_end(opinion), year_end(cover)]), default=None)
               or year_end(opinion, r"as at|as of|\bat"))
        return (firms.pop(), end) if end else None
    return None
