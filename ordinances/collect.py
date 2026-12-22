#!/usr/bin/env python3
"""Collect local ordinances (자치법규) promulgated by Seoul's 25 autonomous districts.

No API key is used. Two public, key-less web sources are combined:

1. PRIMARY  ELIS 자치법규정보시스템 "최근 제·개정 자치법규"
   POST https://www.elis.go.kr/rcntestrevalr/rcntEstrevAlrList
   (session cookie + the CSRF token printed in the page's own form, exactly as a
   browser submits it). Filter: ctpvCd=11 (서울), rvsnYmdFrom/To = 제·개정일(=공포일).
   ELIS is the origin of the data and is updated first. It gives 시행일 but no
   공포번호 in the list; the per-version detail page (GET selectAlrBdtOne) has it.
2. SECONDARY law.go.kr "최신자치법규 > 공포법규" (GET https://www.law.go.kr/ordinScNw.do,
   server-rendered HTML), filtered per district and sorted by 공포일자 desc.
   It mirrors ELIS with a lag of a few days but carries 공포번호. Used to fill
   공포번호 and to add rows ELIS lacks (e.g. amendments made by another
   ordinance's 부칙). Rows are matched on (구, name without spaces, 공포일자).

Usage:
    python3 collect.py --from 2026-11-22 --to 2026-12-22 [--outdir ../output]

Outputs (date = today), all UTF-8 with BOM for Excel:
    ordinances_YYYY-MM-DD.csv          조례 rows (the target)
    ordinances_rules_YYYY-MM-DD.csv    규칙·의회규칙·훈령·예규 rows (same columns + 법규종류)
    ordinances_groups_YYYY-MM-DD.csv   조례 grouped by normalized name + 제개정구분
    ordinances_status_YYYY-MM-DD.csv   per-district counts and source status
"""
import argparse
import collections
import csv
import datetime as dt
import os
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (compatible; local-ordinance-digest/0.1)"
SLEEP = 1.5

ELIS_LIST = "https://www.elis.go.kr/rcntestrevalr/rcntEstrevAlrList"
ELIS_DETAIL = "https://www.elis.go.kr/allalr/selectAlrBdtOne?alrNo={alr}&histNo={hist}&menuNm=main"
ELIS_PAGE = 100

LAW_LIST = "https://www.law.go.kr/ordinScNw.do"
LAW_DETAIL = "https://www.law.go.kr/LSW/ordinInfoP.do?ordinSeq={seq}&gubun={gubun}&conDatGubunCd={cd}"
LAW_PAGE = 150
SEOUL_CD = "6110000"

# law.go.kr 기관코드 from https://www.law.go.kr/AreaListR.do?keyCd=6110000 (checked 2026-12-22)
DISTRICTS = [
    ("종로구", "3000000"), ("중구", "3010000"), ("용산구", "3020000"), ("성동구", "3030000"),
    ("광진구", "3040000"), ("동대문구", "3050000"), ("중랑구", "3060000"), ("성북구", "3070000"),
    ("강북구", "3080000"), ("도봉구", "3090000"), ("노원구", "3100000"), ("은평구", "3110000"),
    ("서대문구", "3120000"), ("마포구", "3130000"), ("양천구", "3140000"), ("강서구", "3150000"),
    ("구로구", "3160000"), ("금천구", "3170000"), ("영등포구", "3180000"), ("동작구", "3190000"),
    ("관악구", "3200000"), ("서초구", "3210000"), ("강남구", "3220000"), ("송파구", "3230000"),
    ("강동구", "3240000"),
]
GU_ORDER = [g for g, _ in DISTRICTS]

