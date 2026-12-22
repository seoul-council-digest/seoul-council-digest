#!/usr/bin/env python3
"""다른 구가 새로 만든(제정) 조례와, 그 조례가 아직 없는 구를 찾는다.

입력: output/ordinances_<날짜>.csv (최근 30일 제·개정), output/current_ordinances.csv (구별 현행 목록)
판정 (현행 목록의 '조례'만 비교):
    정확  정규화한 이름(서울특별시 ○○구 접두를 뗀 이름)이 띄어쓰기를 빼고 똑같다
    비슷  loose_key()가 같다: 구 이름·'서울특별시'·'에 관한/등에 관한/에 대한'·가운뎃점을 지우고,
          끝의 '조례'와 '지원·운영·설치·설치 및 운영·기본·활성화·진흥·육성·촉진·증진·관리' 같은 꼬리말을 뗀 뒤 비교
    내용 겹침  이름은 다르지만 본문(제1조 목적과 조 제목)이 많이 겹치는 조례가 있다 (유사도 0.5 이상)
    확인 필요  본문이 어느 정도 겹치는 조례가 있다 (0.3 이상 0.5 미만). 있는 것으로도 없는 것으로도 단정하지 않는다
    없음  위 어느 것도 아니다
    만든 구  이번 기간에 이 조례를 제정한 구
본문 비교는 output/ordinance_texts.csv(texts.py)에 그 구 현행 조례의 본문이 80% 이상 있을 때만 한다.
나머지 구는 이름만 비교한다(비교 방법 칸에 표시).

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
               "본문을 받아 둔 구는 제1조 목적과 조 제목까지 견주어, 이름이 달라도 내용이 많이 겹치면 내용 겹침, "
               "어느 정도 겹치면 확인 필요로 표시하고 그 구의 조례 이름을 함께 적는다. "
               "본문을 아직 받지 못한 구는 이름만 견주므로, 없음이어도 다른 이름으로 같은 조례가 있을 수 있다.")
SIM_SAME, SIM_CHECK, COVER = 0.5, 0.3, 0.8

GU_WORD_RE = re.compile(r"서울특별시|[가-힣]{1,3}구(?=\s|의|민|청|$)")
BOIL_RE = re.compile(r"이 조례는|목적으로 한다|필요한 사항을 규정함|규정함으로써|으로써|함을|에 관한|에 따른|및|등|조례|목적|정의|"
                     r"위하여|이바지|지원|운영|관리|설치|사항|필요한|규정|이하|라 한다|구청장|구민")


def _bigrams(r):
    t = (r["조례명"] + " ") * 3 + r.get("목적", "") + " " + r.get("조 제목", "")
    t = re.sub(r"[^가-힣A-Za-z0-9]", " ", BOIL_RE.sub(" ", GU_WORD_RE.sub(" ", t)))
    c = collections.Counter()
    for w in t.split():
        for i in range(len(w) - 1):
            c[w[i:i + 2]] += 1
    return c


KW_STOP = set("조례 관한 대한 지원 운영 관리 설치 조성 진흥 활성화 예방 구민 주민 소속 공무원 기본 특례 선정 수여 지정 "
              "처리 창출 육성 사업 센터 시설 교육 구의회 안전관리 설립 청소년 장애인 어르신 자문단 위원회 협의회 지원단 "
              "운영위원회 재단 행사".split())


def _keywords(name):
    out = []
    for w in re.split(r"[\sㆍ·()]+", re.sub(r"\(.*?\)", " ", name)):
        w = re.sub(r"(에|의|을|를|에서|으로)$", "", w)
        if len(w) >= 3 and w not in KW_STOP:
            out.append(w)
    return out


class ContentIndex:
    """구별 현행 조례 본문으로 만든 글자 두 개 묶음(bigram) TF-IDF 색인."""

    def __init__(self, text_rows, current_rows):
        ok = [r for r in text_rows if r.get("상태") == "성공"]
        self.by_link = {r["링크"]: r for r in ok}
        cur_links = {}
        for r in current_rows:
            if r.get("법규구분") == "조례":
                cur_links.setdefault(r["구"], set()).add(r.get("링크", ""))
        self.gu, self.clauses = {}, {}
        for gu, links in cur_links.items():
            docs = [self.by_link[l] for l in links if l in self.by_link]
            if not links or len(docs) / len(links) < COVER:
                continue
            bags = [_bigrams(d) for d in docs]
            df = collections.Counter()
            for b in bags:
                df.update(set(b))
            n = len(bags)
            idf = {k: math.log((n + 1) / (v + 1)) for k, v in df.items()}
            self.gu[gu] = (idf, n, [(d["조례명"], self._vec(b, idf, n)) for d, b in zip(docs, bags)])
            self.clauses[gu] = [(d["조례명"], c.strip()) for d in docs for c in d.get("조 제목", "").split("·") if c.strip()]

    @staticmethod
    def _vec(bag, idf, n):
        v = {k: (1 + math.log(c)) * idf.get(k, math.log(n + 1)) for k, c in bag.items()}
        s = math.sqrt(sum(x * x for x in v.values())) or 1
        return {k: x / s for k, x in v.items()}

    def related(self, new_name, gu):
        """이름이 다른 조례 안에 새 조례의 핵심어가 조 제목으로 들어 있는 것. 예: 지능정보화 기본 조례의
        '지능정보서비스 과의존의 예방 및 해소' 조. 핵심어는 세 글자 이상, 한 단어로 쓰인 것만, 한두 조례에만 나오는 것만."""
        out = []
        for k in _keywords(new_name):
            pat = re.compile(r"(?<![가-힣])" + re.escape(k))
            m = [(n, c) for n, c in self.clauses.get(gu, []) if pat.search(c) and k not in n]
            if 1 <= len({n for n, _ in m}) <= 2:
                out += [f"{n} 중 '{c}' 조" for n, c in m if f"{n} 중 '{c}' 조" not in out]
        return out[:3]

    def covers(self, gu):
        return gu in self.gu

    def closest(self, link, gu):
        """(유사도, 조례명) 가장 가까운 것 하나. 새 조례 본문이 없으면 None."""
        r = self.by_link.get(link)
        if not r or gu not in self.gu:
            return None
        idf, n, vecs = self.gu[gu]
        v = self._vec(_bigrams(r), idf, n)
        return max(((sum(v.get(k, 0) * w for k, w in g.items()), nm) for nm, g in vecs), default=None)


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
    idx = ContentIndex(text_rows, current_rows)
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
        verdict, related = {}, {}
        for gu in GU_ORDER:
            how = "이름·내용" if idx.covers(gu) and g["링크"] in idx.by_link else "이름"
            if gu in g["만든 구"]:
                verdict[gu] = ("만든 구", "", "", "")
                continue
            if gu not in have_list:
                verdict[gu] = ("목록 없음", "", "", "")
                continue
            if k in exact.get(gu, ()):
                verdict[gu] = ("정확", "", how, "")
                continue
            near = idx.closest(g["링크"], gu) if how == "이름·내용" else None
            sc = f"{near[0]:.2f}" if near else ""
            if lk in loose.get(gu, {}):
                verdict[gu] = ("비슷", loose[gu][lk], how, sc)
            elif near and near[0] >= SIM_SAME:
                verdict[gu] = ("내용 겹침", near[1], how, sc)
            elif near and near[0] >= SIM_CHECK:
                verdict[gu] = ("확인 필요", near[1], how, sc)
            else:
                verdict[gu] = ("없음", near[1] if near else "", how, sc)
            if how == "이름·내용" and verdict[gu][0] in ("없음", "확인 필요"):
                rel = idx.related(g["조례명"], gu)
                if rel:
                    related[gu] = rel
        g = dict(g, 만든구=", ".join(sorted(g["만든 구"], key=GU_ORDER.index)), 판정=verdict, 관련=related)
        g["정확"] = [gu for gu in GU_ORDER if verdict[gu][0] == "정확"]
        g["비슷"] = [(gu, verdict[gu][1]) for gu in GU_ORDER if verdict[gu][0] in ("비슷", "내용 겹침")]
        g["확인 필요"] = [(gu, verdict[gu][1]) for gu in GU_ORDER if verdict[gu][0] == "확인 필요"]
        g["없음"] = [gu for gu in GU_ORDER if verdict[gu][0] == "없음"]
        g["목록 없음"] = [gu for gu in GU_ORDER if verdict[gu][0] == "목록 없음"]
        groups.append(g)
        for gu in GU_ORDER:
            flat.append({"조례명(정규화)": g["조례명"], "만든 구": g["만든구"], "공포일": g["공포일"],
                         "구": gu, "판정": verdict[gu][0], "비슷한 조례명": verdict[gu][1],
                         "비교 방법": verdict[gu][2], "내용 유사도": verdict[gu][3],
                         "관련 조문": " / ".join(related.get(gu, [])), "원문링크": g["링크"]})
    groups.sort(key=lambda g: g["공포일"], reverse=True)
    return groups, flat


FLAT_COLS = ["조례명(정규화)", "만든 구", "공포일", "구", "판정", "비슷한 조례명", "비교 방법", "내용 유사도", "관련 조문", "원문링크"]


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
