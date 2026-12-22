"""5분발언을 최근 90일까지 쌓아 둔다.

매일 수집기는 최근 30일만 받는다. 이 스크립트는 그날 결과(fallback까지 끝난 최신 speeches_*.csv)를
output/speeches_archive.csv 에 합치고, --keep-days(기본 90)일보다 오래된 줄을 뺀다.
같은 발언은 (구, 의원, 발언일, 원문링크)로 한 줄만 남기고, 새로 받은 줄을 우선한다.

  python3 speeches/archive.py --end 2026-12-23
  python3 speeches/archive.py --add path/to/speeches_backfill.csv   # 지난 기간 한 번 채울 때
"""
import argparse, csv, datetime as dt, glob, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output")
ARCH = os.path.join(OUT, "speeches_archive.csv")
COLS = ["구", "의원", "발언일", "회의(회차·차수)", "제목", "발췌", "원문링크", "수집방법", "자료 상태"]


def read(p):
    if not p or not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def latest():
    fs = sorted(f for f in glob.glob(os.path.join(OUT, "speeches_20*.csv")) if "partial" not in f)
    return fs[-1] if fs else None


def key(r):
    return (r.get("구", ""), r.get("의원", ""), r.get("발언일", ""), r.get("원문링크", ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", default=None)
    ap.add_argument("--keep-days", type=int, default=90)
    ap.add_argument("--add", action="append", default=[])
    a = ap.parse_args()
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.today()
    cutoff = (end - dt.timedelta(days=a.keep_days)).isoformat()
    merged = {}
    for r in read(ARCH):
        merged[key(r)] = r
    for p in a.add + [latest()]:
        for r in read(p):
            merged[key(r)] = r
    rows = [r for r in merged.values() if (r.get("발언일") or "") >= cutoff and (r.get("발언일") or "") <= end.isoformat()]
    rows.sort(key=lambda r: (r.get("발언일", ""), r.get("구", "")), reverse=True)
    with open(ARCH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    print(f"archive {len(rows)} rows ({cutoff} ~ {end})")


if __name__ == "__main__":
    main()
