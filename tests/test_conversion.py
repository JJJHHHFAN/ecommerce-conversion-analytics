import unittest
from pathlib import Path
import json

import duckdb
from streamlit.testing.v1 import AppTest
from src.conversion import analyze

ROOT = Path(__file__).resolve().parents[1]


class ConversionTest(unittest.TestCase):
    def test_order_ties_duplicates_and_censoring(self):
        with duckdb.connect() as db:
            db.execute("""
                CREATE TABLE events_clean AS
                SELECT visitorid,itemid,event,transactionid,
                       TIMESTAMP '2015-01-01' + hours * INTERVAL 1 HOUR AS event_time
                FROM (VALUES
                    (1,1,'view',NULL,0),(1,1,'addtocart',NULL,1),(1,1,'addtocart',NULL,2),
                    (1,1,'transaction',10,169),(1,2,'transaction',10,169),
                    (2,1,'view',NULL,0),(2,2,'addtocart',NULL,1),(2,1,'transaction',11,4),
                    (3,3,'view',NULL,0),(3,3,'addtocart',NULL,0),(3,3,'transaction',12,24),
                    (3,3,'transaction',13,25),(4,1,'addtocart',NULL,168)
                ) t(visitorid,itemid,event,transactionid,hours)
            """)
            result = analyze(db)
        self.assertEqual(result["funnel"]["buyers"], 1)
        self.assertEqual(result["basket"], dict(pairs=4, excluded=1, eligible=3, converted=2))
        self.assertEqual(result["recall"], dict(candidates=2, returned=1))
        self.assertEqual(result["timing"]["day"], 2)
        self.assertEqual(result["segments"][0], {"segment": "单笔购买", "visitors": 2})

    def test_totals(self):
        result = json.loads((ROOT / "reports/conversion.json").read_text())
        quality = json.loads((ROOT / "reports/data_quality.json").read_text())
        self.assertEqual(sum(x["visitors"] for x in result["segments"]), quality["visitors"])
        self.assertLessEqual(result["funnel"]["buyers"], quality["ordered_funnel"]["view_cart_to_purchase"])
        self.assertEqual(result["timing"]["buyers"], result["funnel"]["direct_or_cart"])

    def test_dashboard(self):
        app = AppTest.from_file(str(ROOT / "app/dashboard.py"), default_timeout=20).run()
        self.assertFalse(app.exception)
        app.slider[0].set_value(250)
        app.slider[1].set_value(0)
        app.radio[0].set_value("未购率").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[4].value, "0.0")
