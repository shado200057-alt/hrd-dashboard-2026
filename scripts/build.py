#!/usr/bin/env python3
"""2026년 교육실적 대시보드 생성기 (시안 v2).

노션 '연간교육현황' DB를 읽어 dashboard.template.html 의 자리표시자를 채우고
index.html 을 만든다. 기준일은 실행일(Asia/Seoul)로 매번 갱신한다.

확정 사항 (송영일님, 2026-12-11):
  - 맨 위 결론 문장은 데이터에서 계산한다.
  - 핵심지표 보조문구는 한 줄로 짧게 ("26년 교육현황 DB 기준", "48개 과정 기준"),
    "입력 중" 표현은 쓰지 않는다. 숫자는 천 단위 쉼표, 예산은 실적/계획 두 줄.
  - 하단 좌: 과정별 만족도(상위·하위를 열 맞춘 한 표), 우: 확인이 필요한 과정 한 목록.
  - "2021~2025년 데이터 미입력" 안내는 넣지 않는다.

사용법:
  NOTION_TOKEN=... python3 scripts/build.py
  python3 scripts/build.py --fixture tests/fixture_rows.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import mean

DB_ID = "3f2df434-7691-4ef7-a608-4392176f06d4"  # 연간교육현황
NOTION_VERSION = "2022-06-28"
KST = timezone(timedelta(hours=9))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "dashboard.template.html")
OUTPUT = os.path.join(ROOT, "index.html")
DATA_OUT = os.path.join(ROOT, "data", "latest.json")

AREA_ORDER = [
    ("계층교육", "#2f6fe8"),
    ("AI교육", "#16a34a"),
    ("기술교육", "#f97316"),
    ("직무교육", "#eab308"),
    ("법정교육", "#dc2626"),
]
STATUS_ORDER = [("완료", "#2f6fe8"), ("진행", "#16a34a"), ("미실시", "#d6dae1"), ("예정", "#f2b01e")]


def notion_query_all(token: str, database_id: str) -> list[dict]:
    url = f"https://api.notion.com/v1/databases/{database_id}/query"
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {token}",
                "Notion-Version": NOTION_VERSION,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                payload = json.load(resp)
        except urllib.error.HTTPError as e:
            raise SystemExit(f"노션 API 오류 {e.code}: {e.read().decode('utf-8', 'replace')[:400]}")
        rows.extend(payload.get("results", []))
        if not payload.get("has_more"):
            return rows
        cursor = payload.get("next_cursor")


def _plain(rich):
    return "".join(p.get("plain_text", "") for p in rich or []).strip()


def _sel(props, name):
    v = (props.get(name) or {}).get("select")
    return (v or {}).get("name") or ""


def _num(props, name):
    return (props.get(name) or {}).get("number")


def _date(props, name):
    d = (props.get(name) or {}).get("date")
    return (d or {}).get("start") if d else None


def normalize(page: dict) -> dict:
    p = page.get("properties", {})
    return {
        "name": _plain((p.get("과정명") or {}).get("title")),
        "area": _sel(p, "교육 영역"),
        "status": _sel(p, "진행 상태"),
        "required": _sel(p, "필수/선택"),
        "people": _num(p, "수강 인원") or 0,
        "target": _num(p, "대상 인원") or 0,
        "plan": _num(p, "예산 계획") or 0,
        "actual": _num(p, "예산 실적") or 0,
        "hours": _num(p, "교육 시간") or 0,
        "score": _num(p, "만족도"),
        "start": _date(p, "시작일"),
        "end": _date(p, "종료일"),
    }


def num(x, digits=1):
    """깔끔한 숫자 문자열."""
    if x is None:
        return "-"
    if float(x).is_integer():
        return str(int(x))
    return f"{round(x, digits):g}"


def comma(x, digits=1):
    """천 단위 쉼표. 2511.675 → '2,511.7', 2651.0 → '2,651'."""
    if x is None:
        return "-"
    s = f"{x:,.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def won(x, digits=0):
    """원 단위 숫자에 쉼표."""
    if x is None:
        return "-"
    s = f"{x:,.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def md(value):
    """'2026-11-11' → '11/11'."""
    if not value:
        return ""
    try:
        return f"{value[5:7]}/{value[8:10]}"
    except (IndexError, TypeError):
        return ""


def escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def compute(rows: list[dict]) -> dict:
    total = len(rows)
    done = [r for r in rows if r["status"] == "완료"]

    people_rows = [r for r in rows if r["people"] > 0]
    people = sum(r["people"] for r in people_rows)

    budget_rows = [r for r in rows if r["plan"] > 0 and r["actual"] > 0]
    plan = sum(r["plan"] for r in budget_rows)
    actual = sum(r["actual"] for r in budget_rows)
    budget_rate = (actual / plan * 100) if plan else 0

    hours_rows = [r for r in rows if r["hours"] > 0]
    hours = sum(r["hours"] for r in rows)

    actual_all = sum(r["actual"] for r in rows)
    cost_per = (actual_all / people) if people else None

    # 결론 문장
    pct = round(len(done) / total * 100) if total else 0
    conclusion = f"{total}개 중 <b>{len(done)}개({pct}%)</b>를 완료했습니다."
    missing = [r for r in done if r["people"] == 0 or r["hours"] == 0]
    if missing:
        areas = {r["area"] for r in missing}
        if len(areas) == 1:
            what = f"{next(iter(areas))} {len(missing)}건"
        else:
            what = "·".join(escape(r["name"]) for r in missing[:3])
        if len(areas) != 1 and len(missing) > 3:
            what += f" 등 {len(missing)}건"
        conclusion += (f" 다만 완료로 표시된 <b>{what}</b>은 수강 인원·교육 시간이 비어 있어 "
                       f"실적 합계가 실제보다 적게 잡힙니다.")

    months = []
    for m in range(1, 13):
        sel = [r for r in rows if r["start"] and int(r["start"][5:7]) == m]
        months.append({"m": f"{m}월", "total": len(sel),
                       "done": sum(1 for r in sel if r["status"] == "완료")})

    status = [{"name": name, "count": sum(1 for r in rows if r["status"] == name), "color": color}
              for name, color in STATUS_ORDER]
    status_html = "".join(
        f'<li><i style="background:{s["color"]}"></i>{s["name"]}'
        f'<span class="n">{s["count"]}건<small>({round(s["count"]/total*100) if total else 0}%)</small></span></li>'
        for s in status
    )

    area_rows = []
    for name, color in AREA_ORDER:
        sel = [r for r in rows if r["area"] == name]
        done_n = sum(1 for r in sel if r["status"] == "완료")
        mand = [r for r in sel if r["required"] == "필수"]
        mand_done = sum(1 for r in mand if r["status"] == "완료")
        mand_pct = round(mand_done / len(mand) * 100, 1) if mand else None
        if len(mand) == 0:
            mand_cell = '<span class="gr">해당없음</span>'
        elif mand_done:
            mand_cell = f'<span class="red">{num(mand_pct)}%</span> <span class="gr">({mand_done}/{len(mand)})</span>'
        else:
            mand_cell = f'<span class="gr">시행예정 ({mand_done}/{len(mand)})</span>'
        rate = round(done_n / len(sel) * 100) if sel else 0
        area_rows.append(
            "<tr>"
            f'<td class="nm"><i style="background:{color}"></i>{name}</td>'
            f'<td class="b">{len(sel)}</td>'
            f"<td>{done_n}</td>"
            f'<td>{sum(1 for r in sel if r["status"] == "진행")}</td>'
            f'<td>{sum(1 for r in sel if r["status"] == "예정")}</td>'
            f'<td>{sum(1 for r in sel if r["status"] == "미실시")}</td>'
            f'<td><span class="bar"><span style="width:{rate}%;background:{color}"></span></span>'
            f'<span class="pct">{rate}%</span></td>'
            f'<td class="sep">{mand_cell}</td>'
            "</tr>"
        )

    scored = [r for r in done if r["score"] is not None]
    scored_sorted = sorted(scored, key=lambda r: (-(r["score"] or 0), r["name"]))
    top = scored_sorted[:4]
    bottom = sorted(scored, key=lambda r: (r["score"] or 0, r["name"]))[:3]
    sat_rows = []

    def sat_cell(text, cls="", last=False):
        classes = " ".join(c for c in ["c", cls, "last" if last else ""] if c)
        return f'<div class="{classes}">{text}</div>'

    sat_rows.append('<div class="gh" style="color:#059669; padding-top:14px">상위 과정</div>')
    for i, r in enumerate(top):
        last = i == len(top) - 1
        sat_rows.append(sat_cell(escape(r["name"]), "", last))
        sat_rows.append(sat_cell(r["area"], "k", last))
        sat_rows.append(f'<div class="c n{" last" if last else ""}">{num(r["score"])}</div>')
    if bottom:
        sat_rows.append('<div class="gh lo" style="color:#e11d48">하위 과정</div>')
        for i, r in enumerate(bottom):
            last = i == len(bottom) - 1
            sat_rows.append(sat_cell(escape(r["name"]), "", last))
            sat_rows.append(sat_cell(r["area"], "k", last))
            sat_rows.append(f'<div class="c n{" last" if last else ""}">{num(r["score"])}</div>')

    # 확인이 필요한 과정 — 완료인데 실적이 빈 과정 + 예정 과정
    check_items = []
    for r in sorted(missing, key=lambda r: (r["start"] or "", r["name"])):
        check_items.append({"name": r["name"], "when": f"완료 · {md(r['start'])}" if r["start"] else "완료",
                            "tag": "수강·시간 미입력", "cls": "t-red"})
    planned = [r for r in rows if r["status"] == "예정"]
    for r in sorted(planned, key=lambda r: (r["start"] or "", r["name"])):
        check_items.append({"name": r["name"], "when": f"예정 · {md(r['start'])}" if r["start"] else "예정",
                            "tag": "예정", "cls": "t-blu"})
    check_rows = []
    for i, it in enumerate(check_items):
        last = i == len(check_items) - 1
        check_rows.append(f'<div class="c{" last" if last else ""}">{escape(it["name"])}</div>')
        check_rows.append(f'<div class="c st{" last" if last else ""}">{it["when"]}</div>')
        check_rows.append(f'<div class="c bd{" last" if last else ""}"><span class="tag {it["cls"]}">{it["tag"]}</span></div>')

    check_month = planned[0]["start"][5:7].lstrip("0") if planned and planned[0].get("start") else None
    check_sub_bits = []
    if missing:
        check_sub_bits.append(f"실적 미입력 {len(missing)}건")
    if planned:
        check_sub_bits.append(f"{check_month}월 예정 {len(planned)}건" if check_month else f"예정 {len(planned)}건")
    check_sub = " · ".join(check_sub_bits) or "확인이 필요한 과정 없음"

    return {
        "basis_date": datetime.now(KST).strftime("%Y-%m-%d"),
        "total": total,
        "done": len(done),
        "done_rate": num(round(len(done) / total * 100, 1)) if total else "0",
        "people": won(people),
        "people_rows": len(people_rows),
        "budget_rate": num(round(budget_rate, 1)),
        "plan_man": comma(plan / 10000, 1),
        "actual_man": comma(actual / 10000, 1),
        "hours": won(hours, 0),
        "hours_rows": len(hours_rows),
        "cost_per": (comma(round(cost_per / 10000, 1), 1) if cost_per is not None else "입력 대기"),
        "conclusion": conclusion,
        "status_html": status_html,
        "status_data": [s["count"] for s in status],
        "month_data": months,
        "area_rows": "".join(area_rows),
        "sat_avg": (round(mean([r["score"] for r in scored]), 1) if scored else "-"),
        "sat_rows": "".join(sat_rows) or '<div class="c">만족도 입력된 과정 없음</div>',
        "sat_sub": f"완료 {len(done)}건 중 응답 {len(scored)}건",
        "check_rows": "".join(check_rows),
        "check_sub": check_sub,
    }


def js(v):
    return json.dumps(v, ensure_ascii=False)


def render(s: dict) -> str:
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()

    values = {
        "BASIS_DATE": s["basis_date"],
        "CONCLUSION": s["conclusion"],
        "KPI_TOTAL": str(s["total"]),
        "KPI_DONE_RATE": s["done_rate"],
        "KPI_DONE_SUB": f"완료 {s['done']} / 전체 {s['total']}",
        "KPI_PEOPLE": s["people"],
        "KPI_PEOPLE_SUB": f"{s['people_rows']}개 과정 기준",
        "KPI_BUDGET_RATE": s["budget_rate"],
        "KPI_BUDGET_SUB": f"실적 {s['actual_man']}만원<br>계획 {s['plan_man']}만원",
        "KPI_HOURS": s["hours"],
        "KPI_HOURS_SUB": f"{s['hours_rows']}개 과정 기준",
        "KPI_COST_PER": s["cost_per"],
        "KPI_COST_SUB": "예산 실적 ÷ 누적 수강 인원",
        "DONUT_TOTAL": str(s["total"]),
        "STATUS_LIST_HTML": s["status_html"],
        "STATUS_DATA_JS": js(s["status_data"]),
        "MONTH_DONE_JS": js([m["done"] for m in s["month_data"]]),
        "MONTH_REST_JS": js([m["total"] - m["done"] for m in s["month_data"]]),
        "MONTH_TOTAL_JS": js([m["total"] for m in s["month_data"]]),
        "MONTH_YMAX": str(max(max(m["total"] for m in s["month_data"]) * 1.25, 4).__ceil__()),
        "AREA_ROWS_HTML": s["area_rows"],
        "SAT_AVG": str(s["sat_avg"]),
        "SAT_SUB": s["sat_sub"],
        "SAT_ROWS_HTML": s["sat_rows"],
        "CHECK_SUB": s["check_sub"],
        "CHECK_ROWS_HTML": s["check_rows"],
    }
    for k, v in values.items():
        html = html.replace("{{" + k + "}}", str(v))

    leftover = sorted(set(re.findall(r"\{\{[A-Z_]+\}\}", html)))
    if leftover:
        raise SystemExit(f"채우지 못한 자리표시자: {leftover}")
    return html


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture")
    ap.add_argument("--out", default=OUTPUT)
    args = ap.parse_args()

    if args.fixture:
        with open(args.fixture, encoding="utf-8") as f:
            rows = json.load(f)["rows"]
    else:
        token = os.environ.get("NOTION_TOKEN", "").strip()
        if not token:
            raise SystemExit("NOTION_TOKEN 환경변수가 없습니다.")
        rows = [normalize(p) for p in notion_query_all(token, DB_ID)]

    if not rows:
        raise SystemExit("연간교육현황에서 읽은 과정이 0건입니다.")

    stats = compute(rows)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(render(stats))

    os.makedirs(os.path.dirname(DATA_OUT), exist_ok=True)
    with open(DATA_OUT, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print(f"index.html 생성 완료 — 기준일 {stats['basis_date']}, 과정 {stats['total']}개, "
          f"완료 {stats['done']}개")


if __name__ == "__main__":
    main()
