"""Copies the feed and the London auditors into the app, for a first launch without internet.
Run python bundle.py /path/to/OpenBellNative after update.py."""
import json, shutil, sys
from pathlib import Path
import update

assets = Path(sys.argv[1]) / "Resources/Assets.xcassets"
shutil.copy(update.FEED, assets / "FirmWarnings.dataset/warnings.json")
path = assets / "ProfileSigners.dataset/data.json"
rows = {k: v for k, v in json.loads(path.read_text()).items() if not k.endswith("-L")}
london = update.london_auditors(update.load("london.json"), update.load("umbrellas.json"))
# The app looks symbols up with a dash: VUAA.L is VUAA-L.
rows |= {k.replace(".", "-"): {"name": firm, "brand": firm, "day": end} for k, (firm, end, _) in london.items()}
path.write_text(json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
print(len(london), "London symbols")
