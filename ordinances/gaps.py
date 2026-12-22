#!/usr/bin/env python3
"""다른 구가 새로 만든(제정) 조례와, 그 조례가 아직 없는 구를 찾는다.

입력: output/ordinances_<날짜>.csv (최근 30일 제·개정), output/current_ordinances.csv (구별 현행 목록)
판정 (현행 목록의 '조례'만 비교):
    정확  정규화한 이름(서울특별시 ○○구 접두를 뗀 이름)이 띄어쓰기를 빼고 똑같다
    비슷  loose_key()가 같다: 구 이름·'서울특별시'·'에 관한/등에 관한/에 대한'·가운뎃점을 지우고,
          끝의 '조례'와 '지원·운영·설치·설치 및 운영·기본·활성화·진흥·육성·촉진·증진·관리' 같은 꼬리말을 뗀 뒤 비교
    그 밖에는 제목이 닮은 조례(제목 글자 두 개 묶음 유사도 0.25 이상, 많아야 셋)만 골라 본문을 견준다.
    그 구의 조례 전부를 받지 않는다. 예: 양천구 '폐의약품의 처리에 관한 조례'의 후보는
    강동구 '불용의약품 등의 관리에 관한 조례'(제목 0.26)이고 본문이 0.68로 겹친다.
    내용 겹침  후보와 본문(제1조 목적과 조 제목)이 많이 겹친다 (0.5 이상)
    확인 필요  본문이 어느 정도 겹치거나(0.3 이상) 후보의 본문을 아직 받지 못했다. 있다고도 없다고도 단정하지 않는다
    없음  제목이 닮은 조례가 없거나, 후보 본문이 모두 덜 겹친다
    만든 구  이번 기간에 이 조례를 제정한 구
본문은 output/ordinance_texts.csv(texts.py가 body_links_needed()의 링크만 받는다).

Usage: python3 gaps.py [--outdir ../output]   → output/ordinance_gaps.csv (구별 판정 한 줄씩)
"""
import argparse
import collections
import csv
import glob
import math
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
METHOD_LINE = ("판정 방법: 최근 30일에 제정된 조례를 각 구의 현행 조례 목록(자치법규정보시스템)과 견준다. "
               "이름이 같으면 정확, 꼬리말('에 관한'·'지원'·'운영' 등)을 떼고 같으면 비슷으로 본다. "
               "그 밖에 제목이 닮은 조례가 있으면 그 조례만 본문(제1조 목적과 조 제목)을 열어 견주어, "
               "내용이 많이 겹치면 내용 겹침, 어느 정도 겹치거나 본문을 아직 열지 못했으면 확인 필요로 표시하고 그 구의 조례 이름을 함께 적는다. "
               "제목이 닮은 조례가 없으면 없음이다.")
TITLE_CAND, TITLE_MAX = 0.25, 3          # 제목 유사도가 이 이상인 조례만, 많아야 셋까지 본문을 연다
SIM_SAME, SIM_CHECK = 0.5, 0.3           # 본문 유사도: 내용 겹침 / 확인 필요

GU_WORD_RE = re.compile(r"서울특별시|[가-힣]{1,3}구(?=\s|의|민|청|$)")
BOIL_RE = re.compile(r"이 조례는|목적으로 한다|필요한 사항을 규정함|규정함으로써|으로써|함을|에 관한|에 따른|및|등|조례|목적|정의|"
                     r"위하여|이바지|지원|운영|관리|설치|사항|필요한|규정|이하|라 한다|구청장|구민")
TITLE_STOP_RE = re.compile(r"조례|에관한|등에관한|에대한|및|등|의|지원|운영|설치|관리|조성|진흥|활성화|육성|기본|촉진|증진|위한|구민|서울특별시")


def _title_bigrams(name):
    s = TITLE_STOP_RE.sub("", re.sub(r"[^가-힣A-Za-z0-9]", "", name))
    return collections.Counter(s[i:i + 2] for i in range(len(s) - 1))


