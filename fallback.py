#!/usr/bin/env python3
"""수집기가 실패한 구는 마지막으로 성공한 자료로 채운다 (run_daily.sh가 수집 직후 부른다).

어떤 구가 실패로 판정되나
    5분발언  speeches_status_<날짜>.csv 의 '수집 성공 여부'가 '성공'이 아닌 구.
             파일 자체가 없으면(수집기가 통째로 멈춤) 25개 구 모두.
    조례     ordinances_status_<날짜>.csv 에서 law.go.kr상태가 'ok'가 아닌 구. 파일이 없으면 25개 구 모두.
             ELIS는 보조 출처다(시행일자·원문 링크). GitHub Actions 서버(해외)에서는 ELIS가 열리지 않으므로
             ELIS가 실패해도 law.go.kr 자료가 있으면 그 구는 성공으로 본다.

실패한 구는 output/last_good/ 에 남겨 둔 그 구의 마지막 성공 자료를 오늘 파일에 넣고
'자료 상태' 칸에 '수집 실패(어제 자료)'처럼 적는다(이틀 이상 지났으면 날짜를 적는다).
이번 기간(--start 이전) 밖으로 나간 줄은 뺀다. 마지막 성공 자료가 없으면 오늘 받은 것을 그대로 두고
'수집 실패(이전 자료 없음)'으로 적는다. 성공한 구는 last_good 을 오늘 자료로 바꾼다.

끝으로 --keep-days 보다 오래된 날짜별 CSV를 지운다(파일 이름의 날짜 기준. GitHub Actions에서는
체크아웃할 때 파일 수정 시각이 바뀌므로 find -mtime 으로는 지워지지 않는다).
"""
import argparse
import csv
import datetime as dt
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "ordinances"))
from collect import GROUP_COLS, GU_ORDER, make_groups  # noqa: E402

OUT = os.path.join(ROOT, "output")
LG = os.path.join(OUT, "last_good")
MARK = "자료 상태"


