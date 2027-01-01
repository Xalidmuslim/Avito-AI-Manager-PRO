"""Generate private snapshots locally; CI permits capability status only."""
import argparse
import json
import os
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .analytics import collect_report, COVERAGE_REASONS
from .auth import Credentials
from .client import AvitoClient
from .transport import ApiError

ADVICE={
    "review_visibility":"Проверить видимость и заголовок; ноль просмотров не доказывает отсутствие спроса",
    "review_offer":"Проверить предложение, цену, описание и обложку; не менять автоматически",
    "collect_more_data":"Накопить данные; менее 100 просмотров",
    "check_data_coverage":"Уточнить полноту статистики",
    "monitor":"Наблюдать динамику",
}

def cell(value):
    if value is None:
        return "н/д"
    # Treat external titles as plain text, not Markdown, HTML, or links.
    text=" ".join(str(value).split())
    for char in "\\|`*_{}[]<>!":
        text=text.replace(char,"\\"+char)
    return text

def pct(value):
    return "н/д" if value is None else f"{value:.2f}%"

def metrics(row):
    return " | ".join([cell(row.get("views")), cell(row.get("contacts")),cell(row.get("favorites")),pct(row.get("contact_rate_percent"))])

def observed_metrics(window):
    expected=window["expected_cells"]
    cells=[f"{cell(window[key])} ({window['covered_cells'][key]}/{expected})"
           for key in ("views","contacts","favorites")]
    cells.append(f"{pct(window['contact_rate_percent'])} ({window['paired_cells']}/{expected})")
    return " | ".join(cells)

def render_observed(report):
    """Separate observed cells from full-period statistics; never imply completeness."""
    if "observed_window" not in report["totals"]:
        return []
    header="| Просмотры (покрытие) | Контакты (покрытие) | Избранное (покрытие) | Контакты / просмотры (парное покрытие) |"
    lines=["","## Фактически полученные данные (не итог периода)","",
           "В скобках — число полученных / ожидаемых ячеек «объявление-день». Суммы не экстраполируются. Отношение рассчитано только по ячейкам, где одновременно известны просмотры и контакты; отдельные суммы могут охватывать разные дни.",
           "Нулевое значение означает полученный ноль; н/д — нет наблюдений. Неполные данные не участвуют в рейтинге полного периода.","",
           header,"|---:|---:|---:|---:|",f"| {observed_metrics(report['totals']['observed_window'])} |",
           "","### По категориям","", "| Категория "+header,"|---|---:|---:|---:|---:|"]
    for row in report["categories"]:
        lines.append(f"| {cell(row['category'])} | {observed_metrics(row['observed_window'])} |")
    lines += ["","### По объявлениям","","| ID | Название "+header,"|---:|---|---:|---:|---:|---:|"]
    for row in report["listings"]:
        lines.append(f"| {row['id']} | {cell(row['title'])} | {observed_metrics(row['observed_window'])} |")
    lines += ["","### По дням","","| Дата "+header,"|---|---:|---:|---:|---:|"]
    for row in report["daily"]:
        lines.append(f"| {row['date']} | {observed_metrics(row['observed_window'])} |")
    return lines

