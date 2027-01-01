"""One private seven-day snapshot per Moscow calendar day; no exports in CI."""
import argparse
import fcntl
import json
import os
import re
import shutil
import stat
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .analytics import collect_report
from .audit import render_report, report_status, public_status
from .auth import Credentials
from .client import AvitoClient
from .history import render_history, render_mobile
from .transport import ApiError

DAY=re.compile(r"\d{4}-\d{2}-\d{2}")

def check_private(path, directory=False):
    st=path.lstat()
    kind=stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise ValueError("Unsafe private history path")

def private_root(root):
    root=Path(root)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    check_private(root,True)
    return root

def write_private(path,text):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())

def load_history(root):
    reports=[]
    for folder in sorted(root.iterdir()):
        if not DAY.fullmatch(folder.name):
            continue
        end=date.fromisoformat(folder.name)
        check_private(folder,True)
        path=folder/"report.json"
        check_private(path)
        # HTML and Markdown are private and must exist after atomic publication.
        for name in ("report.html","report.md"):
            check_private(folder/name)
        r=json.loads(path.read_text(encoding="utf-8"))
        if r["date_to"]!=end.isoformat() or r["date_from"]!=(end-timedelta(days=6)).isoformat() or type(r["account_id"]) is not int or r["account_id"]<=0:
            raise ValueError("Invalid history snapshot")
        # Index needs only compact metadata, totals, and IDs/reason labels for
        # comparison/status, not years of detailed report content in memory.
        reports.append({k:r[k] for k in ("account_id","date_from","date_to","coverage","totals")} |
                       {"listings":[{"id":row["id"],"coverage_reasons":row.get("coverage_reasons",[])} for row in r["listings"]]})
    if len({r["account_id"] for r in reports})>1:
        raise ValueError("Mixed account history")
    return reports

def update_index(root,reports):
    target=root/"index.html"
    if target.exists() or target.is_symlink():
        check_private(target)
    fd,tmp=tempfile.mkstemp(prefix=".index-",dir=root)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            f.write(render_history(reports))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def daily_snapshot(root,client,end):
    root=private_root(root)
    if type(end) is not date:
        raise ValueError("Invalid snapshot date")
    lock_path=root/".daily.lock"
    fd=os.open(lock_path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        check_private(lock_path)
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        reports=load_history(root)
        key=end.isoformat()
        old=next((r for r in reports if r["date_to"]==key),None)
        if old is not None:
            update_index(root,reports)
            return "already_saved",old
        r=collect_report(client,end-timedelta(days=6),end)
        if reports and r["account_id"]!=reports[0]["account_id"]:
            raise ValueError("History belongs to another account")
        target=root/key
        stage=Path(tempfile.mkdtemp(prefix=".snapshot-",dir=root))
        try:
            write_private(stage/"report.json",json.dumps(r,ensure_ascii=False,indent=2)+"\n")
            write_private(stage/"report.md",render_report(r))
            write_private(stage/"report.html",render_mobile(r))
            os.rename(stage,target)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        update_index(root,[*reports,r])
        return "saved",r
    finally:
        os.close(fd)

def main(argv=None):
    p=argparse.ArgumentParser(description="Daily private Avito reports (trusted host only)")
    p.add_argument("--live",action="store_true",required=True)
    p.add_argument("--root",type=Path,default=Path("reports/daily"))
    args=p.parse_args(argv)
    if os.environ.get("GITHUB_ACTIONS")=="true":
        print(json.dumps({"daily":"private_export_disabled_in_ci"}))
        return 2
    try:
        credentials=Credentials(os.environ.get("AVITO_CLIENT_ID",""),os.environ.get("AVITO_CLIENT_SECRET",""))
        end=datetime.now(ZoneInfo("Europe/Moscow")).date()-timedelta(days=1)
        action,report=daily_snapshot(args.root,AvitoClient(credentials),end)
        status=public_status(report)
        print(json.dumps({"daily":action,**status}))
        # Partial with observations is a useful private snapshot; not full readiness.
        return 1 if report_status(report)=="partial" and status.get("report_availability")!="observed_data" else 0
    except BlockingIOError:
        print(json.dumps({"daily":"already_running"}))
        return 1
    except ApiError as exc:
        print(json.dumps({"daily":"api_error","http_status":exc.status}))
        return 2
    except Exception:
        print(json.dumps({"daily":"collection_or_storage_error"}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())
