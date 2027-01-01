import unittest
from datetime import date
from avito_manager.analytics import collect_report, list_active, summarize, AnalyticsError

D1,D2=date(2026,12,30),date(2026,12,31)
def item(i, title="Service", category="Design"):
    return {"id":i,"title":title,"status":"active","category":{"id":1,"name":category}}
def day(date, views=100, contacts=5, favorites=2):
    return {"date":date,"uniqViews":views,"uniqContacts":contacts,"uniqFavorites":favorites}
def rows(i, *days):
    return {"itemId":i,"stats":list(days)}
class Fake:
    def __init__(self, items, stats):
        self.items,self.stats=items,stats
        self.calls=[]
    def profile(self):return {"id":42}
    def listings(self,*,page,per_page,statuses):
        self.calls.append(("list",page))
        return {"resources":self.items[(page-1)*per_page:page*per_page]}
    def statistics(self, ids, start,end):
        self.calls.append(("stats",ids))
        return {"result":{"items":[r for r in self.stats if r["itemId"] in ids]}}

class AnalyticsTests(unittest.TestCase):
    def test_exact_pagination_and_batches(self):
        f=Fake([item(i) for i in range(1,202)], [])
        report=collect_report(f,D1,D2)
        self.assertEqual(len(report["listings"]),201)
        self.assertEqual([len(c[1]) for c in f.calls if c[0]=="stats"],[200,1])
        self.assertEqual([c[1] for c in f.calls if c[0]=="list"],[1,2,3,4,5])
    def test_full_period_and_contact_ratio(self):
        f=Fake([item(1)],[rows(1,day(str(D1)),day(str(D2),50,4,1))])
        r=collect_report(f,D1,D2)
        a=r["listings"][0]
        self.assertEqual(a["views"],150)
        self.assertEqual(a["contacts"],9)
        self.assertEqual(a["contact_rate_percent"],6.0)
        self.assertEqual(r["totals"]["views"],150)
    def test_missing_day_is_not_zero(self):
        f=Fake([item(1),item(2)],[rows(1,day(str(D1)))])
        r=collect_report(f,D1,D2)
        self.assertIsNone(r["listings"][0]["views"])
        self.assertEqual(r["listings"][0]["observed"]["views"],100)
        self.assertIsNone(r["totals"]["views"])
        self.assertEqual(r["coverage"]["complete_listings"],0)
    def test_duplicate_day_rejected(self):
        f=Fake([item(1)],[rows(1,day(str(D1)),day(str(D1)))])
        with self.assertRaises(AnalyticsError):
            collect_report(f,D1,D2)
    def test_zero_views_no_rate(self):
        f=Fake([item(1)],[rows(1,day(str(D1),0,0),day(str(D2),0,0))])
        a=collect_report(f,D1,D2)["listings"][0]
        self.assertEqual(a["views"],0)
        self.assertIsNone(a["contact_rate_percent"])
    def test_weak_signal_when_enough_views_no_contacts(self):
        f=Fake([item(1)],[rows(1,day(str(D1),50,0),day(str(D2),50,0))])
        a=collect_report(f,D1,D2)["listings"][0]
        self.assertIn("review_offer",a["recommendations"])
    def test_missing_counter_not_zero(self):
        d=day(str(D1))
        del d["uniqContacts"]
        r=collect_report(Fake([item(1)],[rows(1,d,day(str(D2)))]),D1,D2)
        self.assertIsNone(r["listings"][0]["contacts"])
        self.assertEqual(r["listings"][0]["views"],200)
    def test_duplicate_page_is_not_silently_discarded(self):
        class Repeated(Fake):
            def listings(self,**kwargs): return {"resources":[item(i) for i in range(1,51)]}
        with self.assertRaises(AnalyticsError):
            list_active(Repeated([],[]))
    def test_unexpected_id_rejected(self):
        class Wrong(Fake):
            def statistics(self,*args):return {"result":{"items":[rows(99,day(str(D1)))]}}
        with self.assertRaises(AnalyticsError):
            collect_report(Wrong([item(1)],[]),D1,D2)
    def test_empty_account_is_empty_not_error(self):
        r=collect_report(Fake([],[]),D1,D2)
        self.assertEqual(r["coverage"]["listings"],0)
        self.assertEqual(r["totals"]["views"],0)
        self.assertIsNone(r["totals"]["contact_rate_percent"])

    def test_diagnostics_distinguish_missing_item_days_and_counters(self):
        r=collect_report(Fake([item(1),item(2),item(3),item(4)],
            [rows(2),rows(3,day(str(D2),0,0,None)),
             rows(4,day(str(D1),0,0,0),day(str(D2),0,0,0))]),D1,D2)
        a,b,c,d=r["listings"]
        self.assertEqual(a["coverage_reasons"],["statistics_item_missing"])
        self.assertEqual(b["coverage_reasons"],["statistics_days_missing"])
        self.assertEqual(c["coverage_reasons"],["statistics_days_missing","statistics_counters_missing"])
        self.assertTrue(c["leading_day_gap"])
        self.assertIsNone(c["favorites"])
        self.assertIsNone(c["views"])
        self.assertEqual(d["coverage_reasons"],[])
        self.assertEqual(d["views"],0)
        self.assertEqual(r["coverage"]["complete_listings"],1)

    def test_missing_last_day_does_not_imply_recent_publication(self):
        row=collect_report(Fake([item(1)],[rows(1,day(str(D1)))]),D1,D2)["listings"][0]
        self.assertFalse(row["leading_day_gap"])
        self.assertIsNone(row["views"])

    def test_partial_observed_totals_and_paired_rate(self):
        f=Fake([item(1),item(2),item(3,category="Other")],[
            rows(1,day(str(D1),100,None,0),day(str(D2),10,5,0)),
            rows(2,day(str(D1),None,20,2)),
            rows(3,day(str(D2),90,5,3))])
        r=collect_report(f,D1,D2)
        w=r["totals"]["observed_window"]
        self.assertEqual(w["expected_cells"],6)
        self.assertEqual(w["covered_cells"],{"views":3,"contacts":3,"favorites":4})
        self.assertEqual((w["views"],w["contacts"],w["favorites"]),(200,30,5))
        self.assertEqual((w["paired_cells"],w["paired_views"],w["paired_contacts"]),(2,100,10))
        self.assertEqual(w["contact_rate_percent"],10.0)
        self.assertIsNone(r["totals"]["views"])
        self.assertIsNone(r["totals"]["contact_rate_percent"])
        self.assertEqual(r["ranking_by_contacts"],[])
        self.assertEqual(r["categories"][0]["observed_window"]["paired_cells"],1)
        self.assertEqual(r["daily"][0]["observed_window"]["paired_cells"],0)
        self.assertIsNone(r["daily"][0]["observed_window"]["contact_rate_percent"])
        self.assertEqual(r["daily"][1]["observed_window"]["contact_rate_percent"],10.0)

    def test_no_observations_and_explicit_zero_distinct(self):
        r=collect_report(Fake([item(1),item(2)],[rows(2,day(str(D1),0,0,0))]),D1,D2)
        a,b=r["listings"]
        self.assertIsNone(a["observed_window"]["views"])
        self.assertEqual(a["observed_window"]["covered_cells"]["views"],0)
        self.assertEqual(b["observed_window"]["views"],0)
        self.assertEqual(b["observed_window"]["covered_cells"]["views"],1)
        self.assertIsNone(b["observed_window"]["contact_rate_percent"])
        empty=collect_report(Fake([],[]),D1,D2)["totals"]["observed_window"]
        self.assertEqual(empty["expected_cells"],0)
        self.assertIsNone(empty["views"])

    def test_complete_observed_matches_full_period(self):
        r=collect_report(Fake([item(1)],[rows(1,day(str(D1),100,5,0),day(str(D2),50,4,1))]),D1,D2)
        w=r["totals"]["observed_window"]
        for key in ("views","contacts","favorites","contact_rate_percent"):
            self.assertEqual(w[key],r["totals"][key])
        self.assertEqual(w["paired_cells"],w["expected_cells"])
        self.assertEqual(r["ranking_by_contacts"],[1])
