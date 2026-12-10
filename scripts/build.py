#!/usr/bin/env python3
"""2026년 교육실적 대시보드 생성기.

노션 '연간교육현황' DB를 읽어 dashboard.template.html 의 자리표시자를 채우고
index.html 을 만든다. 기준일은 실행일(Asia/Seoul)로 매번 갱신한다.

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

DB_ID = "3f2df434-7691-4ef7-a608-4392176f06d4"  # 연간교육현황
NOTION_VERSION = "2022-06-28"
KST = timezone(timedelta(hours=9))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "dashboard.template.html")
OUTPUT = os.path.join(ROOT, "index.html")
DATA_OUT = os.path.join(ROOT, "data", "latest.json")

AREA_ORDER = [
    ("계층교육", "var(--c-layer)"),
    ("AI교육", "var(--c-ai)"),
    ("기술교육", "var(--c-tech)"),
    ("직무교육", "var(--c-job)"),
    ("법정교육", "var(--c-law)"),
]
STATUS_ORDER = [("완료", "#2F6FED"), ("진행", "#16A34A"), ("미실시", "#D8DCE3"), ("예정", "#F3B21B")]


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
    }


def num(x, digits=1):
    """깔끔한 숫자 문자열."""
    if x is None:
        return "-"
    if float(x).is_integer():
        return str(int(x))
    return f"{round(x, digits):g}"


def compute(rows: list[dict]) -> dict:
    total = len(rows)
    done = sum(1 for r in rows if r["status"] == "완료")

    people_rows = [r for r in rows if r["people"] > 0]
    people = sum(r["people"] for r in people_rows)

    # 집행률은 계획·실적이 모두 입력된 과정만으로 계산한다(입력 안 된 과정이 분모를 왜곡하지 않게)
    budget_rows = [r for r in rows if r["plan"] > 0 and r["actual"] > 0]
    plan = sum(r["plan"] for r in budget_rows)
    actual = sum(r["actual"] for r in budget_rows)
    budget_rate = (actual / plan * 100) if plan else 0

    hours_rows = [r for r in rows if r["hours"] > 0]
    hours = sum(r["hours"] for r in rows)

    actual_all = sum(r["actual"] for r in rows)
    cost_per = (actual_all / people) if people else None

    months = []
    for m in range(1, 13):
        sel = [r for r in rows if r["start"] and int(r["start"][5:7]) == m]
        months.append({"m": f"{m}월", "total": len(sel),
                       "done": sum(1 for r in sel if r["status"] == "완료")})

    status = [{"name": name, "count": sum(1 for r in rows if r["status"] == name), "color": color}
              for name, color in STATUS_ORDER]

    areas = []
    for name, color in AREA_ORDER:
        sel = [r for r in rows if r["area"] == name]
        done_n = sum(1 for r in sel if r["status"] == "완료")
        mand = [r for r in sel if r["required"] == "필수"]
        mand_done = sum(1 for r in mand if r["status"] == "완료")
        areas.append({
            "name": name,
            "color": color,
            "total": len(sel),
            "done": done_n,
            "ongoing": sum(1 for r in sel if r["status"] == "진행"),
            "planned": sum(1 for r in sel if r["status"] == "예정"),
            "notyet": sum(1 for r in sel if r["status"] == "미실시"),
            "rate": round(done_n / len(sel) * 100) if sel else 0,
            "mandTotal": len(mand),
            "mandFilled": mand_done,
            "mandPct": round(mand_done / len(mand) * 100, 1) if mand and mand_done else None,
        })

    scored = [r for r in rows if r["score"] is not None and r["status"] == "완료"]
    sat_rows = "".join(
        f"<tr><td>{r['name']}</td><td>{r['area']}</td><td class=\"num\">{num(r['score'])} / 5.0</td></tr>"
        for r in sorted(scored, key=lambda r: -(r["score"] or 0))
    ) or "<tr><td colspan=\"3\" style=\"color:#98A2B3\">만족도 입력된 과정 없음</td></tr>"

    sat_note = (f"✅ <b>완료 {done}개 과정 중 {len(scored)}개 만족도 입력됨.</b>" if scored
                else f"⏳ <b>완료 {done}개 과정 중 만족도 입력된 과정이 없습니다.</b>")
    if len(scored) < done:
        sat_note += f" 나머지 {done - len(scored)}개 과정은 설문 응답 연결 또는 만족도 직접 입력이 필요합니다."

    return {
        "basis_date": datetime.now(KST).strftime("%Y-%m-%d"),
        "total": total,
        "done": done,
        "done_rate": num(round(done / total * 100, 1)) if total else "0",
        "people": num(people),
        "people_foot": ("전체 과정 입력 완료" if len(people_rows) == total
                        else f"⏳ {len(people_rows)}개 과정만 입력됨 · 입력 중"),
        "budget_rate": num(round(budget_rate, 1)),
        "budget_foot": (f"실적 {num(actual/10000)}만원 / 계획 {num(plan/10000)}만원 "
                        f"({len(budget_rows)}/{total} 입력)"),
        "hours": num(hours),
        "hours_foot": ("전체 과정 입력 완료" if len(hours_rows) == total
                       else f"⏳ {len(hours_rows)}개 과정만 입력됨 · 입력 중"),
        "cost_per": (num(round(cost_per / 10000, 1)) if cost_per is not None else "입력 대기"),
        "cost_unit": ("만원" if cost_per is not None else ""),
        "cost_foot": ("예산 실적 ÷ 누적 수강 인원" if cost_per is not None
                      else "수강 인원 전체 입력 후 자동 산출"),
        "month_data": months,
        "status_data": status,
        "area_data": areas,
        "sat_rows": sat_rows,
        "sat_note": sat_note,
        "trend_note": (f"2026년 예산 실적은 현재 <b>{num(actual/10000)}만원"
                       f"(계획 대비 {num(round(budget_rate,1))}%, {len(budget_rows)}개 과정 입력 기준)</b>, "
                       f"총 교육시간은 <b>{num(hours)}h({len(hours_rows)}개 과정 입력 기준)</b>이며, "
                       f"나머지 과정이 입력될수록 자동으로 갱신됩니다."),
    }


def js(v):
    return json.dumps(v, ensure_ascii=False)


def render(s: dict) -> str:
    with open(TEMPLATE, encoding="utf-8") as f:
        html = f.read()

    values = {
        "BASIS_DATE": s["basis_date"],
        "KPI_TOTAL": str(s["total"]),
        "KPI_DONE": str(s["done"]),
        "KPI_DONE_RATE": s["done_rate"],
        "KPI_PEOPLE": s["people"],
        "KPI_PEOPLE_FOOT": s["people_foot"],
        "KPI_BUDGET_RATE": s["budget_rate"],
        "KPI_BUDGET_FOOT": s["budget_foot"],
        "KPI_HOURS": s["hours"],
        "KPI_HOURS_FOOT": s["hours_foot"],
        "KPI_COST_PER": s["cost_per"],
        "KPI_COST_UNIT": s["cost_unit"],
        "KPI_COST_FOOT": s["cost_foot"],
        "MONTH_DATA_JS": js(s["month_data"]),
        "STATUS_DATA_JS": js(s["status_data"]),
        "AREA_DATA_JS": js(s["area_data"]),
        "SATISFACTION_ROWS": s["sat_rows"],
        "SATISFACTION_NOTE": s["sat_note"],
        "TREND_NOTE": s["trend_note"],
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
