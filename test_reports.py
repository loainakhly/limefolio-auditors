import unittest
from unittest import mock
import london, reports, update

OPINION = ("Independent auditor's report to the members of {0} Report on the audit of the financial statements "
           "Opinion We have audited the financial statements of {0} for the year ended 31 December 2025")
SIGNED = "Jane Doe for and on behalf of {0} Chartered Accountants, Statutory Audit Firm Dublin 1"


class Reports(unittest.TestCase):
    def read(self, name, firm, umbrella):
        return reports.signer([f"{name} Annual Report", "Contents", OPINION.format(name), SIGNED.format(firm)], umbrella)

    def test_signer(self):
        self.assertEqual(self.read("Vanguard Funds plc", "KPMG", "VANGUARD FUNDS PLC"), ("KPMG", "2025-12-31"))
        self.assertEqual(self.read("First Trust Global Funds plc", "PricewaterhouseCoopers", "FIRST TRUST GLOBAL FUNDS ICAV")[0], "PwC")

    def test_wrong_company(self):
        self.assertIsNone(self.read("Invesco Markets II plc", "KPMG", "INVESCO MARKETS PLC"))
        self.assertIsNone(self.read("Xtrackers II", "KPMG", "XTRACKERS"))
        self.assertIsNone(self.read("Xtrackers (IE) plc", "KPMG", "XTRACKERS"))

    def test_two_signers_or_none(self):
        self.assertIsNone(self.read("HSBC ETFs plc", "KPMG Chartered Accountants and Deloitte", "HSBC ETFS PLC"))
        self.assertIsNone(self.read("HSBC ETFs plc", "Smith & Co", "HSBC ETFS PLC"))

    def test_mention_is_not_a_signature(self):
        text = ["HSBC ETFs plc", "KPMG resigned as auditor", OPINION.format("HSBC ETFs plc"), SIGNED.format("PricewaterhouseCoopers")]
        self.assertEqual(reports.signer(text, "HSBC ETFS PLC")[0], "PwC")

    def test_umbrella(self):
        for name, want in {"VANGUARD FUNDS PLC VANGUARD S&P 500 UCITS ETF": "VANGUARD FUNDS PLC",
                           "XTRACKERS II X USD TREASURIES": "XTRACKERS II", "XTRACKERS X MSCI JAPAN": "XTRACKERS",
                           "UBS (LUX) FUND SOLUTIONS UBS MSCI WORLD": "UBS (LUX) FUND SOLUTIONS",
                           "MULTI UNITS FRANCE LYXOR FTSE MIB": "MULTI UNITS FRANCE"}.items():
            self.assertEqual(london.umbrella(name), want)

    def test_network(self):
        for firm, names in {"Deloitte": ["Deloitte Ireland LLP", "Deloitte & Touche LLP"], "KPMG": ["Somekh Chaikin", "KPMG LLP"],
                            "PwC": ["Kesselman & Kesselman C.P.A.s", "PricewaterhouseCoopers LLP"],
                            "EY": ["Kost Forer Gabbay & Kasierer", "Ernst & Young LLP"], None: ["BDO", "Unverified", "Grant Thornton"]}.items():
            for name in names: self.assertEqual(update.network(name), firm, name)

    def test_disagreeing_symbol_stays_blank(self):
        funds = {i: {"umbrella": u, "symbols": ["AAA", i]} for i, u in (("X", "ONE"), ("Y", "TWO"))}
        day = update.date.today().isoformat()
        rows = {"ONE": dict(auditor="KPMG", end=day, source=""), "TWO": dict(auditor="PwC", end=day, source="")}
        self.assertEqual(set(update.london_auditors(funds, rows)), {"X.L", "Y.L"})


if __name__ == "__main__": unittest.main()
