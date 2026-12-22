#!/usr/bin/env python3
"""Download the list of currently effective 자치법규 for each of Seoul's 25 districts.

Source: ELIS 자치법규정보시스템 > 자치단체별 자치법규 > 현행 자치법규
    POST https://www.elis.go.kr/locgovalr/locgovSeAlrList
    (session cookie + the page's own CSRF token, exactly as the browser form submits it)
    ctpvCd=11 (서울), sggCd=<ELIS 시군구 코드>, ordnRuleSe=00 (조례) / 01 (규칙)
No API key. The list marks each row 현 (시행 중) or 예 (공포됐으나 시행 예정); both count
as "this 구 has this ordinance".

The list changes slowly, so this runs weekly. With --skip-if-fresh N only districts whose
last successful download is older than N days (or failed) are fetched again; the other
districts keep their previous rows. A district that fails also keeps its previous rows.

Usage:
    python3 current.py [--kinds 조례,규칙] [--only 종로구,중구] [--skip-if-fresh 7]

Outputs (fixed names, UTF-8 with BOM):
    output/current_ordinances.csv         구, 조례명(원문), 조례명(정규화), 법규구분, 상태, 최종 제·개정일, ...
    output/current_ordinances_status.csv  구, 상태, 수집일, 조례 수, 규칙 수, 비고
"""
import argparse
import csv
import datetime as dt
import os
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import ELIS_DETAIL, GU_ORDER, clean_name, nospace, normalize_name  # noqa: E402

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
SLEEP = 1.2
PAGE = 100
LIST_URL = "https://www.elis.go.kr/locgovalr/locgovSeAlrList"
FIRST_URL = "https://www.elis.go.kr/locgovalr/locgovClAlrList"
SGG_URL = "https://www.elis.go.kr/allalr/selectSggList"
KIND_CODE = {"조례": "00", "규칙": "01"}
ONCLICK = re.compile(r"fnSrchDtls\('(\d+)'\s*,\s*'(\d+)'")

# ELIS 시군구 코드 (from /allalr/selectSggList ctpvCd=11, checked 2026-12-22). Re-read at run time.
SGG_FALLBACK = {
    "종로구": "110", "중구": "140", "용산구": "170", "성동구": "200", "광진구": "215", "동대문구": "230",
    "중랑구": "260", "성북구": "290", "강북구": "300", "도봉구": "320", "노원구": "350", "은평구": "380",
    "서대문구": "410", "마포구": "440", "양천구": "470", "강서구": "500", "구로구": "530", "금천구": "545",
    "영등포구": "560", "동작구": "590", "관악구": "620", "서초구": "650", "강남구": "680", "송파구": "710",
    "강동구": "740",
}

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(os.path.dirname(HERE), "output")
COLS = ["구", "조례명(원문)", "조례명(정규화)", "법규구분", "상태", "최종 제·개정일", "최종 제·개정구분",
        "소관부서", "링크"]
SCOLS = ["구", "상태", "수집일", "조례 수", "규칙 수", "비고"]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


class Elis:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
        self.token = None
        self._last = 0.0

    def _wait(self):
        d = time.time() - self._last
        if d < SLEEP:
            time.sleep(SLEEP - d)
        self._last = time.time()

    def req(self, method, url, **kw):
        last = None
        for attempt in range(3):
            self._wait()
            try:
                r = self.s.request(method, url, timeout=60, **kw)
                r.raise_for_status()
                return r
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"{url}: {last}")

    def open(self):
        r = self.req("GET", FIRST_URL)
        m = re.search(r'name="_csrf"[^>]*value="([^"]+)"', r.text)
        if not m:
            raise RuntimeError("ELIS: CSRF token not found")
        self.token = m.group(1)

    def sgg_codes(self):
        try:
            r = self.req("POST", SGG_URL, data={"ctpvCd": "11"},
                         headers={"X-CSRF-TOKEN": self.token, "X-Requested-With": "XMLHttpRequest",
                                  "Referer": FIRST_URL})
            codes = {x["sggNm"]: x["sggCd"] for x in r.json() if x.get("sggNm") in GU_ORDER}
            if len(codes) == 25:
                return codes
            log(f"sgg list has {len(codes)} districts; using built-in codes")
        except Exception as e:  # noqa: BLE001
            log("sgg list failed, using built-in codes:", e)
        return dict(SGG_FALLBACK)

    def list_kind(self, sgg, kind):
        rows, expected = [], None
        for pg in range(1, 100):
            data = dict(_csrf=self.token, curPage=pg, sortSe="", sortType="", srchTabSeCd="SE",
                        alrNo="", histNo="", menuNm="locgovSe", ctpvCd="11", sggCd=sgg,
                        ordnRuleSe=KIND_CODE[kind], srchKwd="", pageSize=PAGE)
            r = self.req("POST", LIST_URL, data=data, headers={"Referer": LIST_URL})
            soup = BeautifulSoup(r.text, "html.parser")
            cnt = soup.find("input", id="listCnt")
            expected = int(cnt.get("value") or 0) if cnt else None
            page_rows = []
            for table in soup.select("table"):
                heads = [th.get_text(strip=True) for th in table.select("thead th")]
                if "제·개정일" not in heads or "법규명" not in heads:
                    continue
                idx = {h: i for i, h in enumerate(heads)}
                for tr in table.select("tbody tr"):
                    tds = tr.select("td")
                    if len(tds) < len(heads):
                        continue
                    a = tds[idx["법규명"]].find("a")
                    tag = tds[idx["법규명"]].select_one("span.tagset")
                    alr = hist = ""
                    m = ONCLICK.search((a.get("onclick") if a else "") or "")
                    if m:
                        alr, hist = m.group(1), m.group(2)
                    name = (a.get_text(" ", strip=True) if a else tds[idx["법규명"]].get_text(" ", strip=True))
                    page_rows.append(dict(
                        tag=tag.get_text(strip=True) if tag else "", name=name,
                        date=tds[idx["제·개정일"]].get_text(strip=True),
                        kind=tds[idx["제·개정구분"]].get_text(strip=True) if "제·개정구분" in idx else "",
                        rule=tds[idx["법규구분"]].get_text(strip=True) if "법규구분" in idx else kind,
                        dept=tds[idx["소관부서"]].get_text(" ", strip=True) if "소관부서" in idx else "",
                        alr=alr, hist=hist))
            rows += page_rows
            if len(page_rows) < PAGE or (expected is not None and len(rows) >= expected):
                break
        if expected is None:
            raise RuntimeError("ELIS: listCnt not found (page layout changed or blocked)")
        if len(rows) != expected:
            raise RuntimeError(f"ELIS: got {len(rows)} rows but listCnt={expected}")
        return rows


