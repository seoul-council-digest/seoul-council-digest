#!/usr/bin/env python3
"""docs/의 CSV를 ChatGPT 프로젝트에 올릴 텍스트 파일 두 개로 묶는다.

  docs/files/조례 동향 자료.txt   조례 동향 프로젝트용 (최근 30일 조례 · 여러 구가 손본 조례 · 새 조례 구별 판정)
  docs/files/5분발언 자료.txt     5분발언 소재 프로젝트용 (최근 30일 · 최근 90일 발언 · 구별 수집 상태)

맨 위 [지침] 구역은 tools/guides/의 글이고, 그 아래 구역마다 [구역 이름] 줄 다음에 탭으로 나눈 표가 온다(첫 줄이 칸 이름).

휴대폰에서 웹 페이지를 열지 못할 때 쓰도록 만든다. build_site.py 다음에 돈다.
"""
import argparse, csv, os, re
from datetime import date, datetime, timedelta, timezone


DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
GUIDES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "guides")  # build_kit.py가 지침 문구.md에서 옮긴다
KST = timezone(timedelta(hours=9))


def read(name):
    p = os.path.join(DOCS, name)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Doc:
    def __init__(self):
        self.parts = []

    def rules(self, name):
        """파일 맨 위 [지침] 구역. 의원이 지침을 따로 붙여 넣지 않아도 되게 파일 안에 넣는다."""
        p = os.path.join(GUIDES, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                self.parts.append("[지침] ChatGPT는 이 구역을 먼저 읽고 그대로 따른다\n" + f.read().strip())

    def guide(self, lines):
        self.parts.append("[안내]\n" + "\n".join(lines))

    def table(self, title, rows, cols):
        clean = lambda v: " ".join(str(v or "").split())
        out = [f"[{title}] {len(rows)}줄", "\t".join(cols)]
        out += ["\t".join(clean(r.get(c, "")) for c in cols) for r in rows]
        self.parts.append("\n".join(out))

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n\n".join(self.parts) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    now = datetime.now(KST)
    start, end = a.start, a.end
    upd = f"{now:%Y-%m-%d %H:%M}"
    page = os.path.join(DOCS, "ordinances.html")
    if os.path.exists(page):  # 페이지에 찍힌 갱신 시각과 범위를 그대로 쓴다
        m = re.search(r"마지막 갱신: ([0-9-]+ [0-9:]+).*?범위: ([0-9-]+) ~ ([0-9-]+)", open(page, encoding="utf-8").read())
        if m:
            upd = m.group(1)
            start, end = start or m.group(2), end or m.group(3)
    end = end or now.date().isoformat()
    start = start or (date.fromisoformat(end) - timedelta(days=30)).isoformat()
    out = os.path.join(DOCS, "files")
    os.makedirs(out, exist_ok=True)
    stamp = f"갱신 {upd} (한국 시간) · 수집 {start} ~ {end} (최근 30일)"

    # 조례
    od = read("ordinances.csv")
    od.sort(key=lambda r: (r.get("공포일자", ""), r.get("구", "")), reverse=True)
    groups = read("ordinances_groups.csv")
    groups.sort(key=lambda r: (-int(r.get("구 수") or 0), r.get("정규화명", "")))
    gaps = read("ordinance_gaps.csv")
    kinds = {}
    for r in od:
        kinds[r.get("제개정구분", "")] = kinds.get(r.get("제개정구분", ""), 0) + 1
    new = kinds.get("제정", 0)
    rev = kinds.get("일부개정", 0) + kinds.get("전부개정", 0)
    wb = Doc()
    wb.rules("조례 동향 자료.txt")
    wb.guide([
        "서울 25개 구 조례 동향 자료",
        stamp,
        f"최근 30일 공포 {len(od)}건: 새로 만든 조례(제정) {new}건 · 고친 조례(일부개정 {kinds.get('일부개정', 0)} · 전부개정 {kinds.get('전부개정', 0)}) {rev}건 · 없앤 조례(폐지) {kinds.get('폐지', 0)}건",
        "",
        "구역 설명",
        "- 최근 30일 조례 구역: 25개 구가 최근 30일에 공포한 조례 전부. 제개정구분 칸이 제정(새로 만든 조례), 일부개정·전부개정(고친 조례), 폐지(없앤 조례)를 가른다.",
        "- 여러 구가 손본 조례 구역: 같은 이름의 조례를 같은 구분으로 손본 구가 둘 이상인 것. 구 수가 많은 순.",
        "- 새 조례 구별 판정 구역: 최근 30일에 제정된 조례마다 25개 구에 같은 조례가 있는지 본 결과. 우리 구 줄만 골라 본다.",
        "  판정 없음: 우리 구 현행 조례에 제목이 닮은 조례도 없다(우리 구에 아직 없는 새 조례).",
        "  판정 확인 필요 · 내용 겹침: 제목이 닮은 조례가 있어 본문을 견주어 봐야 한다. 비슷한 조례명 칸에 우리 구 조례 이름이 있다.",
        "  판정 정확 · 비슷: 우리 구에 이미 같은 조례가 있다.",
        "  판정 만든 구: 그 조례를 만든 구 자신이다.",
        "판정은 제목이 닮은 조례만 본문(제1조 목적과 조 제목)까지 견준 것이라, 제목이 전혀 다른 조례 안에 같은 내용이 있을 수 있다.",
        "",
        "출처: 자치법규정보시스템(ELIS) · 국가법령정보센터 · 각 구의회 사이트. 조례 내용은 원문링크에서 확인한다.",
        "이 파일은 받은 날의 자료다. 한 달이 지나면 자료 페이지에서 새로 받아 프로젝트에 다시 올린다.",
    ])
    wb.table("최근 30일 조례", od, ["구", "조례명(원문)", "제개정구분", "공포일자", "시행일자", "원문링크"])
    wb.table("여러 구가 손본 조례", [g for g in groups if int(g.get("구 수") or 0) >= 2],
          ["정규화명", "제개정구분", "구 수", "구 목록", "최근 공포일"])
    wb.table("새 조례 구별 판정", gaps, ["조례명(정규화)", "만든 구", "공포일", "구", "판정", "비슷한 조례명", "비교 방법", "내용 유사도", "원문링크"])
    wb.save(os.path.join(out, "조례 동향 자료.txt"))

    # 5분발언
    sp = read("speeches.csv")
    sp90 = read("speeches_90.csv")
    st = read("speeches_status.csv")
    for rows in (sp, sp90):
        rows.sort(key=lambda r: (r.get("발언일", ""), r.get("구", "")), reverse=True)
    e_d = date.fromisoformat(end)

    def win(lo, hi):
        a_, b_ = (e_d - timedelta(days=hi)).isoformat(), (e_d - timedelta(days=lo)).isoformat()
        return sum(1 for r in sp90 if a_ < (r.get("발언일") or "") <= b_)
    empty = [r["구"] for r in st if (r.get("수집 성공 여부") != "성공") or r.get("건수") in ("", "0")]
    wb = Doc()
    wb.rules("5분발언 자료.txt")
    wb.guide([
        "서울 25개 구의회 5분 자유발언 자료",
        stamp,
        f"최근 30일 {len(sp)}건 · 최근 90일 {len(sp90)}건 (최근 30일 {win(0, 30)} · 31~60일 전 {win(30, 60)} · 61~90일 전 {win(60, 90)})",
        "최근 30일 발언이 없거나 아직 수집 안 된 구: " + (", ".join(empty) if empty else "없음"),
        "회의록이 늦게 올라와 빠졌을 수 있다. 구별 수집 상태 구역의 비고에 이유가 있다.",
        "",
        "구역 설명",
        "- 최근 30일 발언 구역: 구, 의원, 발언일, 회의, 제목, 발췌, 원문링크. 발췌는 발언 앞부분이다.",
        "- 최근 90일 발언 구역: 같은 칸. 두세 달 치를 볼 때 쓴다.",
        "- 구별 수집 상태 구역: 구마다 수집 성공 여부, 건수, 가장 최근 회의록 날짜, 비고.",
        "",
        "임시회의록은 확정본과 다를 수 있으니 인용할 때는 원문링크에서 확인한다.",
        "이 파일은 받은 날의 자료다. 한 달이 지나면 자료 페이지에서 새로 받아 프로젝트에 다시 올린다.",
    ])
    cols = ["구", "의원", "발언일", "회의(회차·차수)", "제목", "발췌", "원문링크"]
    wb.table("최근 30일 발언", sp, cols)
    wb.table("최근 90일 발언", sp90, cols)
    wb.table("구별 수집 상태", st, ["구", "수집 성공 여부", "건수", "가장 최근 회의록 날짜", "가장 최근 본회의 회의록 날짜", "비고"])
    wb.save(os.path.join(out, "5분발언 자료.txt"))
    print(f"files: 조례 동향 자료.txt ({len(od)}행), 5분발언 자료.txt ({len(sp)}/{len(sp90)}행)")


if __name__ == "__main__":
    main()
