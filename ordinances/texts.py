#!/usr/bin/env python3
"""조례 본문의 앞부분(제1조 목적, 제2조 정의, 조 제목들)을 받아 둔다.

이름만으로는 같은 일을 하는 조례를 알아보지 못한다(예: 양천구 '폐의약품의 처리에 관한 조례'와
강동구 '불용의약품 등의 관리에 관한 조례'). gaps.py가 이 본문으로 내용을 견준다.

받는 곳
    현행 목록(output/current_ordinances.csv)의 조례: ELIS selectAlrBdtOne 페이지
    최근 30일 새 조례(output/ordinances_<날짜>.csv): ELIS 또는 law.go.kr ordinInfoR.do
캐시: output/ordinance_texts.csv (키 = 링크). 링크가 같으면 다시 받지 않는다.
    ELIS 링크에는 연혁 번호(histNo)가 들어 있어 개정되면 링크가 바뀌고 새로 받는다.

Usage:
    python3 texts.py [--only 강동구] [--limit 2000] [--new-only]
        --only     현행 목록에서 이 구들만 받는다(쉼표로 여럿)
        --limit    이번 실행에서 새로 받을 최대 건수(나머지는 다음 실행)
        --new-only 최근 30일 새 조례만 받는다
"""
import argparse
import csv
import glob
import html
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import GU_ORDER  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(os.path.dirname(HERE), "output")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
SLEEP = 1.2
COLS = ["링크", "구", "조례명", "목적", "정의", "조 제목", "받은 날", "상태"]
MAX_PART = 900


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def plain(s):
    s = re.sub(r"<script.*?</script>|<style.*?</style>", " ", s, flags=re.S)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


ART_RE = re.compile(r"제(\d+)조(?:의\d+)?\(([^)]{1,40})\)")


def parse(page):
    """Return (목적, 정의, 조 제목들) from an ELIS or law.go.kr ordinance page."""
    i = page.find('class="cont-area')          # ELIS: 본문 영역
    t = plain(page[i:] if i >= 0 else page)
    # 차례에는 '제1조(목적) 제2조(정의)'처럼 내용 없이 이어진다. 내용이 붙은 제1조를 찾는다.
    start = -1
    for m in re.finditer(r"제1조\(", t):
        nxt = t[m.end(): m.end() + 60]
        if not re.match(r"[^)]{1,40}\)\s*제2조\(", nxt):
            start = m.start()
            break
    if start < 0:
        return "", "", ""
    body = t[start:]
    end = re.search(r"부\s*칙", body)
    if end:
        body = body[: end.start()]
    arts = list(ART_RE.finditer(body))
    titles, seen = [], set()
    for m in arts:
        if m.group(2) not in seen:
            seen.add(m.group(2))
            titles.append(m.group(2))

    def article(n):
        for k, m in enumerate(arts):
            if m.group(1) == str(n):
                stop = arts[k + 1].start() if k + 1 < len(arts) else len(body)
                return body[m.end(): stop].strip()[:MAX_PART]
        return ""
    return article(1), article(2), " · ".join(titles)[:MAX_PART]


def fetch_url(link):
    if "law.go.kr" in link:
        m = re.search(r"ordinSeq=(\d+)", link)
        return f"https://www.law.go.kr/LSW/ordinInfoR.do?ordinSeq={m.group(1)}" if m else link
    return link


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def latest(outdir, prefix):
    files = sorted(glob.glob(os.path.join(outdir, f"{prefix}_????-??-??.csv")))
    return files[-1] if files else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=OUT_DIR)
    ap.add_argument("--only", default="")
    ap.add_argument("--limit", type=int, default=100000)
    ap.add_argument("--new-only", action="store_true")
    a = ap.parse_args()
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    path = os.path.join(a.outdir, "ordinance_texts.csv")
    cache = {r["링크"]: r for r in read_csv(path)}

    todo = []
    for r in read_csv(latest(a.outdir, "ordinances")):          # 새 조례가 먼저
        if r.get("제개정구분") == "제정" and r.get("원문링크"):
            todo.append((r["원문링크"], r["구"], r["조례명(정규화)"]))
    if not a.new_only:
        cur = [r for r in read_csv(os.path.join(a.outdir, "current_ordinances.csv"))
               if r.get("법규구분") == "조례" and r.get("링크") and (not only or r["구"] in only)]
        cur.sort(key=lambda r: GU_ORDER.index(r["구"]) if r["구"] in GU_ORDER else 99)
        todo += [(r["링크"], r["구"], r["조례명(정규화)"]) for r in cur]
    todo = [t for t in dict.fromkeys(todo) if t[0] not in cache or cache[t[0]].get("상태") != "성공"]
    log(f"to fetch: {len(todo)} (limit {a.limit}), cached {len(cache)}")

    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    today = time.strftime("%Y-%m-%d")
    got = fail = 0
    streak = {"elis": 0, "law": 0}
    blocked = set()   # 연달아 실패한 사이트(GitHub Actions에서는 ELIS가 막힌다). 이번 실행에서는 더 묻지 않는다
    for n, (link, gu, name) in enumerate(todo[: a.limit], 1):
        host = "elis" if "elis.go.kr" in link else "law"
        if host in blocked:
            continue
        time.sleep(SLEEP)
        try:
            r = s.get(fetch_url(link), timeout=60)
            r.raise_for_status()
            purpose, define, titles = parse(r.text)
            st = "성공" if purpose else "본문 없음"
        except Exception as e:  # noqa: BLE001
            purpose = define = titles = ""
            st = "실패: " + str(e)[:80]
        if st.startswith("실패"):
            fail += 1
            streak[host] += 1
            if streak[host] >= 8:
                blocked.add(host)
                log(f"{host} 연속 {streak[host]}번 실패, 이번 실행에서는 그만 받는다")
            continue   # 실패는 캐시에 남기지 않는다(다음 실행에서 다시 받는다)
        streak[host] = 0
        cache[link] = {"링크": link, "구": gu, "조례명": name, "목적": purpose, "정의": define,
                       "조 제목": titles, "받은 날": today, "상태": st}
        got += st == "성공"
        if n % 50 == 0:
            write_csv(path, list(cache.values()))
            log(f"{n}/{min(len(todo), a.limit)} ok {got} fail {fail}")
    write_csv(path, list(cache.values()))
    log(f"done: ok {got} fail {fail}, cache {len(cache)}")


if __name__ == "__main__":
    main()
