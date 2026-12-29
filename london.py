"""Funds traded in London: the FCA's own list, their symbols, and the umbrella each belongs to."""
import io, json, re, time, zipfile
import xml.etree.ElementTree as ET
from datetime import date, timedelta
import requests

FIRDS = "https://api.data.fca.org.uk/fca_data_firds_files"
FIGI = "https://api.openfigi.com/v3/mapping"


def umbrella(name):
    name = re.sub(r"\s+", " ", name.upper()).replace("PUBLIC LIMITED COMPANY", "PLC")
    m = re.match(r"(.{3,60}?\b(?:PLC|ICAV|N\.V\.|FUND SOLUTIONS|SOLUTIONS|SICAV|LUXEMBOURG|FRANCE|FUND|EASY))(?=\s|$)", name)
    if m: return m[1]
    return next((p for p in ("XTRACKERS II", "XTRACKERS", "OSSIAM LUX", "IMGP") if name.startswith(p + " ")), None)


def funds():
    """ISIN: name, for every fund the FCA lists on the London Stock Exchange."""
    today = date.today()
    query = f"((file_type:FULINS) AND (publication_date:[{today - timedelta(days=14)} TO {today}]))"
    r = requests.get(FIRDS, params={"q": query, "from": 0, "size": 100}, timeout=(5, 40))
    r.raise_for_status()
    files = [h["_source"] for h in r.json()["hits"]["hits"] if h["_source"]["file_name"].startswith("FULINS_C_")]
    newest = max(f["file_name"].split("_")[2] for f in files)
    out = {}
    for f in files:
        if f["file_name"].split("_")[2] != newest: continue
        body = requests.get(f["download_link"], timeout=(5, 90))
        body.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(body.content)) as z:
            for name in z.namelist():
                for _, e in ET.iterparse(z.open(name)):
                    if not e.tag.endswith("}RefData"): continue
                    part = {c.tag.split("}")[1]: {x.tag.split("}")[1]: x.text for x in c} for c in e}
                    about = part["FinInstrmGnlAttrbts"]
                    if part["TradgVnRltdAttrbts"]["Id"] == "XLON" and about["ClssfctnTp"].startswith("CE"):
                        out[about["Id"]] = about["FullNm"]
                    e.clear()
    if len(out) < 1500: raise ValueError("London list too short")
    return out


def symbols(isins, deadline):
    """ISIN: its London symbols. The free service takes ten a call, 25 calls a minute."""
    out, isins = {}, list(isins)
    for i in range(0, len(isins), 10):
        batch = isins[i:i + 10]
        while time.monotonic() < deadline:
            r = requests.post(FIGI, json=[{"idType": "ID_ISIN", "idValue": k, "exchCode": "LN"} for k in batch], timeout=30)
            if r.status_code != 429: break
            time.sleep(10)
        else: break
        r.raise_for_status()
        for k, row in zip(batch, r.json()):
            out[k] = sorted({x["ticker"].replace("/", "-") for x in row.get("data", [])})
        time.sleep(2.5)
    return out