def _bigrams(r):
    t = (r["조례명"] + " ") * 3 + r.get("목적", "") + " " + r.get("조 제목", "")
    t = re.sub(r"[^가-힣A-Za-z0-9]", " ", BOIL_RE.sub(" ", GU_WORD_RE.sub(" ", t)))
    c = collections.Counter()
    for w in t.split():
        for i in range(len(w) - 1):
            c[w[i:i + 2]] += 1
    return c


def _tfidf(bag, idf, n):
    v = {k: (1 + math.log(c)) * idf.get(k, math.log(n + 1)) for k, c in bag.items()}
    s = math.sqrt(sum(x * x for x in v.values())) or 1
    return {k: x / s for k, x in v.items()}


def _cos(a, b):
    return sum(a.get(k, 0) * w for k, w in b.items())


class TitleIndex:
    """구별 현행 조례 제목. 새 조례와 제목이 닮은 조례를 고른다(본문을 열 후보)."""

    def __init__(self, current_rows):
        rows = [r for r in current_rows if r.get("법규구분") == "조례"]
        df = collections.Counter()
        for r in rows:
            df.update(set(_title_bigrams(r["조례명(정규화)"])))
        self.n = len(rows) or 1
        self.idf = {k: math.log((self.n + 1) / (v + 1)) for k, v in df.items()}
        self.gu = {}
        for r in rows:
            self.gu.setdefault(r["구"], []).append(
                (r["조례명(정규화)"], r.get("링크", ""), _tfidf(_title_bigrams(r["조례명(정규화)"]), self.idf, self.n)))

    def candidates(self, name, gu):
        v = _tfidf(_title_bigrams(name), self.idf, self.n)
        sc = sorted(((_cos(v, d), nm, link) for nm, link, d in self.gu.get(gu, [])), reverse=True)
        return [c for c in sc[:TITLE_MAX] if c[0] >= TITLE_CAND]


class BodyIndex:
    """받아 둔 본문(output/ordinance_texts.csv). 후보 조례와 새 조례의 본문을 견준다."""

    def __init__(self, text_rows):
        self.by_link = {r["링크"]: r for r in text_rows if r.get("상태") == "성공"}
        bags = [_bigrams(r) for r in self.by_link.values()]
        df = collections.Counter()
        for b in bags:
            df.update(set(b))
        self.n = len(bags) or 1
        self.idf = {k: math.log((self.n + 1) / (v + 1)) for k, v in df.items()}

    def sim(self, link_a, link_b):
        a, b = self.by_link.get(link_a), self.by_link.get(link_b)
        if not a or not b:
            return None
        return _cos(_tfidf(_bigrams(a), self.idf, self.n), _tfidf(_bigrams(b), self.idf, self.n))


def body_links_needed(ordinance_rows, current_rows):
    """본문을 받아야 할 링크: 새 조례 전부 + 구마다 제목이 닮은 후보 조례. texts.py가 쓴다."""
    ti = TitleIndex(current_rows)
    exact = {}
    for r in current_rows:
        if r.get("법규구분") == "조례":
            exact.setdefault(r["구"], set()).add(nospace(r["조례명(정규화)"]))
    out = []
    for r in ordinance_rows:
        if r.get("제개정구분") != "제정":
            continue
        out.append((r.get("원문링크", ""), r["구"], r["조례명(정규화)"]))
        k = nospace(r["조례명(정규화)"])
        for gu in GU_ORDER:
            if gu == r["구"] or k in exact.get(gu, ()):
                continue
            for _, nm, link in ti.candidates(r["조례명(정규화)"], gu):
                out.append((link, gu, nm))
    return [t for t in dict.fromkeys(out) if t[0]]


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


