"""Private, offline mobile report and history. No web server or remote delivery."""
from datetime import date, timedelta
from html import escape

from .audit import report_status
from .analytics import FIELDS

CSS="""body{font:16px/1.5 system-ui,sans-serif;background:#f4f4f1;color:#182321;margin:0}
main{max-width:980px;margin:auto;padding:20px}h1{font-size:26px;margin:0 0 8px}
h2{font-size:20px;margin-top:30px}a{color:#17665a}small{color:#596661}
.panel{padding:16px;background:white;border:1px solid #dfe4df;border-radius:12px;margin:12px 0}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:left;padding:10px;border-bottom:1px solid #e1e5e0;white-space:nowrap}
th{background:#e8eee9}td:first-child{white-space:normal;min-width:100px}
.num{font-variant-numeric:tabular-nums}"""

def page(title,body):
    return ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
            f'<title>{escape(title)}</title><style>{CSS}</style></head><body><main>'
            f'<h1>{escape(title)}</h1>{body}</main></body></html>')

def val(value):
    return "н/д" if value is None else str(value)

def pct(value):
    return "н/д" if value is None else f"{value:.2f}%"

def table(headers,rows):
    def tr(cells,tag):
        return "<tr>"+''.join(f"<{tag}>{escape(val(v))}</{tag}>" for v in cells)+"</tr>"
    return '<div class="scroll"><table><thead>'+tr(headers,"th")+"</thead><tbody>"+''.join(tr(row,"td") for row in rows)+"</tbody></table></div>"

def strict_cells(row):
    return [row.get(k) for k in FIELDS]+[pct(row.get("contact_rate_percent"))]

def observed_cells(row):
    w=row["observed_window"]
    n=w["expected_cells"]
    return [f"{val(w[k])} ({w['covered_cells'][k]}/{n})" for k in FIELDS]+[f"{pct(w['contact_rate_percent'])} ({w['paired_cells']}/{n})"]

STATUS={"complete":"Полное покрытие","partial":"Неполное покрытие","empty":"Нет активных объявлений"}
HEADERS=["Просмотры","Контакты","Избранное","Контакты / просмотры"]

def render_mobile(report):
    status=STATUS[report_status(report)]
    body=(f'<p><a href="../index.html">История отчётов</a></p><div class="panel">'
          f'<strong>{escape(status)}</strong><p>{escape(report["date_from"])} — {escape(report["date_to"])}</p>'
          f'<p>Полное покрытие объявлений: {report["coverage"]["complete_listings"]}/{report["coverage"]["listings"]}</p></div>'
          '<p>Объявления, активные на момент сбора. Суммы дневных уникальных счётчиков, не уникальные пользователи за весь период. Контакты / просмотры — не продажи.</p>'
          '<h2>Итоги полного периода</h2>'+table(HEADERS,[strict_cells(report["totals"])])+
          '<h2>Фактически полученные данные</h2><p>В скобках: полученные / ожидаемые ячейки «объявление-день». '
          'Отношение рассчитано только по общим ячейкам просмотров и контактов. Это не итог периода.</p>'+
          table(HEADERS,[observed_cells(report["totals"])]))
    for title,key,label,get_name in [
        ("По объявлениям","listings","Объявление",lambda r:r.get("title") or str(r["id"])),
        ("По категориям","categories","Категория",lambda r:r.get("category") or "Без категории"),
        ("По дням","daily","Дата",lambda r:r["date"]),
    ]:
        body+=f"<h2>{title}: полученные данные</h2>"+table([label]+HEADERS,[[get_name(r)]+observed_cells(r) for r in report[key]])
    body+='<p>н/д — недостаточно данных. Отсутствующие данные не считаются нулями. Расходы, продажи и рекламная окупаемость пока не измеряются.</p>'
    return page("Авито — приватный отчёт",body)

def compare_weekly(current,previous):
    """Only adjacent seven-day windows on identical active listing sets/account."""
    start=date.fromisoformat(current["date_from"])
    end=date.fromisoformat(current["date_to"])
    if (end-start).days!=6 or previous["date_to"]!=(start-timedelta(days=1)).isoformat() or previous["date_from"]!=(start-timedelta(days=7)).isoformat():
        return None
    ids=lambda r:{row["id"] for row in r["listings"]}
    if current["account_id"]!=previous["account_id"] or not ids(current) or ids(current)!=ids(previous):
        return None
    return {k:current["totals"][k]-previous["totals"][k]
            if current["totals"][k] is not None and previous["totals"][k] is not None else None for k in FIELDS}

def render_history(reports):
    ordered=sorted(reports,key=lambda r:r["date_to"],reverse=True)
    by_day={r["date_to"]:r for r in ordered}
    body='<p>Приватные снимки за 7 завершённых дней. История сохраняет состояние на момент сбора, без перезаписи.</p>'
    if ordered:
        latest=ordered[0]
        prior=by_day.get((date.fromisoformat(latest["date_to"])-timedelta(days=7)).isoformat())
        delta=compare_weekly(latest,prior) if prior else None
        if delta is not None:
            body+='<h2>Изменение к предыдущим 7 дням</h2><p>Непересекающиеся окна, совпадающий набор активных объявлений. Только полные показатели.</p>'+table(HEADERS[:3],[[delta[k] for k in FIELDS]])
        else:
            body+='<p>Сравнение с предыдущей неделей пока недоступно: необходимы два непересекающихся периода с одинаковым набором объявлений.</p>'
    for r in ordered:
        day=r["date_to"]
        date.fromisoformat(day)  # Only validated dates may become relative links.
        body+=(f'<div class="panel"><a href="{escape(day,quote=True)}/report.html"><strong>{escape(r["date_from"])} — {escape(day)}</strong></a>'
               f'<p>{escape(STATUS[report_status(r)])}</p>'+table(HEADERS,[observed_cells(r["totals"])])+
               '<small>Показаны только полученные данные и покрытие.</small></div>')
    return page("История аналитики Авито",body)
