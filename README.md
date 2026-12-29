# LimeFolio auditors

Which audit firm signs for each stock and fund. `feed.json` lists the symbols signed by Deloitte (`current`), PwC, EY and KPMG. The app reads that one file. It holds nothing about anyone's portfolio.

| Market | Source |
|---|---|
| US companies | PCAOB Form AP filings from the last 550 days |
| Tel Aviv | MAYA filings, on top of a checked starting list |
| London funds | Each umbrella company's signed annual report |

For London, the FCA's list of traded instruments gives every fund's ISIN and umbrella company, and OpenFIGI gives its symbols. `reports.py` then reads the audit opinion in the umbrella's annual report. It accepts an auditor only when exactly one firm signs and the report names that umbrella. Anything else stays blank, and so does an umbrella with no new report for 760 days.

A missing symbol means unknown, never cleared. London companies and US funds are not covered.

`update.py` runs on the 2nd of every month through GitHub Actions. If a source fails, its last good records stay. `data/umbrellas.json` has the auditor, year end and report link for each umbrella. `MULTI UNITS FRANCE` was read by hand, because its report's text can't be read by the script.

    pip install -r requirements.txt
    python -m unittest test_reports
    python update.py