KIND_MAP = {"전문개정": "전부개정"}
DATE_RE = re.compile(r"(\d{4})[.\-]\s*(\d{1,2})[.\-]\s*(\d{1,2})")
MIDDOT_RE = re.compile(r"[·•∙⋅･・]")
ELIS_STATUS_PREFIX = re.compile(r"^(현|예|폐|한|연)\s+")
LAW_ONCLICK = re.compile(r"ordinInfPop\('(\d+)'\s*,\s*'(\w+)'\s*,\s*'(\w*)'")
ELIS_ONCLICK = re.compile(r"fnSrchDtls\('(\d+)'\s*,\s*'(\d+)'\)")
ELIS_HIST = re.compile(r"\[시행\s*(\d{4}\.\d{2}\.\d{2})\]\s*\(\s*([^)]+?)\s*\)\s*(\d{4}\.\d{2}\.\d{2})\s*(\S+)\s*제\s*(\d+)\s*호")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def parse_date(text):
    m = DATE_RE.search(text or "")
    return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def clean_name(name):
    s = re.sub(r"\s+", " ", name).strip()
    return MIDDOT_RE.sub("ㆍ", s)


def normalize_name(name, gu):
    """Drop the leading '서울특별시 ○○구 ' prefix.

    When the district name is glued to the next word it is kept as '구…', so that
    '서울특별시 서초구의회 …' → '구의회 …' and '서울특별시 은평구립합창단 …' → '구립합창단 …'.
    """
    s = clean_name(name)
    m = re.match(r"^(?:서울특별시|서울시)?\s*" + re.escape(gu[:-1]) + r"구", s)
    if m:
        rest = s[m.end():]
        s = rest.lstrip() if (not rest or rest[0] == " ") else "구" + rest
    return s.strip()


def nospace(s):
    return re.sub(r"\s+", "", clean_name(s))


def get_with_retry(session, method, url, **kw):
    last = None
    for attempt in range(3):
        try:
            r = session.request(method, url, timeout=60, **kw)
            r.raise_for_status()
            if "서비스 이용에 불편을 드려서 죄송합니다" in r.text:
                raise RuntimeError("law.go.kr error page")
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(SLEEP * (attempt + 2))
    raise RuntimeError(f"{url}: {last}")


# ---------------------------------------------------------------- ELIS (primary)
def elis_collect(session, d_from, d_to):
    r = get_with_retry(session, "GET", ELIS_LIST)
    m = re.search(r'name="_csrf"[^>]*value="([^"]+)"', r.text)
    if not m:
        raise RuntimeError("ELIS: CSRF token not found in form")
    token = m.group(1)
    rows, expected = [], None
    for pg in range(1, 200):
        time.sleep(SLEEP)
        data = dict(_csrf=token, curPage=pg, sortSe="", sortType="", alrNo="", histNo="",
                    menuNm="rcntEstrev", ctpvCd="11", sggCd="", ordnRuleSe="",
                    rvsnYmdFrom=d_from.isoformat(), rvsnYmdTo=d_to.isoformat(),
                    enfcYmdFrom="", enfcYmdTo="", srchKwd="", pageSize=ELIS_PAGE)
        r = get_with_retry(session, "POST", ELIS_LIST, data=data, headers={"Referer": ELIS_LIST})
        soup = BeautifulSoup(r.text, "html.parser")
        cnt = soup.find("input", id="listCnt")
        expected = int(cnt.get("value") or 0) if cnt else None
        page_rows = []
        for table in soup.select("table"):
            heads = [th.get_text(strip=True) for th in table.select("thead th")]
            if "제·개정일" not in heads:
                continue
            idx = {h: i for i, h in enumerate(heads)}
            for tr in table.select("tbody tr"):
                tds = tr.select("td")
                if len(tds) < len(heads):
                    continue
                cell = lambda h: tds[idx[h]].get_text(" ", strip=True)  # noqa: E731
                alr = hist = ""
                for a in tr.select("a"):
                    mm = ELIS_ONCLICK.search(a.get("onclick") or "")
                    if mm:
                        alr, hist = mm.group(1), mm.group(2)
                        break
                raw = cell("법규명")
                page_rows.append(dict(
                    기관=cell("자치단체"), 법규명=ELIS_STATUS_PREFIX.sub("", raw).strip(),
                    공포일자=parse_date(cell("제·개정일")), 시행일자=parse_date(cell("시행일")),
                    제개정구분=KIND_MAP.get(cell("제·개정구분"), cell("제·개정구분")),
                    종류=cell("법규구분"), alrNo=alr, histNo=hist))
        rows += page_rows
        log(f"ELIS page {pg}: {len(page_rows)} rows (listCnt={expected})")
        if len(page_rows) < ELIS_PAGE or (expected is not None and len(rows) >= expected):
            break
    if expected is not None and len(rows) != expected:
        raise RuntimeError(f"ELIS: collected {len(rows)} rows but listCnt={expected}")
    return rows, expected


