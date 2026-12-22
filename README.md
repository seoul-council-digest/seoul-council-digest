# 서울 25개 구의회 5분발언·조례 모음

서울 25개 구의회의 최근 30일 5분 자유발언과 25개 구가 공포한 조례를 날마다 모아 `docs/`에 정적 웹페이지로 만든다. 구의원이 휴대폰의 ChatGPT에게 이 페이지를 읽혀 "다른 구는 요즘 무슨 발언을 했나", "다른 구가 새로 만들었는데 우리 구에는 없는 조례가 뭔가"를 묻게 하려는 자료다. API 키는 쓰지 않는다.

## 모으는 것

| 무엇 | 스크립트 | 출처 | 결과 |
|---|---|---|---|
| 5분 자유발언 | `speeches/collect.py --start --end` | 각 구의회 회의록 사이트(목록은 `speeches/sites.csv`), 국회도서관 CLIK(교차 확인만) | `output/speeches_<날짜>.csv`, `speeches_status_<날짜>.csv` |
| 조례 제정·개정·폐지 | `ordinances/collect.py --from --to` | 자치법규정보시스템 ELIS 최근 제·개정 목록(주), 국가법령정보센터 공포법규 목록(보조, 공포번호) | `output/ordinances_<날짜>.csv`, `ordinances_rules_`, `ordinances_groups_`, `ordinances_status_` |
| 구별 현행 조례·규칙 목록 | `ordinances/current.py` | ELIS 자치단체별 자치법규 > 현행 자치법규 | `output/current_ordinances.csv`, `current_ordinances_status.csv` |
| 새로 만든 조례가 없는 구 | `ordinances/gaps.py` (사이트 만들 때 함께 돈다) | 위 두 결과 | `docs/ordinance_gaps.csv` |

새 조례가 없는 구를 가리는 방법: 최근 30일에 제정된 조례 이름에서 `서울특별시 ○○구`를 떼고 띄어쓰기를 뺀 뒤 각 구의 현행 조례 목록과 똑같으면 **정확**, `에 관한`·`등에 관한`과 끝의 `지원·운영·설치·기본·활성화` 같은 꼬리말까지 떼고 같으면 **비슷**, 둘 다 아니면 **없음**이다. 이름만 견주므로 같은 내용을 다른 이름으로 둔 구는 없음으로 나올 수 있다.

## 페이지

- `docs/index.html` 첫 화면(안내와 링크)
- `docs/speeches.html` 5분 자유발언
- `docs/ordinances.html` 다른 구가 새로 만든 조례와 아직 없는 구, 구별로 보기, 제정·개정 전체 목록
- `docs/all.html` 두 쪽을 한 쪽에 모은 것
- `docs/kit/` 강의 자료(웹자보 키트, 지침 문구). 빌드는 이 폴더가 있으면 건드리지 않는다
- 같은 내용의 CSV가 `docs/`에 고정 이름으로 있다. 발췌는 300자를 넘지 않는다. 자바스크립트는 쓰지 않는다

## 언제 도나

`run_daily.sh`가 한국 시간 기준 최근 30일을 모으고 페이지를 만든다. GitHub Actions(`.github/workflows/daily.yml`)가 매일 06:37(한국 시간)에 돌리고 `output/`과 `docs/`를 커밋한다. 현행 조례 목록은 천천히 바뀌므로 월요일에만 25개 구를 모두 새로 받고, 다른 날에는 7일이 넘었거나 지난번에 실패한 구만 받는다.

수동 실행(Actions 화면의 Run workflow)에서 `only`에 `강남구,구로구`처럼 구 이름을 넣으면 그 구의 5분발언만 시험으로 모아 로그에 보여 주고 커밋하지 않는다. 비워 두면 전체를 돌리고 커밋한다.

모든 사이트에 요청 사이 1초 이상 쉬고, 보통 브라우저와 같은 User-Agent를 쓴다(조례 공포 목록 수집기는 자체 이름 UA).

## 실패하면 어떻게 보이나

- 5분발언은 `speeches_status`의 `수집 성공 여부`가 `성공`이 아닌 구, 조례는 `ordinances_status`의 ELIS 또는 law.go.kr 상태가 `ok`가 아닌 구를 실패로 본다. 수집기가 통째로 멈춰 상태 파일이 없으면 25개 구 모두 실패로 본다.
- 실패한 구는 `fallback.py`가 `output/last_good/`에 남겨 둔 그 구의 마지막 성공 자료로 채운다. 표의 `자료 상태` 칸과 상태 표에 `수집 실패(어제 자료)`(이틀 넘으면 날짜)가 찍히고, 페이지 위쪽에 빨간 줄로 실패한 구를 적는다. 마지막 성공 자료도 없으면 `수집 실패(이전 자료 없음)`.
- 현행 조례 목록을 받지 못한 구는 이전 목록을 그대로 쓰고 `current_ordinances_status.csv`의 `상태`가 `실패`가 된다. 조례 쪽에 "이전 목록으로 비교한 구"로 적는다.
- 7일 넘은 날짜별 CSV는 파일 이름의 날짜를 보고 지운다.

## 해외 IP 점검

GitHub Actions는 미국 IP에서 돈다. 공공기관 사이트 일부는 해외 접속을 막을 수 있어서, Actions가 돌 때마다 `check_hosts.py`가 아래 28개 호스트의 첫 화면을 열어 HTTP 상태·걸린 시간·Cloudflare 여부·차단 문구를 로그와 `output/hosts_check.csv`에 남긴다. 2026-12-22 한국 IP에서는 28곳 모두 200이었고 Cloudflare나 차단 안내는 보이지 않았다.

www.elis.go.kr, www.law.go.kr, clik.nanet.go.kr, bookcouncil.jongno.go.kr, council.junggu.seoul.kr, www.yscl.go.kr, sdcouncil.sd.go.kr, council.gwangjin.go.kr, council.ddm.go.kr, council.jungnang.go.kr, www.sbc.go.kr, council.gangbuk.go.kr, www.council-dobong.seoul.kr, council.nowon.kr, council.ep.go.kr, ams.sdmcouncil.go.kr, council.mapo.seoul.kr, www.ycc.go.kr, gsc.gangseo.seoul.kr, www.guroc.go.kr, council.geumcheon.go.kr, www.ydpc.go.kr, assembly.dongjak.go.kr, www.ga21c.seoul.kr, sdc.seoul.kr, www.gncouncil.go.kr, council.songpa.go.kr, council.gangdong.go.kr

## 직접 돌리기

```
pip install -r requirements.txt
./run_daily.sh
```
