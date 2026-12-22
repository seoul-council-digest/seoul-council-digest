#!/usr/bin/env python3
"""다른 구가 새로 만든(제정) 조례와, 그 조례가 아직 없는 구를 찾는다.

입력: output/ordinances_<날짜>.csv (최근 30일 제·개정), output/current_ordinances.csv (구별 현행 목록)
판정 (현행 목록의 '조례'만 비교):
    정확  정규화한 이름(서울특별시 ○○구 접두를 뗀 이름)이 띄어쓰기를 빼고 똑같다
    비슷  loose_key()가 같다: 구 이름·'서울특별시'·'에 관한/등에 관한/에 대한'·가운뎃점을 지우고,
          끝의 '조례'와 '지원·운영·설치·설치 및 운영·기본·활성화·진흥·육성·촉진·증진·관리' 같은 꼬리말을 뗀 뒤 비교
    없음  둘 다 아니다
    만든 구  이번 기간에 이 조례를 제정한 구

Usage: python3 gaps.py [--outdir ../output]   → output/ordinance_gaps.csv (구별 판정 한 줄씩)
"""
import argparse
import csv
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import GU_ORDER, nospace  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(os.path.dirname(HERE), "output")

GU_RE = re.compile("|".join(sorted((re.escape(g) for g in GU_ORDER), key=len, reverse=True)))
PARTICLE_RE = re.compile(r"등에관한|에관한|등에대한|에대한")
PUNCT_RE = re.compile(r"[ㆍ·•∙⋅･・,()\[\]「」『』\"'\-]")
TAILS = ["설치및운영", "설치ㆍ운영", "설치운영", "운영및지원", "지원및운영", "육성및지원", "지원및육성",
         "활성화", "기본", "지원", "운영", "설치", "진흥", "육성", "촉진", "증진", "관리", "및", "등", "의"]
METHOD_LINE = ("판정 방법: 최근 30일에 제정된 조례 이름에서 '서울특별시 ○○구'를 떼고 띄어쓰기를 뺀 뒤 "
               "각 구의 현행 조례 목록(자치법규정보시스템)과 똑같으면 정확, "
               "'에 관한'·'등에 관한'과 끝의 '지원·운영·설치·기본·활성화' 같은 꼬리말까지 떼고 같으면 비슷, "
               "둘 다 아니면 없음으로 표시한다. 이름만 비교하므로 내용이 같은 조례를 다른 이름으로 둔 구는 없음으로 나올 수 있다.")


def loose_key(name):
    s = nospace(name)
    s = s.replace("서울특별시", "").replace("서울시", "")
    s = GU_RE.sub("구", s)
    s = PUNCT_RE.sub("", s)
    s = PARTICLE_RE.sub("", s)
    if s.endswith("조례"):
        s = s[:-2]
    changed = True
    while changed:
        changed = False
        for t in TAILS:
            if s.endswith(t) and len(s) - len(t) >= 2:
                s = s[: -len(t)]
                changed = True
    return s


def read_csv(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def latest(outdir, prefix):
    files = sorted(glob.glob(os.path.join(outdir, f"{prefix}_????-??-??.csv")))
    return files[-1] if files else None


def compute(ordinance_rows, current_rows, current_status):
    """Return (groups, per_gu_rows).

    groups: one dict per newly enacted ordinance name, with 판정 per 구.
    per_gu_rows: flat rows (조례명, 만든 구, 공포일, 구, 판정, 비슷한 조례명, 링크) for CSV.
    """
    have_list = {s["구"] for s in current_status if s.get("수집일")}
    exact, loose = {}, {}
    for r in current_rows:
        if r.get("법규구분") != "조례":
            continue
        gu = r["구"]
        exact.setdefault(gu, set()).add(nospace(r["조례명(정규화)"]))
        loose.setdefault(gu, {}).setdefault(loose_key(r["조례명(정규화)"]), r["조례명(정규화)"])

    new = {}
    for r in ordinance_rows:
        if r.get("제개정구분") != "제정":
            continue
        k = nospace(r["조례명(정규화)"])
        g = new.setdefault(k, {"조례명": r["조례명(정규화)"], "만든 구": [], "공포일": r["공포일자"],
                               "링크": r.get("원문링크", ""), "자료 상태": ""})
        if r["구"] not in g["만든 구"]:
            g["만든 구"].append(r["구"])
        g["공포일"] = max(g["공포일"], r["공포일자"])
        if r.get("자료 상태"):
            g["자료 상태"] = r["자료 상태"]

    groups, flat = [], []
    for k, g in new.items():
        lk = loose_key(g["조례명"])
        verdict = {}
        for gu in GU_ORDER:
            if gu in g["만든 구"]:
                verdict[gu] = ("만든 구", "")
            elif gu not in have_list:
                verdict[gu] = ("목록 없음", "")
            elif k in exact.get(gu, ()):
                verdict[gu] = ("정확", "")
            elif lk in loose.get(gu, {}):
                verdict[gu] = ("비슷", loose[gu][lk])
            else:
                verdict[gu] = ("없음", "")
        g = dict(g, 만든구=", ".join(sorted(g["만든 구"], key=GU_ORDER.index)), 판정=verdict)
        g["정확"] = [gu for gu in GU_ORDER if verdict[gu][0] == "정확"]
        g["비슷"] = [(gu, verdict[gu][1]) for gu in GU_ORDER if verdict[gu][0] == "비슷"]
        g["없음"] = [gu for gu in GU_ORDER if verdict[gu][0] == "없음"]
        g["목록 없음"] = [gu for gu in GU_ORDER if verdict[gu][0] == "목록 없음"]
        groups.append(g)
        for gu in GU_ORDER:
            flat.append({"조례명(정규화)": g["조례명"], "만든 구": g["만든구"], "공포일": g["공포일"],
                         "구": gu, "판정": verdict[gu][0], "비슷한 조례명": verdict[gu][1], "원문링크": g["링크"]})
    groups.sort(key=lambda g: g["공포일"], reverse=True)
    return groups, flat


FLAT_COLS = ["조례명(정규화)", "만든 구", "공포일", "구", "판정", "비슷한 조례명", "원문링크"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=OUT_DIR)
    a = ap.parse_args()
    groups, flat = compute(read_csv(latest(a.outdir, "ordinances")),
                           read_csv(os.path.join(a.outdir, "current_ordinances.csv")),
                           read_csv(os.path.join(a.outdir, "current_ordinances_status.csv")))
    with open(os.path.join(a.outdir, "ordinance_gaps.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FLAT_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(flat)
    for g in groups:
        print(g["공포일"], g["만든구"], g["조례명"], "| 정확", len(g["정확"]), "비슷", len(g["비슷"]),
              "없음", len(g["없음"]), "목록없음", len(g["목록 없음"]))


if __name__ == "__main__":
    main()
