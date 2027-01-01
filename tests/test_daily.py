import os
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date,timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from avito_manager.daily import daily_snapshot,main
from avito_manager.history import compare_weekly,render_mobile
from avito_manager.analytics import collect_report

END=date(2026,12,31)
class Fake:
    def __init__(self, account=42, ids=(1,), skip=False, views=10):
        self.account,self.ids,self.skip,self.views=account,ids,skip,views
        self.calls=0
    def profile(self):
        self.calls+=1
        return {"id":self.account}
    def listings(self,**kwargs):
        return {"resources":[{"id":i,"title":"<script>alert(1)</script>","status":"active"} for i in self.ids]}
    def statistics(self,ids,start,end):
        days=[start+timedelta(days=n) for n in range((end-start).days+1)]
        if self.skip:
            days=days[1:]
        return {"result":{"items":[{"itemId":i,"stats":[{"date":str(d),"uniqViews":self.views,"uniqContacts":2,"uniqFavorites":0} for d in days]} for i in ids]}}

class DailyTests(unittest.TestCase):
    def test_partial_snapshot_mobile_history_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"history"
            action,r=daily_snapshot(root,Fake(skip=True),END)
            self.assertEqual(action,"saved")
            self.assertEqual(r["totals"]["observed_window"]["views"],60)
            self.assertIsNone(r["totals"]["views"])
            folder=root/str(END)
            for path in [root,folder,folder/"report.json",folder/"report.md",folder/"report.html",root/"index.html"]:
                self.assertEqual(path.stat().st_mode & 0o077,0)
            html=(folder/"report.html").read_text()
            self.assertIn("60 (6/7)",html)
            self.assertIn("&lt;script&gt;",html)
            self.assertNotIn("<script>",html)
            self.assertIn("2026-12-31/report.html",(root/"index.html").read_text())
    def test_same_day_is_idempotent_and_recovers_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            daily_snapshot(root,Fake(),END)
            path=root/str(END)/"report.json"
            original=path.read_bytes()
            (root/"index.html").unlink()
            f=Fake(views=999)
            self.assertEqual(daily_snapshot(root,f,END)[0],"already_saved")
            self.assertEqual(f.calls,0)
            self.assertEqual(path.read_bytes(),original)
            self.assertTrue((root/"index.html").exists())
    def test_weekly_comparison_correct_and_history_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            _,prev=daily_snapshot(root,Fake(views=10),END)
            _,now=daily_snapshot(root,Fake(views=15),END+timedelta(days=7))
            self.assertEqual(compare_weekly(now,prev),{"views":35,"contacts":0,"favorites":0})
            self.assertIn("Изменение к предыдущим 7 дням",(root/"index.html").read_text())
            self.assertTrue((root/str(END)/"report.json").is_file())
            self.assertIsNone(compare_weekly(now,{**prev,"date_to":str(END+timedelta(days=1))}))
    def test_comparison_refuses_changed_scope_and_unknown_metrics(self):
        prev=collect_report(Fake(),END-timedelta(days=6),END)
        later=END+timedelta(days=7)
        current=collect_report(Fake(ids=(2,)),later-timedelta(days=6),later)
        self.assertIsNone(compare_weekly(current,prev))
        partial=collect_report(Fake(skip=True),later-timedelta(days=6),later)
        self.assertEqual(compare_weekly(partial,prev),{"views":None,"contacts":None,"favorites":None})
    def test_refuse_account_mixing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            daily_snapshot(root,Fake(),END)
            with self.assertRaises(ValueError):
                daily_snapshot(root,Fake(account=77),END+timedelta(days=1))
            self.assertFalse((root/str(END+timedelta(days=1))).exists())
    def test_public_or_symlink_root_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"public"
            root.mkdir(mode=0o755)
            with self.assertRaises(ValueError):
                daily_snapshot(root,Fake(),END)
            link=Path(tmp)/"link"
            link.symlink_to(root,target_is_directory=True)
            with self.assertRaises(ValueError):
                daily_snapshot(link,Fake(),END)
    def test_failed_render_leaves_no_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch("avito_manager.daily.render_mobile",side_effect=RuntimeError("secret")), self.assertRaises(RuntimeError):
                daily_snapshot(root,Fake(),END)
            self.assertFalse((root/str(END)).exists())
            self.assertFalse(any(p.name.startswith(".snapshot-") for p in root.iterdir()))
    @patch.dict(os.environ,{"GITHUB_ACTIONS":"true","AVITO_CLIENT_ID":"fake","AVITO_CLIENT_SECRET":"fake"})
    @patch("avito_manager.daily.daily_snapshot")
    def test_ci_export_blocked(self,snapshot):
        with redirect_stdout(out:=StringIO()):
            self.assertEqual(main(["--live"]),2)
        snapshot.assert_not_called()
        self.assertEqual(json.loads(out.getvalue()),{"daily":"private_export_disabled_in_ci"})
    def test_lock_prevents_overlapping_runs(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            fd=os.open(root/".daily.lock",os.O_CREAT|os.O_RDWR,0o600)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                with self.assertRaises(BlockingIOError):
                    daily_snapshot(root,Fake(),END)
            finally:
                os.close(fd)