def read(path):
    if not os.path.exists(path):
        return None, []
    with open(path, encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        return list(rd.fieldnames or []), list(rd)


def write(path, cols, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def label(last_date, today):
    if not last_date:
        return "수집 실패(이전 자료 없음)"
    days = (today - dt.date.fromisoformat(last_date)).days
    if days == 1:
        return "수집 실패(어제 자료)"
    if days <= 0:
        return "수집 실패(오늘 앞선 자료)"
    return f"수집 실패({last_date} 자료)"


def fallback(name, row_files, status_file, ok_fn, status_mark_col, date_col, start, today):
    """row_files: {key: (path, default_cols)}; all share the per-구 fallback decision."""
    s_cols, status = read(status_file)
    status_missing = s_cols is None
    by_gu_status = {r["구"]: r for r in status}
    failed = {gu for gu in GU_ORDER if status_missing or gu not in by_gu_status or not ok_fn(by_gu_status[gu])}

    state_path = os.path.join(LG, f"{name}_state.csv")
    _, state_rows = read(state_path)
    state = {r["구"]: r["수집일"] for r in state_rows}

    used = {}
    for key, (path, default_cols) in row_files.items():
        cols, rows = read(path)
        cols = cols or list(default_cols)
        lg_path = os.path.join(LG, f"{key}.csv")
        lg_cols, lg_rows = read(lg_path)
        lg_by = {}
        for r in lg_rows:
            lg_by.setdefault(r["구"], []).append(r)
        out, new_lg = [], []
        for gu in GU_ORDER:
            today_rows = [r for r in rows if r.get("구") == gu]
            if gu in failed and gu in state:
                old = [dict(r) for r in lg_by.get(gu, []) if (r.get(date_col) or "") >= start.isoformat()]
                for r in old:
                    r[MARK] = label(state[gu], today)
                out += old
                new_lg += lg_by.get(gu, [])
                used[gu] = label(state[gu], today)
            else:
                if gu in failed:
                    for r in today_rows:
                        r[MARK] = label(None, today)
                    used[gu] = label(None, today)
                else:
                    new_lg += [{k: v for k, v in r.items() if k != MARK} for r in today_rows]
                out += today_rows
        out_cols = [c for c in cols if c != MARK] + [MARK]
        write(path, out_cols, out)
        os.makedirs(LG, exist_ok=True)
        write(lg_path, [c for c in cols if c != MARK], new_lg)
        row_files[key] = (path, out, out_cols)

    # status: mark failed 구 and record the date the shown data comes from
    if status_missing:
        s_cols = ["구", status_mark_col, "비고"]
        status = [{"구": gu} for gu in GU_ORDER]
    for r in status:
        gu = r["구"]
        if gu in used:
            r[status_mark_col] = used[gu]
            r["자료 기준일"] = state.get(gu, "")
        else:
            if not r.get(status_mark_col):
                r[status_mark_col] = "성공"
            r["자료 기준일"] = today.isoformat()
    if status_mark_col not in s_cols:
        s_cols.insert(1, status_mark_col)
    s_cols = [c for c in s_cols if c != "자료 기준일"] + ["자료 기준일"]
    write(status_file, s_cols, status)
    for gu in GU_ORDER:
        if gu not in failed:
            state[gu] = today.isoformat()
    write(state_path, ["구", "수집일"], [{"구": gu, "수집일": state[gu]} for gu in GU_ORDER if gu in state])
    print(f"[{name}] 실패 {len(failed)}개 구: {', '.join(sorted(failed, key=GU_ORDER.index)) or '없음'}"
          f"{' (상태 파일 없음)' if status_missing else ''}; 이전 자료로 채움 {len([g for g in used if g in state])}")
    return failed


def prune(keep_days, today):
    cutoff = today - dt.timedelta(days=keep_days)
    n = 0
    for p in glob.glob(os.path.join(OUT, "*_20??-??-??*.csv")):
        m = re.search(r"_(20\d\d-\d\d-\d\d)", os.path.basename(p))
        if m and dt.date.fromisoformat(m.group(1)) < cutoff:
            os.remove(p)
            n += 1
    if n:
        print(f"{keep_days}일 넘은 날짜별 CSV {n}개 삭제")


SPEECH_COLS = ["구", "의원", "발언일", "회의(회차·차수)", "제목", "발췌", "원문링크", "수집방법"]
ORD_COLS = ["구", "조례명(원문)", "조례명(정규화)", "제개정구분", "공포일자", "공포번호", "원문링크",
            "시행일자", "출처", "법제처링크"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True, help="날짜별 파일 이름의 날짜(오늘, 한국 시간)")
    ap.add_argument("--keep-days", type=int, default=7)
    a = ap.parse_args()
    start, today = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    d = today.isoformat()

    fallback("speeches",
             {"speeches": (os.path.join(OUT, f"speeches_{d}.csv"), SPEECH_COLS)},
             os.path.join(OUT, f"speeches_status_{d}.csv"),
             lambda r: r.get("수집 성공 여부") == "성공", "수집 성공 여부", "발언일", start, today)

    files = {"ordinances": (os.path.join(OUT, f"ordinances_{d}.csv"), ORD_COLS),
             "ordinances_rules": (os.path.join(OUT, f"ordinances_rules_{d}.csv"), ORD_COLS + ["법규종류"])}
    fallback("ordinances", files, os.path.join(OUT, f"ordinances_status_{d}.csv"),
             lambda r: r.get("law.go.kr상태") == "ok", "수집 상태", "공포일자",
             start, today)
    # 묶음 표는 채워 넣은 뒤의 조례 목록으로 다시 만든다
    write(os.path.join(OUT, f"ordinances_groups_{d}.csv"), GROUP_COLS, make_groups(files["ordinances"][1]))
    prune(a.keep_days, today)


if __name__ == "__main__":
    main()
