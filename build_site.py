"""output/ 의 최신 CSV를 읽어 docs/ 에 공개 페이지를 만든다.

docs/index.html        첫 화면(안내와 링크만)
docs/speeches.html     5분 자유발언
docs/ordinances.html   조례 요약(새로 만든 조례 · 여러 구가 함께 손본 조례 · 구별 쪽 목록). ChatGPT가 한 번에 읽는 크기
docs/ordinances_all.html  조례 전체(없는 구 목록 · 구별 표 · 공포 전체 목록)
docs/gu/<영문>.html    구 하나의 쪽: 우리 구에 아직 없는 새 조례, 우리 구 최근 공포 조례
docs/all.html          5분발언과 조례 전체를 한 쪽에 모은 것
docs/*.csv             같은 내용의 CSV(고정 이름)
docs/kit/              강의 자료 쪽(다른 작업이 채운다. 여기서는 없을 때만 빈 틀을 만든다)

ChatGPT가 휴대폰에서 열어 읽기 쉽게 자바스크립트 없이 단순한 표만 쓴다.
"""
import argparse
import csv
import glob
import html
import os
import shutil
import sys
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "output")
DOCS = os.path.join(ROOT, "docs")
KST = timezone(timedelta(hours=9))
sys.path.insert(0, os.path.join(ROOT, "ordinances"))
from collect import GU_ORDER  # noqa: E402
import gaps  # noqa: E402

EXCERPT_MAX = 300
SLUG = {"종로구": "jongno", "중구": "jung", "용산구": "yongsan", "성동구": "seongdong", "광진구": "gwangjin",
        "동대문구": "dongdaemun", "중랑구": "jungnang", "성북구": "seongbuk", "강북구": "gangbuk", "도봉구": "dobong",
        "노원구": "nowon", "은평구": "eunpyeong", "서대문구": "seodaemun", "마포구": "mapo", "양천구": "yangcheon",
        "강서구": "gangseo", "구로구": "guro", "금천구": "geumcheon", "영등포구": "yeongdeungpo", "동작구": "dongjak",
        "관악구": "gwanak", "서초구": "seocho", "강남구": "gangnam", "송파구": "songpa", "강동구": "gangdong"}
MARK = "자료 상태"


def latest(prefix):
    files = sorted(glob.glob(os.path.join(OUT, f"{prefix}_????-??-??.csv")))
    return files[-1] if files else None


