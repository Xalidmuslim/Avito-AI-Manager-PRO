import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from avito_manager.audit import main, save_report, render_report, report_status

SAMPLE={"schema_version":1,"account_id":42,"generated_at":"2027-01-01T10:00:00+00:00","scope":"currently_active_listings","date_from":"2026-12-30","date_to":"2026-12-31","metric_basis":"sum_of_daily_unique_counters_not_period_unique_users","coverage":{"listings":1,"complete_listings":1,"days":2},"totals":{"views":100,"contacts":5,"favorites":2,"contact_rate_percent":5.0},"categories":[],"daily":[],"ranking_by_contacts":[7],"listings":[{"id":7,"title":"PRIVATE TITLE | test\nline","category":"Design","views":100,"contacts":5,"favorites":2,"contact_rate_percent":5.0,"recommendations":["collect_more_data"],"covered_days":{"views":2,"contacts":2,"favorites":2}}]}

class AuditTests(unittest.TestCase):
    def test_report_contains_metrics_and_coverage(self):
        md=render_report(SAMPLE)
        self.assertIn("PRIVATE TITLE",md)
        self.assertIn("100",md)
        self.assertIn("5.00%",md)
        self.assertIn("1/1",md)
    def test_history_snapshots_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=save_report(SAMPLE,Path(tmp))
            b=save_report(SAMPLE,Path(tmp))
            self.assertNotEqual(a,b)
            self.assertTrue((a/"report.json").is_file())
            self.assertTrue((b/"report.md").is_file())
            self.assertEqual((a/"report.json").stat().st_mode & 0o777,0o600)
    def test_refuse_world_readable_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.chmod(tmp,0o755)
            with self.assertRaises(ValueError):
                save_report(SAMPLE,Path(tmp))
    @patch("avito_manager.audit.collect_report",return_value=SAMPLE)
    @patch.dict(os.environ,{"AVITO_CLIENT_ID":"fake","AVITO_CLIENT_SECRET":"fake","GITHUB_ACTIONS":"true"})
    def test_ci_status_only_never_prints_metrics(self, collect):
        out=StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["--live","--status-only"]),0)
        self.assertEqual(out.getvalue().strip(),'{"analytics": "complete"}')
    @patch("avito_manager.audit.collect_report")
    @patch.dict(os.environ,{"GITHUB_ACTIONS":"true"})
    def test_ci_refuses_report_export(self, collect):
        out=StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["--live"]),2)
        collect.assert_not_called()
        self.assertIn("report_export_disabled_in_ci",out.getvalue())
    def test_partial_status(self):
        sample={**SAMPLE,"coverage":{"listings":2,"complete_listings":1,"days":2}}
        self.assertEqual(report_status(sample),"partial")

    @patch.dict(os.environ,{"AVITO_CLIENT_ID":"fake","AVITO_CLIENT_SECRET":"fake","GITHUB_ACTIONS":"true"})
    def test_partial_ci_only_fixed_reason_labels(self):
        import json
        sample={**SAMPLE,"coverage":{"listings":1,"complete_listings":0,"days":2},
                "listings":[{**SAMPLE["listings"][0],
                             "coverage_reasons":["statistics_counters_missing","PRIVATE PAYLOAD","statistics_days_missing"]}]}
        with patch("avito_manager.audit.collect_report",return_value=sample), redirect_stdout(out:=StringIO()):
            self.assertEqual(main(["--live","--status-only"]),1)
        self.assertEqual(json.loads(out.getvalue()),{"analytics":"partial","reasons":["statistics_days_missing","statistics_counters_missing"]})
        self.assertNotIn("PRIVATE",out.getvalue())
        self.assertNotIn("100",out.getvalue())

    def test_private_report_explains_coverage(self):
        sample={**SAMPLE,"coverage":{"listings":1,"complete_listings":0,"days":2},
                "listings":[{**SAMPLE["listings"][0],"coverage_reasons":["statistics_days_missing"],
                             "covered_days":{"views":1,"contacts":1,"favorites":0},"leading_day_gap":True}]}
        rendered=render_report(sample)
        self.assertIn("1/1/0 из 2",rendered)
        self.assertIn("Пропуск в начале периода",rendered)
        self.assertIn("не подтверждает",rendered)

    def test_partial_observed_report_and_safe_status(self):
        from datetime import date
        from avito_manager.audit import public_status
        from avito_manager.analytics import collect_report
        from test_analytics import Fake,item,rows,day
        r=collect_report(Fake([item(7,"PRIVATE NAME")],[rows(7,day("2026-12-30",123,5,0))]),
                         date(2026,12,30),date(2026,12,31))
        md=render_report(r)
        self.assertIn("Фактически полученные данные (не итог периода)",md)
        self.assertIn("123 (1/2)",md)
        self.assertIn("0 (1/2)",md)
        self.assertIn("4.07% (1/2)",md)
        self.assertIn("н/д (0/1)",md)
        self.assertEqual(public_status(r),{"analytics":"partial","reasons":["statistics_days_missing"],
                                          "report_availability":"observed_data"})
        no_data=collect_report(Fake([item(7)],[]),date(2026,12,30),date(2026,12,31))
        self.assertEqual(public_status(no_data)["report_availability"],"no_observations")
        self.assertNotIn("PRIVATE NAME",str(public_status(r)))
        self.assertNotIn("123",str(public_status(r)))
