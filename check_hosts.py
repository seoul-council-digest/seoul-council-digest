#!/usr/bin/env python3
"""수집에 쓰는 사이트마다 첫 화면을 한 번씩 열어 보고, 해외 접속 차단 흔적을 찾는다.

GitHub Actions(미국 IP)에서 처음 돌릴 때 어느 사이트가 막히는지 보려는 용도다.
결과: output/hosts_check.csv (호스트, 용도, 주소, HTTP 상태, 걸린 초, 크기, 서버, 차단 의심)
"""
import csv
import os
import re
import sys
import time
from urllib.parse import urlparse

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ROOT = os.path.dirname(os.path.abspath(__file__))
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
FIXED = [
    ("www.elis.go.kr", "조례(주 수집원)·현행 목록", "https://www.elis.go.kr/rcntestrevalr/rcntEstrevAlrList"),
    ("www.law.go.kr", "조례(보조 수집원)", "https://www.law.go.kr/ordinScNw.do?menuId=3&subMenuId=35&tabMenuId=161"),
    ("clik.nanet.go.kr", "5분발언 교차 확인", "https://clik.nanet.go.kr/"),
]
HINTS = re.compile(r"cloudflare|attention required|access denied|forbidden|captcha|해외|overseas|foreign|"
                   r"차단|blocked|not allowed|허용되지 않|비정상적인 접근|접근이 제한|request rejected|"
                   r"web application firewall|waf", re.I)


def targets():
    out = list(FIXED)
    with open(os.path.join(ROOT, "speeches", "sites.csv"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            out.append((urlparse(r["회의록 URL"]).hostname, f"{r['구']}의회 회의록", r["회의록 URL"]))
    return out


def main():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})
    rows = []
    for host, use, url in targets():
        t0 = time.time()
        row = {"호스트": host, "용도": use, "주소": url}
        try:
            r = s.get(url, timeout=40, verify=host != "sdcouncil.sd.go.kr", allow_redirects=True)
            body = r.text[:200000]
            hint = []
            if "cf-ray" in r.headers or "cloudflare" in r.headers.get("server", "").lower():
                hint.append("Cloudflare")
            m = HINTS.search(body) if r.status_code >= 400 or len(body) < 3000 else None
            if m:
                hint.append(f"본문에 '{m.group(0)}'")
            if r.status_code in (403, 406, 429, 451, 503):
                hint.append(f"HTTP {r.status_code}")
            row.update({"HTTP 상태": r.status_code, "걸린 초": f"{time.time() - t0:.1f}", "크기": len(r.content),
                        "서버": r.headers.get("server", ""), "최종 주소": r.url if r.url != url else "",
                        "차단 의심": "; ".join(hint)})
        except Exception as e:  # noqa: BLE001
            row.update({"HTTP 상태": "연결 실패", "걸린 초": f"{time.time() - t0:.1f}", "크기": 0, "서버": "",
                        "최종 주소": "", "차단 의심": f"{type(e).__name__}: {str(e)[:120]}"})
        rows.append(row)
        print(f"{row['HTTP 상태']}\t{row['걸린 초']}s\t{host}\t{row['차단 의심']}", flush=True)
        time.sleep(1.0)
    os.makedirs(os.path.join(ROOT, "output"), exist_ok=True)
    cols = ["호스트", "용도", "주소", "HTTP 상태", "걸린 초", "크기", "서버", "최종 주소", "차단 의심"]
    with open(os.path.join(ROOT, "output", "hosts_check.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    bad = [r for r in rows if r["HTTP 상태"] != 200 or r["차단 의심"]]
    print(f"{len(rows)}개 주소 중 이상 {len(bad)}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
