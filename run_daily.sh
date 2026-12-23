#!/usr/bin/env bash
# 최근 30일(한국 시간 기준)을 모아 docs/ 페이지를 만든다.
# 수집기 하나가 실패해도 멈추지 않는다. 실패한 구는 fallback.py가 마지막 성공 자료로 채운다.
set -u
export TZ=Asia/Seoul
END=$(date +%Y-%m-%d)
START=$(python3 -c "import datetime as d;print((d.date.today()-d.timedelta(days=30)).isoformat())")
cd "$(dirname "$0")"

python3 ordinances/collect.py --from "$START" --to "$END" || echo "조례 수집 실패 또는 일부 실패"
python3 speeches/collect.py --start "$START" --end "$END" || echo "5분발언 수집 실패 또는 일부 실패"

# 구별 현행 조례 목록: 월요일엔 25개 구 전부, 다른 날엔 7일 넘었거나 지난번에 실패한 구만 받는다
if [ "$(date +%u)" = "1" ]; then
  python3 ordinances/current.py || echo "현행 조례 목록 일부 실패(이전 목록 유지)"
else
  python3 ordinances/current.py --skip-if-fresh 7 || echo "현행 조례 목록 일부 실패(이전 목록 유지)"
fi

# 실패한 구는 어제(마지막 성공) 자료로 채우고, 7일 넘은 날짜별 CSV는 파일 이름의 날짜로 지운다
# (Actions에서는 체크아웃 때 수정 시각이 바뀌어 find -mtime 으로는 지워지지 않는다)
python3 fallback.py --start "$START" --end "$END" --keep-days 7 || echo "fallback 실패"
# 조례 본문(제1조 목적·조 제목)은 필요한 것만 받는다: 새 조례, 그리고 구마다 그 새 조례와
# 제목이 닮은 현행 조례 몇 개. 현행 조례를 통째로 받지 않는다(받은 것은 다시 받지 않는다)
python3 ordinances/texts.py --limit 300 || echo "조례 본문 받기 일부 실패"
# 5분발언은 최근 90일까지 쌓아 둔다(speeches_90.html). 매일 받는 것은 30일 그대로
python3 speeches/archive.py --end "$END" --keep-days 90 || echo "5분발언 90일 모음 실패"
python3 build_site.py --start "$START" --end "$END"
# ChatGPT 프로젝트에 올릴 엑셀 파일(조례 동향 · 5분발언 소재)
python3 tools/build_files.py || echo "엑셀 파일 만들기 실패"