def elis_hist_numbers(session, alr, hist):
    """Return [(시행일, 구분, 공포일, 종류, 번호)] from an ELIS detail page's 연혁 block."""
    time.sleep(SLEEP)
    r = get_with_retry(session, "GET", ELIS_DETAIL.format(alr=alr, hist=hist))
    text = BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True)
    out = []
    for m in ELIS_HIST.finditer(text):
        out.append((parse_date(m.group(1)), m.group(2).strip(), parse_date(m.group(3)), m.group(4), m.group(5)))
    return out


# ------------------------------------------------------------ law.go.kr (secondary)
def law_parse(html):
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for table in soup.select("div.listTable table"):
        heads = [th.get_text(strip=True) for th in table.select("thead th")]
        if "공포일자" not in heads:
            continue
        idx = {h: i for i, h in enumerate(heads)}
        for tr in table.select("tbody tr"):
            tds = tr.select("td")
            if len(tds) < len(heads):
                continue
            cell = lambda h: tds[idx[h]].get_text(" ", strip=True)  # noqa: E731
            link = ""
            for a in tr.select("a"):
                m = LAW_ONCLICK.search(a.get("onclick") or "")
                if m:
                    link = LAW_DETAIL.format(seq=m.group(1), gubun=m.group(2), cd=m.group(3) or "0")
                    break
            rows.append(dict(기관=cell("자치단체"), 법규명=cell("법규명"), 종류=cell("종류"),
                             공포번호=cell("공포번호"), 공포일자=parse_date(cell("공포일자")),
                             제개정구분=KIND_MAP.get(cell("제정·개정구분"), cell("제정·개정구분")), 링크=link))
    return rows


def law_collect_district(session, gu, org_cd, d_from, d_to):
    out, newest = [], None
    for pg in range(1, 21):
        time.sleep(SLEEP)
        params = dict(menuId=3, subMenuId=35, tabMenuId=161, tabMenuIdx=1, section="ordinNm",
                      outmax=LAW_PAGE, pg=pg, selSort="20desc", ordinAreaCd=SEOUL_CD, orgAreaCd=org_cd)
        rows = law_parse(get_with_retry(session, "GET", LAW_LIST, params=params).text)
        if not rows:
            break
        for r in rows:
            d = r["공포일자"]
            if d is None or r["기관"] != f"서울특별시 {gu}":
                continue
            newest = newest or d
            if d_from <= d <= d_to:
                out.append(r)
        last = rows[-1]["공포일자"]
        if (last and last < d_from) or len(rows) < LAW_PAGE:
            break
    return out, newest


# ---------------------------------------------------------------------- groups
GROUP_COLS = ["정규화명", "제개정구분", "구 수", "구 목록", "최근 공포일"]


def make_groups(csv_rows):
    """Group output-format 조례 rows by (normalized name w/o spaces, 제개정구분)."""
    groups = collections.defaultdict(list)
    for r in csv_rows:
        groups[(nospace(r["조례명(정규화)"]), r["제개정구분"])].append(r)
    grows = []
    for (_, kind), rs in groups.items():
        gus = sorted({r["구"] for r in rs}, key=GU_ORDER.index)
        grows.append({"정규화명": collections.Counter(r["조례명(정규화)"] for r in rs).most_common(1)[0][0],
                      "제개정구분": kind, "구 수": len(gus), "구 목록": ", ".join(gus),
                      "최근 공포일": max(r["공포일자"] for r in rs)})
    grows.sort(key=lambda g: (-g["구 수"], g["정규화명"]))
    return grows