def read(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


WIDE = {"발췌", "관련 조문", "본문이 겹치는 조례가 있는 구", "본문 확인 필요", "조례명(원문)", "조례명", "비고", "구 목록", "정규화명", "없는 구", "이미 있는 구", "비슷한 조례가 있는 구",
        "아직 없는 새 조례", "비슷한 것은 있음", "제목"}
e = html.escape


def table(rows, cols, link_cols=()):
    cls = lambda c: ' class="w"' if c in WIDE else ""  # noqa: E731
    out = ["<table>", "<tr>" + "".join(f"<th{cls(c)}>{e(c)}</th>" for c in cols) + "</tr>"]
    for r in rows:
        cells = []
        for c in cols:
            v = str(r.get(c, "") or "")
            if c in link_cols and v.startswith("http"):
                cells.append(f'<td class="u"><a href="{e(v)}">{e(v)}</a></td>')
            else:
                cells.append(f"<td{cls(c)}>{e(v)}</td>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    if not rows:
        out.append(f'<tr><td colspan="{len(cols)}">해당 없음</td></tr>')
    out.append("</table>")
    return "\n".join(out)


def cut(s, n=EXCERPT_MAX):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


CSS = """body{font-family:-apple-system,'Pretendard','Apple SD Gothic Neo',sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;line-height:1.55;color:#111}
table{border-collapse:collapse;width:100%;font-size:14px;margin:8px 0 28px}
th,td{border:1px solid #ccc;padding:6px 8px;vertical-align:top;text-align:left;white-space:nowrap}
th{background:#f2f4f8}
th.w,td.w{white-space:normal;min-width:7em}
td{word-break:keep-all;overflow-wrap:anywhere}
h2{margin-top:40px}
.note{color:#555;font-size:14px}
.fail{color:#b00020}
td.u{white-space:normal;word-break:break-all;font-size:12px;min-width:12em}"""


def page(title, intro, body, stamp, base=""):
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<style>
{CSS}
</style></head><body>
<p class="note"><a href="{base}index.html">처음으로</a> · <a href="{base}speeches.html">5분 자유발언</a> · <a href="{base}ordinances.html">조례</a> · <a href="{base}kit/">강의 자료</a></p>
<h1>{e(title)}</h1>
<p class="note">{stamp}</p>
<p>{intro}</p>
{body}
</body></html>
"""


def speeches_section(sp, sp_status, h="h2"):
    cols = ["구", "의원", "발언일", "회의(회차·차수)", "제목", "발췌", "원문링크"]
    if any(r.get(MARK) for r in sp):
        cols.append(MARK)
    bad = [r for r in sp_status if r.get("수집 성공 여부") != "성공" or r.get("건수") == "0"]
    fail = [r["구"] for r in sp_status if r.get("수집 성공 여부") != "성공"]
    fail_line = (f'<p class="fail">이번에 수집하지 못한 구: {e(", ".join(fail))}. 표에는 마지막으로 성공한 날의 자료를 넣고 '
                 f'{MARK} 칸에 표시했다.</p>' if fail else "")
    return f"""{fail_line}
<{h}>5분 자유발언 ({len(sp)}건)</{h}>
<p class="note">최근 발언이 위. 발췌는 인사말을 뺀 앞부분 {EXCERPT_MAX}자까지다.</p>
{table(sp, cols, link_cols=("원문링크",))}
<{h}>발언이 잡히지 않았거나 수집하지 못한 구</{h}>
<p class="note">회의록이 아직 사이트에 올라오지 않았거나 기간 안 본회의에 5분발언이 없던 곳이다. 수집 성공 여부 칸이 수집 실패이면 사이트 접속이나 읽기에 실패한 것이다.</p>
{table(bad, ["구", "수집 성공 여부", "가장 최근 본회의 회의록 날짜", "자료 기준일", "비고"])}"""


def gaps_section(groups, cur_status, h="h2"):
    no_list = [s["구"] for s in cur_status if not s.get("수집일")] or ([] if cur_status else ["25개 구 전부"])
    stale = [f'{s["구"]}({s["수집일"]})' for s in cur_status if s.get("상태") == "실패" and s.get("수집일")]
    dates = sorted({s["수집일"] for s in cur_status if s.get("수집일")})
    rows = []
    for g in groups:
        rows.append({"조례명": g["조례명"], "만든 구": g["만든구"], "공포일": g["공포일"],
                     "없는 구 수": len(g["없음"]), "없는 구": ", ".join(g["없음"]),
                     "이미 있는 구": ", ".join(g["정확"]),
                     "비슷한 조례가 있는 구": ", ".join(f"{gu}({nm})" for gu, nm in g["비슷"]),
                     "본문 확인 필요": ", ".join(f"{gu}({nm})" for gu, nm in g["확인 필요"]),
                     "원문링크": g["링크"], MARK: g.get("자료 상태", "")})
    per_gu = []
    for gu in GU_ORDER:
        miss = [f'{g["조례명"]}({g["만든구"]})' for g in groups if g["판정"][gu][0] == "없음"]
        sim = [g["조례명"] for g in groups if g["판정"][gu][0] in ("비슷", "내용 겹침")]
        chk = [g["조례명"] for g in groups if g["판정"][gu][0] == "확인 필요"]
        how = next((g["판정"][gu][2] for g in groups if g["판정"][gu][2]), "이름")
        per_gu.append({"구": gu, "비교 방법": how, "없는 조례 수": len(miss), "아직 없는 새 조례": ", ".join(miss) or "-",
                       "비슷한 것은 있음": ", ".join(sim), "본문 확인 필요": ", ".join(chk)})
    notes = []
    if dates:
        notes.append(f"현행 조례 목록 기준일: {dates[0]}" + (f" ~ {dates[-1]}" if dates[-1] != dates[0] else "")
                     + " (자치법규정보시스템, 매주 월요일 새로 받음)")
    if stale:
        notes.append("이번 주 목록을 받지 못해 이전 목록으로 비교한 구: " + ", ".join(stale))
    if no_list:
        notes.append("현행 목록이 없어 비교하지 못한 구(목록 없음으로 표시): " + ", ".join(no_list))
    cols = ["조례명", "만든 구", "공포일", "없는 구 수", "없는 구", "이미 있는 구", "비슷한 조례가 있는 구", "본문 확인 필요",
            "원문링크"]
    if any(r[MARK] for r in rows):
        cols.append(MARK)
    return f"""<{h}>다른 구가 새로 만든 조례와 아직 없는 구 ({len(groups)}건)</{h}>
<p class="note">{e(gaps.METHOD_LINE)}</p>
<p class="note">{e(" / ".join(notes))}</p>
{table(rows, cols, link_cols=("원문링크",))}
<{h}>구별로 보기: 우리 구에 아직 없는 새 조례</{h}>
<p class="note">괄호 안은 그 조례를 만든 구다. 비슷한 것은 있음 칸은 이름이나 본문이 겹치는 조례가 그 구에 이미 있는 것이다. 본문 확인 필요 칸은 본문이 어느 정도 겹치는 조례가 있어 원문을 견주어 봐야 하는 것이다. 비교 방법이 이름인 구는 본문을 아직 받지 못해 이름만 견주었다.</p>
{table(per_gu, ["구", "비교 방법", "없는 조례 수", "아직 없는 새 조례", "비슷한 것은 있음", "본문 확인 필요"])}"""


def ordinances_section(od, od_groups, od_status, h="h2"):
    counts = {}
    for r in od:
        counts[r["구"]] = counts.get(r["구"], 0) + 1
    fail = [r for r in od_status if r.get("수집 상태", "성공") != "성공"]
    fail_line = (f'<p class="fail">이번에 수집하지 못한 구: {e(", ".join(r["구"] for r in fail))}. '
                 f'표에는 마지막으로 성공한 날의 자료를 넣고 {MARK} 칸에 표시했다.</p>' if fail else "")
    zero = [dict(r, 조례=counts.get(r["구"], 0)) for r in od_status
            if counts.get(r["구"], 0) == 0 or r.get("수집 상태", "성공") != "성공"]
    cols = ["구", "조례명(원문)", "제개정구분", "공포일자", "시행일자", "원문링크"]
    if any(r.get(MARK) for r in od):
        cols.append(MARK)
    return f"""{fail_line}
<{h}>여러 구가 함께 손본 조례 (구 수 순)</{h}>
{table([g for g in od_groups if int(g.get("구 수") or 0) >= 2], ["정규화명", "제개정구분", "구 수", "구 목록", "최근 공포일"])}
<{h}>조례 제정·개정·폐지 전체 목록 ({len(od)}건)</{h}>
<p class="note">최근 공포가 위.</p>
{table(od, cols, link_cols=("원문링크",))}
<{h}>조례 공포가 잡히지 않았거나 수집하지 못한 구</{h}>
{table(zero, ["구", "조례", "수집 상태", "law.go.kr목록최신공포일", "자료 기준일", "비고"])}"""


def ordinances_main(groups, od, od_groups, od_status, cur_status):
    """ChatGPT가 한 번에 읽는 요약 쪽. 구별 자세한 내용은 gu/ 쪽으로 보낸다."""
    fail = [r["구"] for r in od_status if r.get("수집 상태", "성공") != "성공"]
    fail_line = (f'<p class="fail">이번에 수집하지 못한 구: {e(", ".join(fail))}. 마지막으로 성공한 날의 자료를 쓴다.</p>'
                 if fail else "")
    new_rows = [{"조례명": g["조례명"], "만든 구": g["만든구"], "공포일": g["공포일"], "없는 구 수": len(g["없음"]),
                 "원문링크": g["링크"]} for g in groups]
    new_rows.sort(key=lambda r: (-r["없는 구 수"], r["조례명"]))
    links = " · ".join(f'<a href="gu/{SLUG[gu]}.html">{e(gu)}</a>' for gu in GU_ORDER)
    return f"""{fail_line}
<h2>구별 쪽</h2>
<p class="note">우리 구에 아직 없는 새 조례와 우리 구가 최근 공포한 조례는 구별 쪽에 있다.</p>
<p>{links}</p>
<h2>다른 구가 새로 만든 조례 ({len(groups)}건, 없는 구가 많은 순)</h2>
<p class="note">{e(gaps.METHOD_LINE)} 어느 구에 없는지는 구별 쪽과 <a href="ordinances_all.html">조례 전체 쪽</a>에 있다.</p>
{table(new_rows, ["조례명", "만든 구", "공포일", "없는 구 수", "원문링크"], link_cols=("원문링크",))}
<h2>여러 구가 함께 손본 조례 (구 수 순)</h2>
{table([g for g in od_groups if int(g.get("구 수") or 0) >= 2], ["정규화명", "제개정구분", "구 수", "구 목록", "최근 공포일"])}
<p class="note">최근 30일 공포 전체 {len(od)}건은 <a href="ordinances_all.html">조례 전체 쪽</a>에 있다.</p>"""


def gu_page(gu, groups, od, cur_status, stamp):
    miss, sim, chk = [], [], []
    for g in groups:
        kind, name, how, sc = g["판정"][gu]
        rel = " / ".join(g.get("관련", {}).get(gu, []))
        if kind == "없음":
            miss.append({"조례명": g["조례명"], "만든 구": g["만든구"], "공포일": g["공포일"], "관련 조문": rel or "-",
                         "원문링크": g["링크"]})
        elif kind in ("비슷", "내용 겹침"):
            sim.append({"새 조례": g["조례명"], "만든 구": g["만든구"], f"{gu}의 비슷한 조례": name,
                        "겹치는 곳": "이름" if kind == "비슷" else "본문", "원문링크": g["링크"]})
        elif kind == "확인 필요":
            chk.append({"새 조례": g["조례명"], "만든 구": g["만든구"], f"{gu}에서 본문이 가장 가까운 조례": name,
                        "관련 조문": rel or "-", "원문링크": g["링크"]})
    content = any(g["판정"][gu][2] == "이름·내용" for g in groups)
    own = [r for r in od if r.get("구") == gu]
    st = next((s for s in cur_status if s.get("구") == gu), {})
    when = st.get("수집일") or "목록 없음"
    intro = (f"{gu} 쪽이다. 다른 구가 최근 30일에 새로 만든 조례 가운데 {gu}의 현행 조례 목록(자치법규정보시스템, 기준일 {e(when)})에 "
             f"같은 이름이 없는 것과, {gu}가 최근 30일에 공포한 조례를 모았다. {e(gaps.METHOD_LINE)}")
    how_line = (f"{gu}는 현행 조례 본문(제1조 목적과 조 제목)까지 받아 두어 이름과 본문을 함께 견주었다."
                if content else f"{gu}는 본문을 아직 받지 못해 이름만 견주었다. 아직 없는 새 조례에 오른 것도 다른 이름으로 이미 있을 수 있으니 추천하기 전에 현행 목록을 확인한다.")
    body = f"""<p class="note">{e(how_line)}</p>
<h2>{gu}에 아직 없는 새 조례 ({len(miss)}건)</h2>
<p class="note">관련 조문 칸은 이름이 다른 {gu} 조례 안에 이 주제를 다루는 조가 있는 것이다. 조례 하나를 따로 두지는 않았지만 일부는 이미 다룬다.</p>
{table(miss, ["조례명", "만든 구", "공포일", "관련 조문", "원문링크"], link_cols=("원문링크",))}
<h2>본문을 견주어 봐야 하는 것 ({len(chk)}건)</h2>
<p class="note">본문이 어느 정도 겹치는 {gu} 조례가 있다. 있다고도 없다고도 단정하지 않는다. 두 원문을 열어 견주어 본 뒤에 추천한다.</p>
{table(chk, ["새 조례", "만든 구", f"{gu}에서 본문이 가장 가까운 조례", "관련 조문", "원문링크"], link_cols=("원문링크",))}
<h2>비슷한 조례가 {gu}에 이미 있는 것 ({len(sim)}건)</h2>
<p class="note">이름이나 본문이 많이 겹치는 조례가 이미 있다. 이미 있는 것으로 보고 추천하지 않는다.</p>
{table(sim, ["새 조례", "만든 구", f"{gu}의 비슷한 조례", "겹치는 곳", "원문링크"], link_cols=("원문링크",))}
<h2>{gu}가 최근 30일에 공포한 조례 ({len(own)}건)</h2>
{table(own, ["조례명(원문)", "제개정구분", "공포일자", "원문링크"], link_cols=("원문링크",))}"""
    return page(f"{gu} 조례 쪽", intro, body, stamp, base="../")


def write_csv(path, rows, cols=None):
    cols = cols or (list(rows[0].keys()) if rows else [])
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    os.makedirs(DOCS, exist_ok=True)
    now = datetime.now(KST)
    end = a.end or now.date().isoformat()
    start = a.start or (date.fromisoformat(end) - timedelta(days=30)).isoformat()

    sp = read(latest("speeches"))
    sp_status = read(latest("speeches_status"))
    od = read(latest("ordinances"))
    od_groups = read(latest("ordinances_groups"))
    od_status = read(latest("ordinances_status"))
    cur = read(os.path.join(OUT, "current_ordinances.csv"))
    cur_status = read(os.path.join(OUT, "current_ordinances_status.csv"))
    groups, flat = gaps.compute(od, cur, cur_status, read(os.path.join(OUT, "ordinance_texts.csv")))

    sp90 = read(os.path.join(OUT, "speeches_archive.csv"))
    for r in sp + sp90:
        r["발췌"] = cut(r.get("발췌", ""))
    sp90.sort(key=lambda r: (r.get("발언일", ""), r.get("구", "")), reverse=True)
    e_d = date.fromisoformat(end)
    def win(lo, hi):
        a_, b_ = (e_d - timedelta(days=hi)).isoformat(), (e_d - timedelta(days=lo)).isoformat()
        return sum(1 for r in sp90 if a_ < (r.get("발언일") or "") <= b_)
    sp90_start = (e_d - timedelta(days=90)).isoformat()
    sp90_summary = (f'<p>구간별 건수: 최근 30일 {win(0, 30)}건 · 31~60일 전 {win(30, 60)}건 · 61~90일 전 {win(60, 90)}건. '
                    f'발언한 구 {len(set(r["구"] for r in sp90))}곳. 최근 발언이 위.</p>')
    sp.sort(key=lambda r: (r.get("발언일", ""), r.get("구", "")), reverse=True)
    od.sort(key=lambda r: (r.get("공포일자", ""), r.get("구", "")), reverse=True)
    od_groups.sort(key=lambda r: (-int(r.get("구 수") or 0), r.get("정규화명", "")))

    stamp = (f"마지막 갱신: {now:%Y-%m-%d %H:%M} (한국 시간) · 범위: {start} ~ {end} (최근 30일) · "
             "매일 아침 6시 40분쯤 자동으로 새로 모은다.")
    src = "각 구의회 회의록 사이트, 자치법규정보시스템(ELIS), 국가법령정보센터에 공개된 자료를 모은 것이다."
    sp_intro = (f"서울 25개 구의회 본회의 5분 자유발언을 모았다. {src} 칸은 구, 의원, 발언일, 회의, 제목, 발췌, 원문 링크다. "
                "임시회의록은 확정본과 다를 수 있으니 인용할 때는 원문 링크에서 확인한다. 같은 내용 CSV: speeches.csv. "
                "두세 달 치를 보려면 speeches_90.html(최근 90일)을 연다.")
    sp90_intro = (f"서울 25개 구의회 본회의 5분 자유발언 최근 90일({sp90_start} ~ {end}) 모음이다. {src} "
                  "매일 모은 자료를 90일까지 쌓아 둔다. 한 달 치만 볼 때는 speeches.html을 쓴다. 같은 내용 CSV: speeches_90.csv")
    od_intro = (f"서울 25개 구가 최근 30일에 공포한 조례 제정·개정·폐지를 모았다. {src} "
                "다른 구가 새로 만든 조례가 어느 구에 아직 없는지도 함께 적었다. "
                "같은 내용 CSV: ordinances.csv, ordinance_gaps.csv, current_ordinances.csv")

    pages = {
        "speeches.html": page("서울 25개 구의회 5분 자유발언", sp_intro, speeches_section(sp, sp_status), stamp),
        "speeches_90.html": page("서울 25개 구의회 5분 자유발언 (최근 90일)", sp90_intro,
                                 sp90_summary + f"<h2>5분 자유발언 ({len(sp90)}건)</h2>"
                                 + table(sp90, ["구", "의원", "발언일", "회의(회차·차수)", "제목", "발췌", "원문링크"], link_cols=("원문링크",)),
                                 stamp),
        "ordinances.html": page("서울 25개 구 조례 요약", od_intro,
                                ordinances_main(groups, od, od_groups, od_status, cur_status), stamp),
        "ordinances_all.html": page("서울 25개 구 조례 전체", od_intro,
                                    gaps_section(groups, cur_status) + ordinances_section(od, od_groups, od_status), stamp),
        "all.html": page("서울 25개 구의회 5분발언·조례 모음 (한 쪽 전체)", sp_intro + " " + od_intro,
                         "<h2>1. 5분 자유발언</h2>" + speeches_section(sp, sp_status, "h3")
                         + "<h2>2. 조례</h2>" + gaps_section(groups, cur_status, "h3")
                         + ordinances_section(od, od_groups, od_status, "h3"), stamp),
    }
    sp_fail = [r["구"] for r in sp_status if r.get("수집 성공 여부") != "성공"]
    od_fail = [r["구"] for r in od_status if r.get("수집 상태", "성공") != "성공"]
    n_missing = sum(len(g["없음"]) for g in groups)
    status_line = ""
    if sp_fail or od_fail:
        status_line = ('<p class="fail">이번 갱신에서 수집하지 못한 구가 있다. '
                       + (f"5분발언: {e(', '.join(sp_fail))}. " if sp_fail else "")
                       + (f"조례: {e(', '.join(od_fail))}. " if od_fail else "")
                       + "이 구들은 마지막으로 성공한 날의 자료를 보여 준다.</p>")
    pages["index.html"] = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>서울 25개 구의회 5분발언·조례 모음</title>
<style>
{CSS}
li{{margin:6px 0}}
</style></head><body>
<h1>서울 25개 구의회 5분발언·조례 모음</h1>
<p class="note">{stamp}</p>
<p>서울 25개 구의회의 최근 30일 5분 자유발언과 25개 구가 공포한 조례를 날마다 모아 두는 곳이다. {src}
쪽마다 한 주제만 담았으니 필요한 쪽을 열어 읽는다.</p>
{status_line}
<ul>
<li><a href="speeches.html">5분 자유발언</a>: {len(sp)}건 (구·의원·발언일·제목·발췌·원문 링크) · <a href="speeches_90.html">최근 90일</a> {len(sp90)}건</li>
<li><a href="ordinances.html">조례 제정·개정·폐지</a>: {len(od)}건. 이 가운데 새로 만든 조례 {len(groups)}건마다 그 조례가 아직 없는 구를 함께 적었다</li>
<li><a href="kit/">강의 자료</a>: 웹자보 키트, 지침 문구</li>
<li><a href="all.html">한 쪽에 모두 보기</a></li>
</ul>
<p class="note">CSV: <a href="speeches.csv">speeches.csv</a> · <a href="speeches_status.csv">speeches_status.csv</a> ·
<a href="ordinances.csv">ordinances.csv</a> · <a href="ordinances_groups.csv">ordinances_groups.csv</a> ·
<a href="ordinances_status.csv">ordinances_status.csv</a> · <a href="ordinance_gaps.csv">ordinance_gaps.csv</a> ·
<a href="current_ordinances.csv">current_ordinances.csv</a></p>
</body></html>
"""
    for gu in GU_ORDER:
        pages[f"gu/{SLUG[gu]}.html"] = gu_page(gu, groups, od, cur_status, stamp)
    os.makedirs(os.path.join(DOCS, "gu"), exist_ok=True)
    for name, body in pages.items():
        with open(os.path.join(DOCS, name), "w", encoding="utf-8") as f:
            f.write(body)

    with open(os.path.join(DOCS, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-agent: *\nAllow: /\n")
    kit = os.path.join(DOCS, "kit", "index.html")
    if not os.path.exists(kit):  # 다른 작업이 채우는 쪽이라 있으면 건드리지 않는다
        os.makedirs(os.path.dirname(kit), exist_ok=True)
        with open(kit, "w", encoding="utf-8") as f:
            f.write("""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>강의 자료</title></head><body>
<p><a href="../index.html">처음으로</a></p>
<h1>강의 자료</h1>
<h2>웹자보 키트</h2>
<h2>지침 문구</h2>
</body></html>
""")

    # CSV 사본(고정 이름). 5분발언 CSV도 발췌를 웹과 같이 300자 이하로 둔다
    for prefix in ("speeches_status", "ordinances", "ordinances_groups", "ordinances_status"):
        p = latest(prefix)
        if p:
            shutil.copy(p, os.path.join(DOCS, f"{prefix}.csv"))
    if sp:
        write_csv(os.path.join(DOCS, "speeches.csv"), sp)
    if sp90:
        write_csv(os.path.join(DOCS, "speeches_90.csv"), sp90)
    for name in ("current_ordinances.csv", "current_ordinances_status.csv"):
        if os.path.exists(os.path.join(OUT, name)):
            shutil.copy(os.path.join(OUT, name), os.path.join(DOCS, name))
    write_csv(os.path.join(DOCS, "ordinance_gaps.csv"), flat, gaps.FLAT_COLS)
    print("built", DOCS, f"speeches={len(sp)} ordinances={len(od)} new={len(groups)} missing-pairs={n_missing}")


if __name__ == "__main__":
    main()
