#!/usr/bin/env python3
"""Seoul 25 district councils - 5-minute free speech (5분 자유발언) collector.

Plain HTTP only (requests + bs4), no API keys.  For every council the adapter
lists plenary (본회의) minutes in a date range from the council's own minutes
site (including provisional "임시회의록" where the site publishes them), parses
each minutes document into speaker / agenda-item tokens, and extracts the
speeches given under a free-speech agenda item.

Usage:
    python3 collect.py --start 2026-11-22 --end 2026-12-22 [--only 강남구,구로구]
Outputs (in ../output/):
    speeches_<end>.csv, speeches_status_<end>.csv
"""
import argparse
import csv
import datetime as dt
import html as htmlmod
import json
import os
import re
import sys
import time
import traceback
from urllib.parse import urljoin

import requests
import urllib3
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
DELAY = 1.0
TIMEOUT = 40
MAX_PAGES = 15

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(os.path.dirname(HERE), "output")


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class Http:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.s.headers["Accept-Language"] = "ko-KR,ko;q=0.9"
        self._last = 0.0
        # hosts whose TLS chain is incomplete (missing intermediate cert).
        # Public read-only pages; verification is disabled only for these hosts.
        self.insecure_hosts = {"sdcouncil.sd.go.kr"}

    def _verify(self, url):
        from urllib.parse import urlparse
        return urlparse(url).hostname not in self.insecure_hosts

    def _wait(self):
        d = time.time() - self._last
        if d < DELAY:
            time.sleep(DELAY - d)
        self._last = time.time()

    def _retry(self, fn):
        for attempt in range(3):
            try:
                return fn()
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt + 1))

    def get(self, url, **kw):
        self._wait()
        r = self._retry(lambda: self.s.get(url, timeout=TIMEOUT, verify=self._verify(url), **kw))
        r.raise_for_status()
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding
        return r

    def post(self, url, data=None, **kw):
        self._wait()
        r = self._retry(lambda: self.s.post(url, data=data, timeout=TIMEOUT, verify=self._verify(url), **kw))
        r.raise_for_status()
        if not r.encoding or r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding
        return r


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
DATE_RE = re.compile(r"(20\d\d)\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")


