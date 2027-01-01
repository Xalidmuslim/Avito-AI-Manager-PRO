"""Private, read-only analytics over active listings and daily v1 counters."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from .client import positive_int

FIELDS = {"views":"uniqViews", "contacts":"uniqContacts", "favorites":"uniqFavorites"}
PAGE_SIZE = 50
MAX_PAGES = 100
BATCH_SIZE = 200
# Fixed diagnostic labels; never include response payloads or listing identifiers.
COVERAGE_REASONS = (
    "statistics_item_missing", "statistics_days_missing",
    "statistics_counters_missing",
)

class AnalyticsError(ValueError):
    """Sanitized analytics contract failure."""

def list_active(client):
    result, known = [], set()
    for page in range(1, MAX_PAGES+1):
        payload = client.listings(page=page, per_page=PAGE_SIZE, statuses=("active",))
        rows = payload.get("resources")
        if not isinstance(rows,list) or len(rows)>PAGE_SIZE:
            raise AnalyticsError("Invalid listing page")
        meta = payload.get("meta")
        if meta is not None and (not isinstance(meta,dict) or meta.get("page",page)!=page or meta.get("per_page",PAGE_SIZE)!=PAGE_SIZE):
            raise AnalyticsError("Unexpected pagination metadata")
        for row in rows:
            if not isinstance(row,dict) or not positive_int(row.get("id")):
                raise AnalyticsError("Invalid listing identifier")
            identifier = row["id"]
            if identifier in known:
                raise AnalyticsError("Duplicate listing across pages; retry later")
            if row.get("status","active")!="active":
                raise AnalyticsError("Unexpected listing status")
            known.add(identifier)
            result.append(row)
        if len(rows)<PAGE_SIZE:
            return result
    raise AnalyticsError("Listing limit reached; report not generated")

def checked_dates(start,end):
    if type(start) is not date or type(end) is not date or not 0 <= (end-start).days < 90:
        raise AnalyticsError("Expected 1–90 calendar days")
    return [(start+timedelta(days=n)).isoformat() for n in range((end-start).days+1)]

def ratio(contacts,views):
    return round(100*contacts/views,2) if contacts is not None and views is not None and views>0 else None

def observed_window(cells):
    """Sum only observed listing-day cells; pair views/contacts on identical cells."""
    counts={key:0 for key in FIELDS}
    sums={key:0 for key in FIELDS}
    paired_count=paired_views=paired_contacts=0
    for row in cells:
        for key in FIELDS:
            if row[key] is not None:
                counts[key]+=1
                sums[key]+=row[key]
        if row["views"] is not None and row["contacts"] is not None:
            paired_count+=1
            paired_views+=row["views"]
            paired_contacts+=row["contacts"]
    return {
        "expected_cells":len(cells),"covered_cells":counts,
        **{key:sums[key] if counts[key] else None for key in FIELDS},
        "paired_cells":paired_count,
        "paired_views":paired_views if paired_count else None,
        "paired_contacts":paired_contacts if paired_count else None,
        "contact_rate_percent":ratio(paired_contacts,paired_views) if paired_count else None,
    }

def combine_observed(windows):
    """Combine disjoint listing-day windows without averaging their percentages."""
    counts={key:sum(w["covered_cells"][key] for w in windows) for key in FIELDS}
    paired_count=sum(w["paired_cells"] for w in windows)
    paired_views=sum(w["paired_views"] for w in windows if w["paired_cells"])
    paired_contacts=sum(w["paired_contacts"] for w in windows if w["paired_cells"])
    return {
        "expected_cells":sum(w["expected_cells"] for w in windows),
        "covered_cells":counts,
        **{key:sum(w[key] for w in windows if w["covered_cells"][key]) if counts[key] else None for key in FIELDS},
        "paired_cells":paired_count,
        "paired_views":paired_views if paired_count else None,
        "paired_contacts":paired_contacts if paired_count else None,
        "contact_rate_percent":ratio(paired_contacts,paired_views) if paired_count else None,
    }

def recommendation(metrics):
    views,contacts=metrics["views"],metrics["contacts"]
    if views is None or contacts is None:
        return ["check_data_coverage"]
    if views == 0:
        return ["review_visibility"]
    if views >= 100 and contacts == 0:
        return ["review_offer"]
    if views < 100:
        return ["collect_more_data"]
    return ["monitor"]

def summarize(listing, raw, day_keys, *, item_present=True):
    allowed_days=set(day_keys)
    daily={}
    for entry in raw:
        if not isinstance(entry,dict) or not isinstance(entry.get("date"),str) or entry["date"] not in allowed_days or entry["date"] in daily:
            raise AnalyticsError("Invalid, duplicate or out-of-period day")
        normalized={}
        for name,field in FIELDS.items():
            value=entry.get(field)
            if value is not None and (type(value) is not int or value<0):
                raise AnalyticsError("Invalid statistics counter")
            normalized[name]=value
        daily[entry["date"]]=normalized
    observed,counts,metrics={}, {}, {}
    for name in FIELDS:
        values=[r[name] for r in daily.values() if r[name] is not None]
        counts[name]=len(values)
        observed[name]=sum(values) if values else None
        metrics[name]=observed[name] if counts[name]==len(day_keys) else None
    reasons=[]
    if not item_present:
        reasons.append("statistics_item_missing")
    elif len(daily)<len(day_keys):
        reasons.append("statistics_days_missing")
    if any(value is None for row in daily.values() for value in row.values()):
        reasons.append("statistics_counters_missing")
    # A leading gap can occur on a new listing, but does not prove its age.
    leading_gap=bool(daily) and day_keys[0] not in daily
    category=listing.get("category")
    if not isinstance(category,dict):
        category={}
    result={"id":listing["id"],"title":listing.get("title") if isinstance(listing.get("title"),str) else None,
            "category_id":category.get("id") if positive_int(category.get("id")) else None,
            "category":category.get("name") if isinstance(category.get("name"),str) else None,
            **metrics,"observed":observed,"covered_days":counts,
            "coverage_reasons":reasons,"leading_day_gap":leading_gap,
            "observed_window":observed_window([daily.get(day,dict.fromkeys(FIELDS)) for day in day_keys]),
            "contact_rate_percent":ratio(metrics["contacts"],metrics["views"]),
            "recommendations":recommendation(metrics)}
    return result, daily

def aggregate(rows):
    totals={key:sum(r[key] for r in rows) if all(r[key] is not None for r in rows) else None for key in FIELDS}
    totals["contact_rate_percent"]=ratio(totals["contacts"],totals["views"])
    return totals

def collect_report(client,start,end):
    day_keys=checked_dates(start,end)
    account=client.profile().get("id")
    if not positive_int(account):
        raise AnalyticsError("Invalid account identifier")
    listings=list_active(client)
    all_stats={}
    ids=[row["id"] for row in listings]
    for offset in range(0,len(ids),BATCH_SIZE):
        batch=ids[offset:offset+BATCH_SIZE]
        response=client.statistics(batch,start,end)
        try:
            rows=response["result"]["items"]
        except (KeyError,TypeError):
            raise AnalyticsError("Invalid statistics response") from None
        if not isinstance(rows,list):
            raise AnalyticsError("Invalid statistics collection")
        for row in rows:
            if not isinstance(row,dict) or not positive_int(row.get("itemId")) or row["itemId"] not in batch or row["itemId"] in all_stats or not isinstance(row.get("stats"),list):
                raise AnalyticsError("Unexpected statistics identifier or data")
            all_stats[row["itemId"]]=row["stats"]
    detailed,by_category,per_day=[],defaultdict(list),defaultdict(list)
    for listing in listings:
        summary,daily=summarize(listing,all_stats.get(listing["id"],[]),day_keys,
                                item_present=listing["id"] in all_stats)
        detailed.append(summary)
        by_category[(summary["category_id"],summary["category"])].append(summary)
        for day in day_keys:
            per_day[day].append(daily.get(day,dict.fromkeys(FIELDS)))
    complete=[r for r in detailed if all(r[k] is not None for k in FIELDS)]
    return {"schema_version":1,"account_id":account,"generated_at":datetime.now(timezone.utc).isoformat(),
            "scope":"currently_active_listings","date_from":start.isoformat(),"date_to":end.isoformat(),
            "metric_basis":"sum_of_daily_unique_counters_not_period_unique_users",
            "coverage":{"listings":len(detailed),"complete_listings":len(complete),"days":len(day_keys)},
            "totals":{**aggregate(detailed),"observed_window":combine_observed([r["observed_window"] for r in detailed])},
            "categories":[{"category_id":i,"category":n,"listing_count":len(rs),**aggregate(rs),
                            "observed_window":combine_observed([r["observed_window"] for r in rs])}
                          for (i,n),rs in by_category.items()],
            "daily":[{"date":d,**aggregate(per_day[d]),"observed_window":observed_window(per_day[d])} for d in day_keys],
            "ranking_by_contacts":[r["id"] for r in sorted(complete,key=lambda r:(-r["contacts"],-r["views"],r["id"]))],
            "listings":detailed}