def render_report(report):
    coverage=report["coverage"]
    lines=["# Отчёт Avito AI Manager PRO", "",
        f"Период: {report['date_from']} — {report['date_to']}",
        "Область: объявления, активные на момент сбора.",
        f"Полное покрытие: {coverage['complete_listings']}/{coverage['listings']} объявлений.",
        "Показатели — суммы дневных уникальных счётчиков, не уникальные пользователи за весь период. Контакты / просмотры — условное отношение, не продажи. н/д — недостаточно данных.", "",
        "## Сводка", "",
        "| Просмотры | Контакты | Избранное | Контакты / просмотры |",
        "|---:|---:|---:|---:|",f"| {metrics(report['totals'])} |","",
        "## По категориям","",
        "| Категория | Объявлений | Просмотры | Контакты | Избранное | Отношение |",
        "|---|---:|---:|---:|---:|---:|"]
    for row in report["categories"]:
        lines.append(f"| {cell(row['category'])} | {row['listing_count']} | {metrics(row)} |")
    lines += ["","## По объявлениям","",
        "| ID | Название | Просмотры | Контакты | Избранное | Отношение | Рекомендация |",
        "|---:|---|---:|---:|---:|---:|---|"]
    for row in report["listings"]:
        advice="; ".join(ADVICE.get(r,"Проверить") for r in row["recommendations"])
        lines.append(f"| {row['id']} | {cell(row['title'])} | {metrics(row)} | {cell(advice)} |")
    incomplete=[row for row in report["listings"] if row.get("coverage_reasons")]
    if incomplete:
        labels={
            "statistics_item_missing":"Нет строки объявления в статистике API",
            "statistics_days_missing":"Нет данных за часть дней",
            "statistics_counters_missing":"Нет отдельных счётчиков",
        }
        lines += ["","## Диагностика покрытия (приватно)","",
                  "Пропуски не считаются нулями. Начальный пропуск может быть связан с недавней публикацией, но не подтверждает её дату.",
                  "| ID | Дней: просмотры / контакты / избранное | Причина |",
                  "|---:|---|---|"]
        for row in incomplete:
            covered=row["covered_days"]
            count="/".join(str(covered[k]) for k in ("views","contacts","favorites"))
            descriptions=[labels[r] for r in COVERAGE_REASONS if r in row["coverage_reasons"]]
            if row.get("leading_day_gap"):
                descriptions.append("Пропуск в начале периода")
            lines.append(f"| {row['id']} | {count} из {coverage['days']} | {cell('; '.join(descriptions))} |")
    lines += ["","## Динамика по дням","",
        "| Дата | Просмотры | Контакты | Избранное | Отношение |","|---|---:|---:|---:|---:|"]
    for row in report["daily"]:
        lines.append(f"| {row['date']} | {metrics(row)} |")
    lines.extend(render_observed(report))
    lines += ["","Рекомендации являются эвристиками, а не доказательством причин. Порог 100 просмотров выбран как предварительный критерий, не рыночный норматив. Расходы, заказы, доходы и конкуренты не оценивались.",""]
    return "\n".join(lines)

def save_report(report,root):
    root=Path(root)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    if root.is_symlink() or not root.is_dir() or root.stat().st_mode & 0o077:
        raise ValueError("Report folder must be private")
    # Exclusive random snapshot directory: no previous reports are overwritten.
    folder=Path(tempfile.mkdtemp(prefix="audit-",dir=root))
    for name,value in (("report.json",json.dumps(report,ensure_ascii=False,indent=2)),("report.md",render_report(report))):
        fd=os.open(folder/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as handle:
            handle.write(value+"\n")
    return folder

def report_status(report):
    coverage=report["coverage"]
    if not coverage["listings"]:
        return "empty"
    return "complete" if coverage["listings"]==coverage["complete_listings"] else "partial"

def public_status(report):
    """Emit only fixed labels; do not emit metric values, counts or identifiers."""
    status=report_status(report)
    result={"analytics":status}
    if status=="partial":
        reasons={reason for row in report["listings"]
                 for reason in row.get("coverage_reasons",())
                 if reason in COVERAGE_REASONS}
        result["reasons"]=[reason for reason in COVERAGE_REASONS if reason in reasons] or ["coverage_unspecified"]
        window=report["totals"].get("observed_window")
        if window is not None:
            result["report_availability"]="observed_data" if any(window["covered_cells"].values()) else "no_observations"
    return result

def main(argv=None):
    parser=argparse.ArgumentParser(description="Private read-only analytics")
    parser.add_argument("--live",action="store_true",required=True)
    parser.add_argument("--days",type=int,choices=(7,30,90),default=7)
    parser.add_argument("--status-only",action="store_true")
    args=parser.parse_args(argv)
    if not args.status_only and os.environ.get("GITHUB_ACTIONS")=="true":
        print(json.dumps({"analytics":"report_export_disabled_in_ci"}))
        return 2
    try:
        credentials=Credentials(os.environ.get("AVITO_CLIENT_ID",""),os.environ.get("AVITO_CLIENT_SECRET",""))
    except ValueError:
        print(json.dumps({"analytics":"not_configured"}))
        return 2
    try:
        today=datetime.now(ZoneInfo("Europe/Moscow")).date()
        report=collect_report(AvitoClient(credentials),today-timedelta(days=args.days),today-timedelta(days=1))
        status=report_status(report)
        if not args.status_only:
            folder=save_report(report,Path("reports"))
            print(json.dumps({"analytics":status,"snapshot":str(folder)}))
        else:
            print(json.dumps(public_status(report)))
        return 0 if status in ("complete","empty") else 1
    except ApiError as exc:
        print(json.dumps({"analytics":f"http_{exc.status}"}))
        return 2
    except Exception:
        print(json.dumps({"analytics":"collection_or_output_error"}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())