def parse_date(text):
    m = DATE_RE.search(text or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def clean(text):
    text = htmlmod.unescape(text or "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def html_to_text(fragment):
    frag = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", fragment)
    frag = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", frag)
    frag = re.sub(r"(?s)<[^>]+>", " ", frag)
    frag = htmlmod.unescape(frag).replace("\xa0", " ")
    lines = [re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in frag.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def session_label(text):
    m1 = re.search(r"제\s*(\d+)\s*회", text or "")
    m2 = re.search(r"(?:제\s*)?(\d+)\s*차", text or "")
    parts = []
    if m1:
        parts.append(f"제{m1.group(1)}회")
    if m2:
        parts.append(f"제{m2.group(1)}차")
    return " ".join(parts)


class Meeting:
    def __init__(self, date, name, session, url, temp=False, fetch=None):
        self.date = date
        self.name = name
        self.session = session
        self.url = url
        self.temp = temp
        self.fetch = fetch  # optional callable(http) -> html
        self.referer = None

    def __repr__(self):
        return f"<Meeting {self.date} {self.session} {self.name} {self.url}>"


def generic_rows(html, base, link_re, uid_tmpl=None):
    """Parse list tables: yields (date, row_text, url)."""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        txt = clean(tr.get_text(" "))
        d = parse_date(txt)
        if not d:
            continue
        url = None
        for a in tr.find_all("a"):
            h = a.get("href") or ""
            if re.search(link_re, h):
                url = urljoin(base, h)
                break
            if uid_tmpl and a.get("data-uid"):
                url = urljoin(base, uid_tmpl.format(uid=a["data-uid"]))
                break
        if url:
            out.append((d, txt, url))
    return out


def is_plenary(row_text):
    return "본회의" in row_text and "개회식" not in row_text and "폐회식" not in row_text


# --------------------------------------------------------------------------
# minutes parsing: tokens
#   ("item", text, pos) / ("spk", label, text, pos)
# --------------------------------------------------------------------------
SPK_PATTERNS = [
    re.compile(r"(?is)<(strong|b)\b[^>]*>\s*(?:&nbsp;|\s)*○(.*?)</\1>"),
    re.compile(r"(?is)<span class=\"spkr-bld\">\s*○(.*?)</span>"),
]
ITEM_PATTERNS = [
    re.compile(r"(?is)<strong[^>]*\bid=['\"]item\d+['\"][^>]*>(.*?)</strong>"),
    re.compile(r"(?is)<strong[^>]*class=['\"][^'\"]*item-in-contents[^'\"]*['\"][^>]*>(.*?)</strong>"),
    re.compile(r"(?is)<tr bgcolor=\"#DFDFDF\">\s*<td[^>]*>\s*<b>\s*<a name=[^>]*>(.*?)</a>"),
    re.compile(r"(?is)<p class=\"agnd-bld\">(.*?)</p>"),
]


def tokens_regex(html):
    # skip table-of-contents header: start at first "개의" marker if present
    marks = []
    for pat in SPK_PATTERNS:
        for m in pat.finditer(html):
            label = m.group(m.lastindex)
            marks.append((m.start(), m.end(), "spk", clean(re.sub(r"<[^>]+>", " ", label))))
    for pat in ITEM_PATTERNS:
        for m in pat.finditer(html):
            marks.append((m.start(), m.end(), "item", clean(re.sub(r"<[^>]+>", " ", m.group(1)))))
    marks.sort()
    # drop overlapping marks (e.g. item regexes matching the same header)
    dedup = []
    last_end = -1
    for mk in marks:
        if mk[0] < last_end:
            continue
        dedup.append(mk)
        last_end = mk[1]
    toks = []
    for i, (s, e, kind, label) in enumerate(dedup):
        nxt = dedup[i + 1][0] if i + 1 < len(dedup) else len(html)
        if kind == "item":
            toks.append(("item", label, s))
        else:
            body = html[e:nxt]
            # cut trailing footer of the document
            body = re.split(r"(?is)<footer|id=['\"]footer", body)[0]
            toks.append(("spk", label, html_to_text(body), s))
    return toks


def tokens_soup(html, spk_test, item_test, label_fn, text_fn):
    soup = BeautifulSoup(html, "html.parser")
    toks = []
    for i, el in enumerate(soup.find_all(lambda t: spk_test(t) or item_test(t))):
        if item_test(el):
            toks.append(("item", clean(el.get_text(" ")), i))
        else:
            toks.append(("spk", label_fn(el), text_fn(el), i))
    return toks


# --------------------------------------------------------------------------
# speech extraction (common)
# --------------------------------------------------------------------------
FREE_RE = re.compile(r"(5|10|오|십)\s*분\s*(자유\s*)?발언|자유\s*발언")
NOT_FREE_RE = re.compile(r"의사\s*진행|신상\s*발언")
CHAIR_RE = re.compile(r"^(임시\s*)?(부?의장|의장직무대리|의장 직무대리)")
STAFF_RE = re.compile(r"사무국장|사무과장|구청장|국장|과장|소장|이사장|사장|대표|전문위원|팀장|직무대리|담당관|주무관")
CHAIR_START_RE = re.compile(r"(5|10)\s*분\s*(자유\s*)?발언|자유\s*발언")
CHAIR_START_VERB = re.compile(r"하겠습니다|있겠습니다|듣도록|듣겠습니다|청취|시작|나오셔서|진행")
CHAIR_END_RE = re.compile(r"상정합니다|상정하겠습니다|의사일정 제\s*\d+\s*항|산회|구정질문을 (시작|하도록|실시)")


def speaker_name(label):
    lab = re.sub(r"^○\s*", "", label).strip()
    lab = re.sub(r"\((더불어민주당|국민의힘|조국혁신당|개혁신당|진보당|정의당|무소속|기본소득당|민주당|사회민주당)\)", "", lab)
    lab = re.sub(r"^(임시\s*)?부의장\s+", "", lab)
    lab = re.sub(r"\s*(의원|위원)\s*$", "", lab)
    lab = lab.replace("의원", "").strip()
    return re.sub(r"\s+", "", lab)


def is_member_label(label):
    lab = label.strip()
    if CHAIR_RE.match(lab):
        return False
    if STAFF_RE.search(lab) and "의원" not in lab:
        return False
    if "의원" in lab:
        return True
    # typo/committee-style labels inside plenary minutes, e.g. "이용준 위원"
    return bool(re.search(r"[가-힣]{2,4}\s*위원$", lab))


GREET_RE = re.compile(
    r"존경하는|안녕하십니까|안녕하세요|반갑습니다|의원입니다|의원 [가-힣]{2,4}입니다|선배|동료|"
    r"구청장님(과|을|을 비롯|께서)|관계\s*공무원|공직자 여러분|언론인|방청|여러분[!,.\s]*$|^여러분|"
    r"^감사합니다|^네[.!]?$|^예[.!]?$|본\s*의원은 [가-힣·\s]*지역구|지역구로 (두고|둔)|를 지역구로|"
    r"^\(.*\)$|발언 기회를|발언의 기회|발언할 수 있는 기회|자리에 계신|구민 여러분")


TOPIC_RE = re.compile(r"말씀드리(고자|겠습니다|려)|제안(하고자|드리고자|드리겠)|촉구(하고자|합니다)|하고자 (합니다|이 자리)|드리고자|이 자리에 섰")
GREET_TAIL_RE = re.compile(r"(의장님|부의장님|구청장님|부구청장님|여러분)\s*[!,.]?\s*$|소속 [가-힣]{2,4}\s*입니다|[가-힣]{2,4} 입니다\.$")


def make_excerpt(text, limit=300):
    t = re.sub(r"\s+", " ", text).strip()
    # stage directions such as (영상자료 제시) (자료화면) (PPT 송출)
    t = re.sub(r"\([^()]{0,20}(자료|화면|영상|PPT|ppt|피피티|제시|송출|동영상)[^()]{0,20}\)", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # sentence split (keep delimiter)
    sents = [x for x in re.findall(r".+?(?:[.!?。](?=\s|$)|$)", t) if x.strip()]
    # greetings / self-introductions come first: skip them while they are contiguous
    # from the start (short non-greeting fragments created by "!"-splits are tolerated);
    # never skip a sentence that announces the topic.
    i, start = 0, 0
    while i < len(sents) and i < 12:
        s = sents[i].strip()
        if TOPIC_RE.search(s):
            break
        if len(s) < 160 and (GREET_RE.search(s) or GREET_TAIL_RE.search(s)):
            start = i + 1
        elif len(s) >= 30:
            break
        i += 1
    i = start
    body = " ".join(x.strip() for x in sents[i:]).strip() or t
    return body[:limit]


def extract_speeches(tokens):
    """Return list of dict(name, label, item, text)."""
    speeches = []
    in_free = False
    cur_item = ""
    last_item_free = ""
    cur = None

    def flush():
        nonlocal cur
        if cur and len(cur["text"]) >= 200:
            speeches.append(cur)
        cur = None

    norm = []
    for tok in tokens:
        # a "speaker" mark that is really an agenda header, e.g. "○5분자유발언(홍길동 의원)"
        if tok[0] == "spk" and FREE_RE.search(tok[1]) and len(tok[1]) < 120:
            norm.append(("item", tok[1], tok[3]))
            continue
        if tok[0] == "item" and not tok[1].strip():
            continue  # empty anchor
        norm.append(tok)

    for tok in norm:
        if tok[0] == "item":
            label = tok[1]
            flush()
            cur_item = label
            if FREE_RE.search(label) and not NOT_FREE_RE.search(label):
                in_free = True
                last_item_free = label
            else:
                in_free = False
            continue
        _, label, text, _pos = tok
        lab = re.sub(r"^○\s*", "", label).strip()
        if CHAIR_RE.match(lab) and not (lab.startswith("부의장") and in_free and len(text) > 600):
            flush()
            head = text[:400]
            if in_free and CHAIR_END_RE.search(head) and not CHAIR_START_RE.search(head):
                in_free = False
            elif CHAIR_START_RE.search(text[:600]) and CHAIR_START_VERB.search(text[:600]) \
                    and not NOT_FREE_RE.search(text[:200]):
                if not in_free:
                    last_item_free = cur_item if FREE_RE.search(cur_item or "") else "5분 자유발언"
                in_free = True
            continue
        if not in_free:
            flush()
            continue
        member = is_member_label(lab) or lab.startswith("부의장")
        if not member:
            flush()
            continue
        name = speaker_name(lab)
        if cur and cur["name"] == name:
            cur["text"] += "\n" + text
        else:
            flush()
            cur = {"name": name, "label": lab, "item": last_item_free or cur_item, "text": text}
    flush()
    # one speech per member per meeting (keep the longest)
    best = {}
    order = []
    for sp in speeches:
        if sp["name"] not in best:
            order.append(sp["name"])
            best[sp["name"]] = sp
        elif len(sp["text"]) > len(best[sp["name"]]["text"]):
            best[sp["name"]] = sp
    return [best[n] for n in order]


def title_for(sp):
    item = re.sub(r"^[⊙○◦◯◎●•ㅇoO·\-\s]+", "", sp["item"] or "").strip()
    # item header specific to the member, e.g. "○ 10분자유발언 - 조미향의원" / "가. 주제(홍길동 의원)"
    return item


SITE_NOTES = {
    "성동구": "임시회의록 메뉴(/kr/assembly/temp)는 비밀번호 로그인 필요 → 확정 회의록만 수집 가능. TLS 중간인증서 누락으로 이 호스트만 인증서 검증 생략",
    "구로구": "구로구의회는 '10분자유발언' 제도(회의규칙 제39조) → 같은 성격으로 보고 포함",
    "동대문구": "임시회의록 메뉴(/kr/minutes/temporary.do) 비어 있음 → 확정 회의록 게재 후에만 수집",
    "용산구": "임시회의록 미제공 → 확정 회의록 게재 후에만 수집",
    "강서구": "임시회의록 목록에 본회의가 올라오지 않음(위원회만)",
}

# --------------------------------------------------------------------------
# Adapters
# --------------------------------------------------------------------------
class Adapter:
    system = ""
    method = ""

    def __init__(self, gu, base, http):
        self.gu = gu
        self.base = base
        self.http = http
        self.latest = None  # latest minutes date seen on site
        self.latest_pl = None  # latest plenary minutes date seen on site
        self.notes = []
        self.site_note = SITE_NOTES.get(gu, "")

    def see(self, d, plenary=False):
        if d and (self.latest is None or d > self.latest):
            self.latest = d
        if d and plenary and (self.latest_pl is None or d > self.latest_pl):
            self.latest_pl = d

    def list_meetings(self, start, end):
        raise NotImplementedError

    def fetch_html(self, m):
        if m.fetch:
            return m.fetch(self.http)
        return self.http.get(m.url, headers={"Referer": m.referer or (self.base + "/")}).text

    def tokens(self, html):
        return tokens_regex(html)

    def paged_list(self, start, end, page_url, link_re, uid_tmpl=None, first_url=None):
        meetings, seen = [], set()
        for p in range(1, MAX_PAGES + 1):
            url = first_url if (p == 1 and first_url) else page_url.format(p=p)
            html = self.http.get(url).text
            rows = generic_rows(html, self.base, link_re, uid_tmpl)
            new = [r for r in rows if r[2] not in seen]
            if not new:
                break
            for d, txt, u in new:
                seen.add(u)
                self.see(d, is_plenary(txt))
                if start <= d <= end and is_plenary(txt):
                    m = Meeting(d, "본회의", session_label(txt), u, "임시" in txt)
                    m.referer = url
                    meetings.append(m)
            # past the range: stop, but look a few pages further for the latest plenary date
            if min(r[0] for r in new) < start and (self.latest_pl or p >= 6):
                break
        return meetings


class ViewerMinutesAdapter(Adapter):
    """Vendor family: /kr/minutes/late.do + /viewer/minutes.do?uid=  (div.contents-block)."""
    system = "A: /minutes/late.do + /viewer/minutes.do (contents-block 뷰어)"
    method = "최근회의록 목록 → 본회의 회의록 HTML 파싱"

    def __init__(self, gu, base, http, prefix="/kr"):
        super().__init__(gu, base, http)
        self.prefix = prefix

    def list_meetings(self, start, end):
        first = f"{self.base}{self.prefix}/minutes/late.do"
        page = first + "?page={p}"
        self.http.get(self.base + "/")  # session cookie (some sites need it)
        return self.paged_list(start, end, page, r"viewer/minutes", first_url=first)


class ConferAdapter(Adapter):
    """Vendor family: /meeting/confer/recent.do + popup.do (POST/GET)."""
    system = "B: /meeting/confer/recent.do + popup.do (spk/p 블록)"
    method = "최근회의록 목록(fn_popup_page) → popup.do 회의록 HTML 파싱"

    def list_meetings(self, start, end):
        url = self.base + "/meeting/confer/recent.do"
        r = self.http.get(url)
        html = r.text
        soup = BeautifulSoup(html, "html.parser")
        pf = soup.find("form", id="popupform")
        hidden = {}
        if pf:
            for i in pf.find_all("input"):
                if i.get("name") and i.get("value"):
                    hidden[i["name"]] = i["value"]
        list_hidden = {}
        list_action = url
        mf = re.search(r'(?is)<form[^>]*id="listForm"[^>]*action="([^"]*)"(.*?)</form>', html)
        if mf:
            list_action = urljoin(url, mf.group(1))
            for inp in re.finditer(r'(?is)<input[^>]*>', mf.group(2)):
                tag = inp.group(0)
                nm = re.search(r'name="([^"]+)"', tag)
                vl = re.search(r'value="([^"]*)"', tag)
                if nm:
                    list_hidden[nm.group(1)] = vl.group(1) if vl else ""
        for k, v in hidden.items():
            list_hidden.setdefault(k, v)
        meetings, seen = [], set()
        for p in range(1, MAX_PAGES + 1):
            if p > 1:
                data = dict(list_hidden)
                data["pageIndex"] = str(p)
                html = self.http.post(list_action, data=data, headers={"Referer": url}).text
            rows = self._rows(html)
            new = [x for x in rows if x[2] not in seen]
            if not new:
                break
            for d, txt, args in new:
                seen.add(args)
                a = [x.strip().strip("'\"") for x in args.split(",")]
                self.see(d, len(a) > 5 and a[5] == "본회의")
                if not (start <= d <= end):
                    continue
                if len(a) < 7 or a[5] != "본회의":
                    continue
                params = dict(ntime=a[0], contype=a[1], subtype=a[2], num=a[3], istemp=a[6])
                gurl = (f"{self.base}/meeting/confer/popup.do?ntime={a[0]}&contype={a[1]}"
                        f"&subtype={a[2]}&num={a[3]}&istemp={a[6]}")
                data = dict(hidden)
                data.update(params)
                data.update(title="", title2="")

                def fetch(http, data=data, ref=url):
                    return http.post(self.base + "/meeting/confer/popup.do", data=data,
                                     headers={"Referer": ref}).text
                meetings.append(Meeting(d, "본회의", f"제{a[0]}회 제{a[3]}차", gurl, a[6] == "1", fetch))
            if "fn_egov_link_page(%d)" % (p + 1) not in html:
                break
        # recent.do only shows the latest session; earlier sessions (final minutes)
        # come from the session search page desc.do
        try:
            meetings += self._desc_sessions(start, end, hidden, url, seen)
        except Exception as e:
            self.notes.append(f"desc.do 조회 실패: {type(e).__name__}")
        # same sitting listed twice (provisional + final): keep the final one
        best = {}
        for m in meetings:
            k = (m.session, m.date)
            if k not in best or (best[k].temp and not m.temp):
                best[k] = m
        return list(best.values())

    def _desc_sessions(self, start, end, hidden, ref, seen):
        durl = self.base + "/meeting/confer/desc.do"
        html = self.http.get(durl).text
        sm = re.search(r'(?is)<select[^>]*id="seriesSch".*?<option[^>]*value="(\d+)"', html)
        series = sm.group(1) if sm else ""
        csrf = re.search(r'name="_csrf"\s+value="([^"]+)"', html)
        out = []
        for ntime, a, b in re.findall(
                r'<option value="(\d+)"[^>]*>\s*제\d+회[^(<]*\(([\d.\-]+)\s*~\s*([\d.\-]+)\)', html):
            fix = lambda x: x if len(x.split(".")[0].split("-")[0]) == 4 else "20" + x
            s_d, e_d = parse_date(fix(a)), parse_date(fix(b))
            if not s_d or not e_d or e_d < start or s_d > end:
                continue
            data = {"series": series, "ntime": ntime}
            if csrf:
                data["_csrf"] = csrf.group(1)
            page = self.http.post(durl, data=data, headers={"Referer": durl}).text
            for d, txt, args in self._rows(page):
                a_ = [x.strip().strip("'\"") for x in args.split(",")]
                self.see(d, len(a_) > 5 and a_[5] == "본회의")
                if args in seen:
                    continue
                seen.add(args)
                if not (start <= d <= end) or len(a_) < 7 or a_[5] != "본회의":
                    continue
                gurl = (f"{self.base}/meeting/confer/popup.do?ntime={a_[0]}&contype={a_[1]}"
                        f"&subtype={a_[2]}&num={a_[3]}&istemp={a_[6]}")
                data2 = dict(hidden)
                data2.update(ntime=a_[0], contype=a_[1], subtype=a_[2], num=a_[3], istemp=a_[6],
                             title="", title2="")

                def fetch(http, data=data2):
                    return http.post(self.base + "/meeting/confer/popup.do", data=data,
                                     headers={"Referer": ref}).text
                out.append(Meeting(d, "본회의", f"제{a_[0]}회 제{a_[3]}차", gurl, a_[6] == "1", fetch))
        return out

    def _rows(self, html):
        soup = BeautifulSoup(html, "html.parser")
        out = []
        for tr in soup.find_all("tr"):
            a = tr.find("a", onclick=re.compile(r"fn_popup_page\("))
            if not a:
                continue
            m = re.search(r"fn_popup_page\(([^)]*)\)", a["onclick"])
            txt = clean(tr.get_text(" "))
            d = parse_date(txt)
            if d and m and re.match(r"\s*'\d", m.group(1)):
                out.append((d, txt, m.group(1)))
        return out


class RecordKeyAdapter(Adapter):
    """Vendor family: /kr/assembly/late.do + /record/recordView.do?key= (spk 블록)."""
    system = "C: /kr/assembly/late.do + /record/recordView.do?key= (spk 블록)"
    method = "최근회의록 목록 → recordView 회의록 HTML 파싱"

    def __init__(self, gu, base, http, late_path="/kr/assembly/late.do"):
        super().__init__(gu, base, http)
        self.late_path = late_path

    def list_meetings(self, start, end):
        first = self.base + self.late_path
        sep = "&" if "?" in first else "?"
        return self.paged_list(start, end, first + sep + "pageNum={p}", r"recordView\.do", first_url=first)


class RecordUidAdapter(Adapter):
    """Vendor family: extensionless /kr/assembly/late (or /kr/minutes/late) + /record/main?uid= (div.remark)."""
    system = "D: /kr/assembly/late (확장자 없음) + /record/main?uid= (div.remark)"
    method = "최근회의록 목록 → record/main 회의록 HTML 파싱"

    def __init__(self, gu, base, http, late_path="/kr/assembly/late"):
        super().__init__(gu, base, http)
        self.late_path = late_path

    def list_meetings(self, start, end):
        first = self.base + self.late_path
        page = first + "?reform=list&page={p}&flag=&keyword=&search_code=council&filter=latest"
        return self.paged_list(start, end, page, r"/record/main", uid_tmpl="/record/main?uid={uid}",
                               first_url=first)


class MntViewerAdapter(Adapter):
    """Vendor family: /content/minutes/minutesLately.html + mntViewer.php?params= (영등포)."""
    system = "E: /content/minutes/minutesLately.html + mntViewer.php (spkr-bld)"
    method = "최근회의록 목록 → mntViewer 회의록 HTML 파싱"

    def list_meetings(self, start, end):
        url = self.base + "/content/minutes/minutesLately.html"
        meetings, seen = [], set()
        for p in range(1, MAX_PAGES + 1):
            html = self.http.get(url).text
            rows = generic_rows(html, self.base, r"mntViewer\.php")
            new = [r for r in rows if r[2] not in seen]
            if not new:
                break
            for d, txt, u in new:
                seen.add(u)
                self.see(d, is_plenary(txt))
                if start <= d <= end and is_plenary(txt):
                    meetings.append(Meeting(d, "본회의", session_label(txt), u, "임시" in txt))
            # past the range: stop, but look a few pages further for the latest plenary date
            if min(r[0] for r in new) < start and (self.latest_pl or p >= 6):
                break
            soup = BeautifulSoup(html, "html.parser")
            nxt = soup.find("a", title=f"{p + 1}페이지")
            if not nxt:
                break
            url = urljoin(self.base, nxt["href"])
        return meetings


class AmsAdapter(Adapter):
    """서대문구 ams.sdmcouncil.go.kr (인정보기술 전자회의록, JSON 목록)."""
    system = "F: ams 전자회의록 (/assem/recent/LoadingList.json + /assem/viewer.do)"
    method = "JSON 최근회의록(본회의·임시회의록) → viewer.do HTML 파싱"

    def list_meetings(self, start, end):
        meetings, seen = [], set()
        for grp, tmp in (("B", ""), ("", "Y")):
            for p in range(1, MAX_PAGES + 1):
                r = self.http.post(self.base + "/assem/recent/LoadingList.json",
                                   data={"searchMtgClssGrp": grp, "searchTmpMinYn": tmp,
                                         "pageIndex": p, "recordCountPerPage": 10},
                                   headers={"Referer": self.base + "/assem/recent.do",
                                            "X-Requested-With": "XMLHttpRequest"})
                rows = r.json().get("list") or []
                if not rows:
                    break
                dates = []
                for row in rows:
                    d = parse_date(row.get("mtgDate"))
                    dates.append(d)
                    self.see(d, row.get("mtgNm") == "본회의")
                    if row["minId"] in seen or not d:
                        continue
                    seen.add(row["minId"])
                    if (start <= d <= end and row.get("mtgNm") == "본회의"
                            and str(row.get("mtgCerClss")) == "0"):
                        meetings.append(Meeting(
                            d, "본회의", f"제{row.get('ssnNo')}회 제{row.get('sessNo')}차",
                            f"{self.base}/assem/viewer.do?minId={row['minId']}",
                            row.get("tmpMinYn") == "Y"))
                if min(x for x in dates if x) < start:
                    break
        return meetings

    def tokens(self, html):
        def spk(t):
            return t.name == "div" and "view_content_item" in (t.get("class") or []) \
                and t.find("div", class_="content_name") is not None
        def item(t):
            return t.name == "div" and "bill_title" in (t.get("class") or [])
        def label(t):
            n = t.find("div", class_="content_name")
            a = n.find("a") if n else None
            return clean((a or n).get_text(" "))
        def text(t):
            sp = t.find("div", class_="content_speech")
            return "\n".join(clean(p.get_text(" ")) for p in sp.find_all("p")) if sp else ""
        toks = tokens_soup(html, spk, item, label, text)
        # labels look like "김이나 의원" / "의장 서호성" already
        return toks


class SeochoAdapter(Adapter):
    """서초구 sdc.seoul.kr (/kr/minutes/pages/late.do + /main/minutes/html/MinutesView.do)."""
    system = "G: /kr/minutes/pages/late.do + MinutesView.do (speaker_area)"
    method = "최근회의록 목록 → MinutesView 회의록 HTML 파싱"

    def list_meetings(self, start, end):
        first = self.base + "/kr/minutes/pages/late.do"
        return self.paged_list(start, end, first + "?pageIndex={p}", r"MinutesView\.do", first_url=first)

    def tokens(self, html):
        def spk(t):
            return t.name == "div" and "speaker_area" in (t.get("class") or [])
        def item(t):
            c = t.get("class") or []
            return t.name == "div" and "type_title" in c and "matter_title" in c
        def label(t):
            n = t.find("div", class_="line_name")
            return clean(n.get_text(" ")) if n else ""
        def text(t):
            c = t.find("div", class_="line_context")
            return "\n".join(clean(x.get_text(" ")) for x in c.find_all("div", class_="line")) if c else ""
        toks = tokens_soup(html, spk, item, label, text)
        fixed = []
        for tk in toks:
            if tk[0] == "spk":
                lab = tk[1]
                # "위원장 오지환" / "의장 ..." / "의원 홍길동"? normalize "<name> 의원"
                parts = lab.split()
                if parts and parts[0] == "의원" and len(parts) > 1:
                    lab = " ".join(parts[1:]) + " 의원"
                fixed.append(("spk", lab, tk[2], tk[3]))
            else:
                fixed.append(tk)
        return fixed


# --------------------------------------------------------------------------
# Council registry
# --------------------------------------------------------------------------
def build_registry(http):
    A, B, C, D = ViewerMinutesAdapter, ConferAdapter, RecordKeyAdapter, RecordUidAdapter
    return [
        C("종로구", "https://bookcouncil.jongno.go.kr", http, "/kr/assembly/late.do?menuNo=400052"),
        D("중구", "https://council.junggu.seoul.kr", http, "/kr/minutes/late"),
        A("용산구", "https://www.yscl.go.kr", http, "/promote"),
        D("성동구", "https://sdcouncil.sd.go.kr", http, "/kr/assembly/late"),
        D("광진구", "https://council.gwangjin.go.kr", http, "/kr/assembly/late"),
        A("동대문구", "https://council.ddm.go.kr", http),
        A("중랑구", "https://council.jungnang.go.kr", http),
        C("성북구", "https://www.sbc.go.kr", http),
        A("강북구", "https://council.gangbuk.go.kr", http),
        B("도봉구", "https://www.council-dobong.seoul.kr", http),
        C("노원구", "https://council.nowon.kr", http),
        A("은평구", "https://council.ep.go.kr", http),
        AmsAdapter("서대문구", "https://ams.sdmcouncil.go.kr", http),
        C("마포구", "https://council.mapo.seoul.kr", http),
        D("양천구", "https://www.ycc.go.kr", http, "/kr/assembly/late"),
        B("강서구", "https://gsc.gangseo.seoul.kr", http),
        B("구로구", "https://www.guroc.go.kr", http),
        A("금천구", "https://council.geumcheon.go.kr", http, "/council/kr"),
        MntViewerAdapter("영등포구", "https://www.ydpc.go.kr", http),
        A("동작구", "https://assembly.dongjak.go.kr", http),
        A("관악구", "https://www.ga21c.seoul.kr", http),
        SeochoAdapter("서초구", "https://sdc.seoul.kr", http),
        A("강남구", "https://www.gncouncil.go.kr", http),
        C("송파구", "https://council.songpa.go.kr", http),
        B("강동구", "https://council.gangdong.go.kr", http),
    ]


# --------------------------------------------------------------------------
# CLIK cross-check (supplement only)
# --------------------------------------------------------------------------
CLIK_CODES = {
    "강남구": "002002", "강동구": "002003", "강북구": "002004", "강서구": "002005", "관악구": "002006",
    "광진구": "002007", "구로구": "002008", "금천구": "002009", "노원구": "002010", "도봉구": "002011",
    "동대문구": "002012", "동작구": "002013", "마포구": "002014", "서대문구": "002015", "서초구": "002016",
    "성동구": "002017", "성북구": "002018", "송파구": "002019", "양천구": "002020", "영등포구": "002021",
    "용산구": "002022", "은평구": "002023", "종로구": "002024", "중구": "002025", "중랑구": "002026",
}


def clik_items(http, gu, start, end):
    """Return list of (name, date, title, link) from CLIK 5분자유발언 collection (first 3 pages)."""
    out = []
    code = CLIK_CODES[gu]
    for page in range(1, 4):
        r = http.post("https://clik.nanet.go.kr/potal/search/searchList.do", data={
            "collection": "free", "searchSelect": "Y", "searchGubun": "pi",
            "piSearch": f"PQ@@MULTI_RASMBLY_ID@@{code}", "pageSize": "30", "sort": "ddes",
            "pageIndex": str(page)})
        rows = re.findall(r"5분자유발언┼([^\"]*)", r.text)
        if not rows:
            break
        stop = False
        for row in rows:
            f = row.split("┼")
            if len(f) < 6:
                continue
            title, council, name, ymd, link = f[0], f[1], f[2], f[3], f[5]
            try:
                d = dt.datetime.strptime(ymd, "%Y%m%d").date()
            except ValueError:
                continue
            if d < start:
                stop = True
            if start <= d <= end:
                out.append((name, d, title, htmlmod.unescape(link)))
        if stop:
            break
    # unique
    seen, uniq = set(), []
    for x in out:
        if (x[0], x[1]) not in seen:
            seen.add((x[0], x[1]))
            uniq.append(x)
    return uniq


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def run(start, end, only=None, use_clik=True, cache_dir=None):
    http = Http()
    reg = build_registry(http)
    rows, status = [], []
    for ad in reg:
        if only and ad.gu not in only:
            continue
        t0 = time.time()
        st = {"구": ad.gu, "수집 성공 여부": "", "건수": 0, "가장 최근 회의록 날짜": "", "가장 최근 본회의 회의록 날짜": "",
              "기간 내 본회의 회의록 수": 0, "시스템 유형": ad.system.split(":")[0],
              "CLIK 기간 내 건수": "", "비고": ""}
        try:
            meetings = ad.list_meetings(start, end)
            st["기간 내 본회의 회의록 수"] = len(meetings)
            n = 0
            for m in sorted(meetings, key=lambda x: x.date):
                try:
                    html = ad.fetch_html(m)
                    if cache_dir:
                        fn = re.sub(r"[^0-9A-Za-z가-힣]+", "_", f"{ad.gu}_{m.date}_{m.session}")
                        with open(os.path.join(cache_dir, fn + ".html"), "w", encoding="utf-8") as f:
                            f.write(html)
                    toks = ad.tokens(html)
                    sps = extract_speeches(toks)
                except Exception as e:  # one meeting failure should not kill the council
                    ad.notes.append(f"{m.date} 회의록 처리 실패: {type(e).__name__}")
                    continue
                if not toks:
                    ad.notes.append(f"{m.date} 회의록 본문 파싱 0토큰")
                for sp in sps:
                    rows.append({
                        "구": ad.gu, "의원": sp["name"], "발언일": m.date.isoformat(),
                        "회의(회차·차수)": f"{m.session} 본회의" + (" [임시회의록]" if m.temp else ""),
                        "제목": title_for(sp), "발췌": make_excerpt(sp["text"]),
                        "원문링크": m.url, "수집방법": ad.method,
                    })
                    n += 1
            st["건수"] = n
            st["수집 성공 여부"] = "성공"
            if ad.latest:
                st["가장 최근 회의록 날짜"] = ad.latest.isoformat()
            if ad.latest_pl:
                st["가장 최근 본회의 회의록 날짜"] = ad.latest_pl.isoformat()
            if not meetings:
                st["비고"] = ("기간 내 본회의 회의록 미게재(사이트 최신 회의록 "
                            f"{st['가장 최근 회의록 날짜'] or '?'}, 최신 본회의 회의록 "
                            f"{st['가장 최근 본회의 회의록 날짜'] or '목록 범위 밖'})")
            elif n == 0:
                st["비고"] = "기간 내 본회의 회의록은 있으나 5분 자유발언 없음"
        except Exception as e:
            st["수집 성공 여부"] = "실패"
            st["비고"] = f"{type(e).__name__}: {str(e)[:160]}"
            traceback.print_exc()
        if use_clik:
            try:
                ci = clik_items(http, ad.gu, start, end)
                st["CLIK 기간 내 건수"] = len(ci)
                mine = {(r["의원"], r["발언일"]) for r in rows if r["구"] == ad.gu}
                ci = [x for x in ci if x[0].strip()]  # rows without a member name are staff/agenda noise
                st["CLIK 기간 내 건수"] = len(ci)
                only_clik = [f"{n}({d.isoformat()})" for n, d, _t, _l in ci
                             if (re.sub(r"\s+", "", n), d.isoformat()) not in mine]
                if only_clik:
                    ad.notes.append("CLIK에만 있음: " + ", ".join(only_clik))
            except Exception as e:
                st["CLIK 기간 내 건수"] = f"조회실패({type(e).__name__})"
        if ad.site_note:
            ad.notes.append(ad.site_note)
        if ad.notes:
            st["비고"] = (st["비고"] + " / " if st["비고"] else "") + "; ".join(ad.notes)
        status.append(st)
        print(f"[{ad.gu}] {st['수집 성공 여부']} {st['건수']}건 meetings={st['기간 내 본회의 회의록 수']} "
              f"latest={st['가장 최근 회의록 날짜']} clik={st['CLIK 기간 내 건수']} "
              f"({time.time() - t0:.0f}s) {st['비고']}", flush=True)
    return rows, status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    ap.add_argument("--only", default="")
    ap.add_argument("--no-clik", action="store_true")
    ap.add_argument("--cache", default="", help="directory to save fetched minutes HTML")
    ap.add_argument("--outdir", default=OUT_DIR)
    a = ap.parse_args()
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.today()
    start = dt.date.fromisoformat(a.start) if a.start else end - dt.timedelta(days=30)
    only = set(x.strip() for x in a.only.split(",") if x.strip()) or None
    if a.cache:
        os.makedirs(a.cache, exist_ok=True)
    rows, status = run(start, end, only, not a.no_clik, a.cache or None)
    os.makedirs(a.outdir, exist_ok=True)
    suffix = "" if not only else "_partial"
    p1 = os.path.join(a.outdir, f"speeches_{end.isoformat()}{suffix}.csv")
    p2 = os.path.join(a.outdir, f"speeches_status_{end.isoformat()}{suffix}.csv")
    cols = ["구", "의원", "발언일", "회의(회차·차수)", "제목", "발췌", "원문링크", "수집방법"]
    with open(p1, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in sorted(rows, key=lambda r: (r["구"], r["발언일"])):
            w.writerow(r)
    scol = ["구", "수집 성공 여부", "건수", "가장 최근 회의록 날짜", "가장 최근 본회의 회의록 날짜", "기간 내 본회의 회의록 수",
            "시스템 유형", "CLIK 기간 내 건수", "비고"]
    with open(p2, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=scol)
        w.writeheader()
        for r in status:
            w.writerow(r)
    print(f"wrote {p1} ({len(rows)} rows)\nwrote {p2}")


if __name__ == "__main__":
    main()