# ----------------------------------------------------------------------- merge
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="d_from", required=True)
    ap.add_argument("--to", dest="d_to", required=True)
    ap.add_argument("--outdir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "output"))
    a = ap.parse_args()
    d_from, d_to = dt.date.fromisoformat(a.d_from), dt.date.fromisoformat(a.d_to)
    today = dt.date.today().isoformat()
    os.makedirs(a.outdir, exist_ok=True)
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})

    # ELIS
    elis_ok, elis_err, elis_rows = True, "", []
    try:
        raw, _ = elis_collect(s, d_from, d_to)
        for r in raw:
            gu = r["기관"].replace("서울특별시", "").strip()
            if gu in GU_ORDER:  # drops 서울특별시 본청
                r["구"] = gu
                elis_rows.append(r)
    except Exception as e:  # noqa: BLE001
        elis_ok, elis_err = False, str(e)
        log("ELIS FAILED:", e)
    if d_from.year < dt.date.today().year:
        log("WARNING: ELIS '최근 제·개정' list appeared to cover only the current year when tested; "
            "rows before Jan 1 may come only from law.go.kr.")

    # law.go.kr
    law_rows, law_status = [], {}
    for gu, cd in DISTRICTS:
        try:
            rows, newest = law_collect_district(s, gu, cd, d_from, d_to)
            for r in rows:
                r["구"] = gu
            law_rows += rows
            law_status[gu] = ("ok", newest, "")
        except Exception as e:  # noqa: BLE001
            law_status[gu] = ("error", None, str(e))
        log(f"law.go.kr {gu}: {law_status[gu][0]} {sum(1 for r in law_rows if r['구'] == gu)} rows")

    # match law.go.kr rows onto ELIS rows by (구, name w/o spaces, 공포일자)
    key = lambda r: (r["구"], nospace(r["법규명"]), r["공포일자"])  # noqa: E731
    elis_by_key = collections.defaultdict(list)
    for r in elis_rows:
        elis_by_key[key(r)].append(r)
    law_by_key = collections.defaultdict(list)
    for r in law_rows:
        law_by_key[key(r)].append(r)

    merged = []
    for k, es in elis_by_key.items():
        ls = law_by_key.get(k, [])
        for e in es:
            e.update(공포번호="", 법제처링크="", 출처="ELIS")
        if len(es) == 1 and len(ls) == 1:
            es[0].update(공포번호=ls[0]["공포번호"], 법제처링크=ls[0]["링크"], 출처="ELIS+law.go.kr")
        else:
            # ambiguous or unmatched: read 공포번호 from the ELIS 연혁 block, matched on (시행일, 공포일)
            try:
                hist = elis_hist_numbers(s, es[0]["alrNo"], es[0]["histNo"]) if es[0]["alrNo"] else []
            except Exception as ex:  # noqa: BLE001
                hist = []
                log("detail failed", k, ex)
            # the page repeats the current version's header, so dedupe numbers
            by_dates = collections.defaultdict(set)
            for h in hist:
                by_dates[(h[0], h[2])].add(int(h[4]))
            same = collections.defaultdict(list)
            for e in sorted(es, key=lambda x: x["histNo"]):
                same[(e["시행일자"], e["공포일자"])].append(e)
            for dk, group in same.items():
                nums = sorted(by_dates.get(dk, ()))
                if len(nums) == len(group):
                    # one number per version; if several share (시행일, 공포일), pair in order
                    # (lower histNo ↔ lower 공포번호) and flag it
                    for e, n in zip(group, nums):
                        e["공포번호"] = f"제{n}호"
                        if len(group) > 1:
                            e["번호추정"] = True
            for e in es:
                for lr in ls:
                    if lr["공포번호"] == e["공포번호"]:
                        e.update(법제처링크=lr["링크"], 출처="ELIS+law.go.kr")
        for e in es:
            e["원문링크"] = ELIS_DETAIL.format(alr=e["alrNo"], hist=e["histNo"]) if e["alrNo"] else e["법제처링크"]
        merged += es
        # law.go.kr rows on this key that matched no ELIS row by 공포번호
        if len(ls) > len(es):
            nums = {e["공포번호"] for e in es}
            for lr in ls:
                if lr["공포번호"] not in nums:
                    merged.append(dict(lr, 시행일자=None, 원문링크=lr["링크"], 법제처링크=lr["링크"], 출처="law.go.kr only"))
    for k, ls in law_by_key.items():
        if k not in elis_by_key:
            for lr in ls:
                merged.append(dict(lr, 시행일자=None, 원문링크=lr["링크"], 법제처링크=lr["링크"], 출처="law.go.kr only"))

    for r in merged:
        r["조례명"] = clean_name(r["법규명"])
        r["정규화명"] = normalize_name(r["법규명"], r["구"])
    merged.sort(key=lambda r: (GU_ORDER.index(r["구"]), r["공포일자"], r["공포번호"], r["조례명"]))

    cols = ["구", "조례명(원문)", "조례명(정규화)", "제개정구분", "공포일자", "공포번호", "원문링크",
            "시행일자", "출처", "법제처링크"]

    def row_out(r):
        return {"구": r["구"], "조례명(원문)": r["조례명"], "조례명(정규화)": r["정규화명"],
                "제개정구분": r["제개정구분"], "공포일자": r["공포일자"].isoformat(), "공포번호": r["공포번호"],
                "원문링크": r["원문링크"], "시행일자": r["시행일자"].isoformat() if r.get("시행일자") else "",
                "출처": r["출처"] + (" (공포번호 순서 추정)" if r.get("번호추정") else ""),
                "법제처링크": r.get("법제처링크", "")}

    ords = [r for r in merged if r["종류"] == "조례"]
    others = [r for r in merged if r["종류"] != "조례"]

    def write(name, fields, rows):
        with open(os.path.join(a.outdir, name), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    write(f"ordinances_{today}.csv", cols, [row_out(r) for r in ords])
    write(f"ordinances_rules_{today}.csv", cols + ["법규종류"], [dict(row_out(r), 법규종류=r["종류"]) for r in others])

    grows = make_groups([row_out(r) for r in ords])
    write(f"ordinances_groups_{today}.csv", GROUP_COLS, grows)

    status = []
    for gu, _ in DISTRICTS:
        st, newest, err = law_status[gu]
        e_gu = [r for r in elis_rows if r["구"] == gu]
        status.append({"구": gu,
                       "조례": sum(1 for r in ords if r["구"] == gu),
                       "기타법규": sum(1 for r in others if r["구"] == gu),
                       "ELIS상태": "ok" if elis_ok else "error", "ELIS행": len(e_gu),
                       "law.go.kr상태": st, "law.go.kr행": sum(1 for r in law_rows if r["구"] == gu),
                       "law.go.kr목록최신공포일": newest.isoformat() if newest else "",
                       "비고": (elis_err + " " + err).strip()})
    write(f"ordinances_status_{today}.csv", list(status[0].keys()), status)

    log(f"조례 {len(ords)} rows (출처: {dict(collections.Counter(r['출처'] for r in ords))}), "
        f"기타 {len(others)} rows, groups {len(grows)}, 공포번호 missing {sum(1 for r in ords if not r['공포번호'])}, "
        f"ELIS {'ok' if elis_ok else 'FAILED'}, law.go.kr errors {sum(1 for v in law_status.values() if v[0] != 'ok')}")


if __name__ == "__main__":
    main()