def to_output(gu, raw):
    """One row per (alrNo, name). Name/link from the 현 row if any; 최종 제·개정일 = newest date seen."""
    groups = {}
    for r in raw:
        if r["tag"] and r["tag"] not in ("현", "예"):
            continue  # only 현행/시행예정 belong in this list
        name = clean_name(r["name"])
        groups.setdefault((r["alr"] or name, nospace(name)), []).append(dict(r, name=name))
    out = []
    for rs in groups.values():
        rep = next((r for r in rs if r["tag"] == "현"), rs[0])
        newest = max(rs, key=lambda r: r["date"])
        out.append({"구": gu, "조례명(원문)": rep["name"], "조례명(정규화)": normalize_name(rep["name"], gu),
                    "법규구분": rep["rule"], "상태": "현행" if rep["tag"] == "현" else "시행예정",
                    "최종 제·개정일": newest["date"], "최종 제·개정구분": newest["kind"], "소관부서": rep["dept"],
                    "링크": ELIS_DETAIL.format(alr=rep["alr"], hist=rep["hist"]) if rep["alr"] else ""})
    return out


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kinds", default="조례,규칙", help="조례 and/or 규칙")
    ap.add_argument("--only", default="", help="comma-separated 구 names")
    ap.add_argument("--skip-if-fresh", type=int, default=0,
                    help="skip districts whose last successful download is newer than N days")
    ap.add_argument("--outdir", default=OUT_DIR)
    a = ap.parse_args()
    kinds = [k.strip() for k in a.kinds.split(",") if k.strip() in KIND_CODE]
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    os.makedirs(a.outdir, exist_ok=True)
    p_rows = os.path.join(a.outdir, "current_ordinances.csv")
    p_stat = os.path.join(a.outdir, "current_ordinances_status.csv")
    today = dt.date.today()

    old_rows = read_csv(p_rows)
    old_stat = {r["구"]: r for r in read_csv(p_stat)}
    targets = []
    for gu in GU_ORDER:
        if only and gu not in only:
            continue
        st = old_stat.get(gu)
        if a.skip_if_fresh and st and st.get("상태") == "성공" and st.get("수집일"):
            age = (today - dt.date.fromisoformat(st["수집일"])).days
            if age < a.skip_if_fresh:
                continue
        targets.append(gu)
    if not targets:
        log(f"current list is fresh (< {a.skip_if_fresh} days) for all districts; nothing to do")
        return 0

    elis = Elis()
    new_rows, new_stat = {}, {}
    try:
        elis.open()
        codes = elis.sgg_codes()
    except Exception as e:  # noqa: BLE001
        log("ELIS open failed:", e)
        codes, open_err = {}, str(e)
    else:
        open_err = ""
    for gu in targets:
        prev = old_stat.get(gu, {})
        try:
            if open_err:
                raise RuntimeError(open_err)
            rows, counts = [], {}
            for k in kinds:
                raw = elis.list_kind(codes[gu], k)
                out = to_output(gu, raw)
                counts[k] = len(out)
                rows += out
            new_rows[gu] = rows
            new_stat[gu] = {"구": gu, "상태": "성공", "수집일": today.isoformat(),
                            "조례 수": counts.get("조례", ""), "규칙 수": counts.get("규칙", ""), "비고": ""}
            log(f"{gu}: 조례 {counts.get('조례', '-')} 규칙 {counts.get('규칙', '-')}")
        except Exception as e:  # noqa: BLE001
            kept = prev.get("수집일", "")
            new_stat[gu] = {"구": gu, "상태": "실패", "수집일": kept,
                            "조례 수": prev.get("조례 수", ""), "규칙 수": prev.get("규칙 수", ""),
                            "비고": (f"이번 수집 실패, {kept} 목록 유지: " if kept else "이번 수집 실패, 이전 목록 없음: ")
                            + str(e)[:160]}
            log(f"{gu}: FAILED {e}")

    rows = []
    for gu in GU_ORDER:
        if gu in new_rows:
            rows += new_rows[gu]
        else:
            rows += [r for r in old_rows if r.get("구") == gu]
    rows.sort(key=lambda r: (GU_ORDER.index(r["구"]), r["법규구분"] != "조례", r["조례명(정규화)"]))
    stat = [new_stat.get(gu) or old_stat.get(gu) or {"구": gu, "상태": "미수집"} for gu in GU_ORDER]
    write_csv(p_rows, COLS, rows)
    write_csv(p_stat, SCOLS, stat)
    fails = [s["구"] for s in stat if s.get("상태") != "성공"]
    log(f"wrote {p_rows}: {len(rows)} rows; failed/missing: {fails or 'none'}")
    return 1 if any(new_stat[g]["상태"] != "성공" for g in targets) else 0


if __name__ == "__main__":
    sys.exit(main())
