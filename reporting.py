"""Render a masked, fixed-vocabulary briefing with optional local browser printing."""

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
import sys
from threading import BoundedSemaphore
from typing import Literal

from pydantic import StrictBool
from formats import Strict
from engine import NAME, RELEASE
from brief import describe

CSS = Path(__file__).with_name("report.css").read_text(encoding="utf8")
SLOT = BoundedSemaphore(1)
BROWSER = "msedge" if sys.platform == "win32" else None


class Options(Strict):
    language: Literal["en", "zh-HK"] = "en"
    zone: Literal["UTC", "HKT"] = "UTC"
    audience: Literal["full", "executive", "technical"] = "full"
    local_ai: StrictBool = False
    masked: Literal[True] = True


def story(case, result, options):
    def tr(en, hk):
        return hk if options.language == "zh-HK" else en

    def stamp(s):
        if s is None:
            return "—"
        value = s if isinstance(s, datetime) else datetime.fromisoformat(s.replace("Z", "+00:00"))
        tz = timezone(timedelta(hours=8 if options.zone == "HKT" else 0))
        return value.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S")

    return describe(case, result, tr, stamp)


def render(doc, options, priority=None, synthetic=False):
    def tr(en, hk):
        return hk if options.language == "zh-HK" else en

    def e(value):
        return escape(str(value), quote=True)

    def page(label, body):
        mode = (
            tr("Synthetic exercise", "合成演練") if synthetic else tr("Masked review", "已遮蔽的覆核報告")
        )
        return (
            f"<article><header><b>{NAME}</b><span>{mode}　/　{options.zone}　/　v{RELEASE}</span></header>"
            f'<div class="label">{label}</div><h1>{e(doc["title"])}</h1>{body}'
            f"<footer>{tr('For human review only. Verify source exports and assumptions before acting.', '只供人工覆核。採取行動前，請先核對原始匯出資料及假設。')}</footer></article>"
        )

    pages = []
    if options.audience != "technical":
        body = "<h2>" + e(doc["status"]) + '</h2><p class="lead">' + e(doc["summary"]) + "</p>"
        body += (
            '<div class="metrics">'
            + "".join(f"<div><b>{e(v)}</b>{e(k)}</div>" for k, v in doc["metrics"])
            + "</div>"
        )
        body += "<h2>" + tr("Review priorities", "優先覆核事項") + "</h2><ol>"
        for key, value in doc["checks"].items():
            marker = tr("Local AI selection", "本機 AI 選項") if priority == key else ""
            body += f"<li>{e(value)}" + (f"<small>{marker}</small>" if marker else "") + "</li>"
        body += "</ol><aside>" + e(doc["limit"]) + "</aside>"
        pages.append(page(tr("EXECUTIVE SUMMARY", "管理層摘要"), body))
    if options.audience != "executive":
        body = "<aside>" + e(doc["limit"]) + "</aside>"
        hint = tr("Scroll sideways ↔", "左右捲動 ↔")
        for title, columns, rows in doc["tables"]:
            plans = title in ("Monthly plan comparison in HKD", "每月方案比較（港元）")
            if plans:
                context = tr("Standalone sample", "獨立樣本") if synthetic else tr("Masked review", "已遮蔽覆核")
                title += f" · {context} · {options.zone}"
            plan_class = " plan-comparison" if plans and rows else ""
            body += (
                "<h2>"
                + e(title)
                + f'</h2><div class="table-wrap{plan_class}" role="region" aria-label="{e(title)}" tabindex="0">'
                + f'<span class="scroll-hint">{hint}</span><table><thead><tr>'
                + "".join("<th>" + e(v) + "</th>" for v in columns)
                + "</tr></thead><tbody>"
            )
            for row in rows:
                cells = []
                for i, value in enumerate(row):
                    label = f' data-label="{e(columns[i])}"' if plan_class and i else ""
                    cells.append(f"<td{label}>{e(value)}</td>")
                body += "<tr>" + "".join(cells) + "</tr>"
            if not rows:
                body += f'<tr><td colspan="{len(columns)}">' + tr("No items", "沒有項目") + "</td></tr>"
            body += "</tbody></table></div>"
        pages.append(page(tr("TECHNICAL REVIEW", "技術覆核"), body))
    return (
        f'<!doctype html><html lang="{options.language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'\">"
        f"<title>{NAME} / {e(doc['title'])}</title><style>{CSS}</style></head><body>"
        + "".join(pages)
        + "</body></html>"
    )


def print_pdf(html):
    from playwright.sync_api import sync_playwright

    with SLOT, sync_playwright() as pw:
        browser = pw.chromium.launch(channel=BROWSER, headless=True)
        try:
            page = browser.new_page(offline=True, java_script_enabled=False)
            page.route("**/*", lambda route: route.abort())
            page.set_content(html)
            return page.pdf(
                format="A4",
                prefer_css_page_size=True,
                print_background=True,
                display_header_footer=True,
                header_template="<span></span>",
                footer_template=f'<div style="font:10px Arial;color:#526779;width:100%;text-align:center">{NAME}　/　<span class="pageNumber"></span> · <span class="totalPages"></span></div>',
            )
        finally:
            browser.close()