def compute(ordinance_rows, current_rows, current_status, text_rows=()):
    """Return (groups, per_gu_rows).

    groups: one dict per newly enacted ordinance name, with 판정 per 구.
    per_gu_rows: flat rows for CSV.
    판정[gu] = (판정, 그 구의 조례명, 비교 방법, 유사도)
    """
    ti, bi = TitleIndex(current_rows), BodyIndex(text_rows)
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
                verdict[gu] = ("만든 구", "", "", "")
                continue
            if gu not in have_list:
                verdict[gu] = ("목록 없음", "", "", "")
                continue
            if k in exact.get(gu, ()):
                verdict[gu] = ("정확", "", "이름", "")
                continue
            if lk in loose.get(gu, {}):
                verdict[gu] = ("비슷", loose[gu][lk], "이름", "")
                continue
            cands = ti.candidates(g["조례명"], gu)
            if not cands:
                verdict[gu] = ("없음", "", "제목", "")
                continue
            checked = [(bi.sim(g["링크"], link), nm) for _, nm, link in cands]
            seen = [(sc, nm) for sc, nm in checked if sc is not None]
            best = max(seen, default=None)
            if best and best[0] >= SIM_SAME:
                verdict[gu] = ("내용 겹침", best[1], "제목·본문", f"{best[0]:.2f}")
            elif best and best[0] >= SIM_CHECK:
                verdict[gu] = ("확인 필요", best[1], "제목·본문", f"{best[0]:.2f}")
            elif len(seen) < len(checked):
                nm = next(nm for sc, nm in checked if sc is None)
                verdict[gu] = ("확인 필요", nm, "제목(본문 못 엶)", "")
            else:
                verdict[gu] = ("없음", best[1], "제목·본문", f"{best[0]:.2f}")
        g = dict(g, 만든구=", ".join(sorted(g["만든 구"], key=GU_ORDER.index)), 판정=verdict)
        g["정확"] = [gu for gu in GU_ORDER if verdict[gu][0] == "정확"]
        g["비슷"] = [(gu, verdict[gu][1]) for gu in GU_ORDER if verdict[gu][0] in ("비슷", "내용 겹침")]
        g["확인 필요"] = [(gu, verdict[gu][1]) for gu in GU_ORDER if verdict[gu][0] == "확인 필요"]
        g["없음"] = [gu for gu in GU_ORDER if verdict[gu][0] == "없음"]
        g["목록 없음"] = [gu for gu in GU_ORDER if verdict[gu][0] == "목록 없음"]
        groups.append(g)
        for gu in GU_ORDER:
            flat.append({"조례명(정규화)": g["조례명"], "만든 구": g["만든구"], "공포일": g["공포일"],
                         "구": gu, "판정": verdict[gu][0], "비슷한 조례명": verdict[gu][1],
                         "비교 방법": verdict[gu][2], "내용 유사도": verdict[gu][3], "원문링크": g["링크"]})
    groups.sort(key=lambda g: g["공포일"], reverse=True)
    return groups, flat


FLAT_COLS = ["조례명(정규화)", "만든 구", "공포일", "구", "판정", "비슷한 조례명", "비교 방법", "내용 유사도", "원문링크"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=OUT_DIR)
    a = ap.parse_args()
    groups, flat = compute(read_csv(latest(a.outdir, "ordinances")),
                           read_csv(os.path.join(a.outdir, "current_ordinances.csv")),
                           read_csv(os.path.join(a.outdir, "current_ordinances_status.csv")),
                           read_csv(os.path.join(a.outdir, "ordinance_texts.csv")))
    with open(os.path.join(a.outdir, "ordinance_gaps.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FLAT_COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(flat)
    for g in groups:
        print(g["공포일"], g["만든구"], g["조례명"], "| 정확", len(g["정확"]), "비슷", len(g["비슷"]),
              "확인", len(g["확인 필요"]), "없음", len(g["없음"]), "목록없음", len(g["목록 없음"]))


if __name__ == "__main__":
    main()
