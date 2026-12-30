"""강의 자료 쪽(docs/kit/)을 만든다.

입력
  --md   지침 문구.md (볼트의 강의 프로젝트 폴더). ## 0. ~ ## 7. 절 안의 ``` 문구 상자를 모두 뽑는다.
  --kit  웹자보 레퍼런스 키트 폴더 (webjabo-kit.zip, 웹자보 지침.txt)
  --refs 상황별 모아보기 그림 폴더 (refcat_1.jpg ~ refcat_7.jpg, 선택)
  --skip 자료 쪽에서 뺄 절 번호(쉼표로 여럿, 예: 3)
  --practice  연습용 개요서 그림(선택)

출력
  docs/kit/index.html            구 고르기 + 복사 버튼 + 키트 내려받기
  docs/kit/files/                webjabo-kit.zip, 웹자보 지침.txt, 글 다듬기 규칙.txt
  docs/kit/img/                  상황별 모아보기 일곱 장(작게 줄임), 연습용 개요서

문구 속 [○○구]·{구 주소}·{표 주소}는 쪽을 연 휴대폰에서 자바스크립트가 바꾼다.
표 주소는 이 쪽 주소의 한 단계 위 폴더다. 그래서 저장소 이름이 정해지지 않아도 그대로 돈다.
"""
from urllib.parse import quote
import argparse
import html
import json
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from build_site import SLUG  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "ordinances"))
from collect import GU_ORDER  # noqa: E402

KIT_ZIP = "webjabo-kit.zip"
KIT_GUIDE = "웹자보 지침.txt"  # ChatGPT는 zip을 스스로 열지 않아서 지침만 txt로 따로 올린다
# 매일 아침 tools/build_files.py가 docs/files/에 만드는 자료 파일 (절 번호: 파일 이름, 프로젝트 이름)
# 라벨이 "파일 안 지침"인 문구 상자는 쪽에 보이지 않고 tools/guides/로 옮긴다. build_files.py가 자료 파일 맨 위에 넣는다
DATA_FILES = {2: ("조례 동향 자료.txt", "조례 동향", "조례 동향 정리해 줘"), 7: ("5분발언 자료.txt", "5분발언 소재", "5분발언 소재 추천해 줘")}
GUIDES = os.path.join(ROOT, "tools", "guides")
SITUATIONS = ["행사 안내", "활동 보고", "예산·성과", "발언·질의", "의정 모음", "인사", "정책 알림"]
e = html.escape
DAY_TITLES = [("월요일", "월요일 알림 문구"), ("수요일", "수요일 알림 문구"), ("매월", "매월 알림 문구"), ("매일", "매일 알림 문구")]


def card_title(label):
    """지침 문구.md의 라벨을 교안에서 부르는 이름으로 바꾼다. (제목, 설명)
    교안은 번호 없이 '웹자보 칸의 지침', '조례 동향 칸의 월요일 알림 문구'처럼 부른다."""
    label = re.sub(r"^\d+-\d+\.\s*", "", label)
    head, _, rest = label.partition(". ")
    sub = ""
    if " · " in head:
        sub, head = head.split(" · ", 1)
    if "예약 작업" in head or "예약 문구" in head:
        when = head.split(":", 1)[1].strip() if ":" in head else ""
        title = next((t for k, t in DAY_TITLES if k in when), "알림 문구")
        note = (f"{when}에 오도록 이 문구를 한 번 보냅니다. " if when else "") + rest
        return (f"{sub} {title}".strip(), note.strip())
    if head.startswith("프로젝트 지침"):
        title = "지침" if not sub else sub.replace(" 프로젝트", "") + " 지침"
        return (title, rest)
    m = re.match(r"^(.*?)\s*\((.*)\)$", head)
    if m:
        head, paren = m.group(1), m.group(2)
        rest = (paren + ". " + rest).strip(". ") if rest else paren
    if sub:
        return (sub, (head + ". " + rest).strip(". ") if rest else head)
    return (head, rest)


def parse(md):
    """## N. 절마다 (절 제목, [(라벨, 문구)])."""
    sections, cur, label, sub = [], None, "", ""
    lines = open(md, encoding="utf-8").read().splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^## (\d+)\. (.+)$", ln)
        if m:
            cur = {"no": int(m.group(1)), "title": m.group(2).strip(), "items": [], "notes": []}
            sections.append(cur)
            label, sub = "", ""
        elif ln.startswith("## "):
            cur = None
        elif cur is not None and ln.startswith("### "):
            sub = ln[4:].strip()
            label = ""
        elif cur is not None and ln.startswith("**(글)**"):
            # 복사 상자 없이 글과 예시만 보이는 카드
            cur["notes"].append({"title": sub, "lead": ln[len("**(글)**"):].strip(), "says": []})
        elif cur is not None and ln.startswith("- 말해 보기: ") and cur["notes"]:
            cur["notes"][-1]["says"].append(ln[len("- 말해 보기: "):].strip())
        elif cur is not None and ln.startswith("**("):
            label = re.sub(r"\*\*", "", ln).strip()
        elif cur is not None and ln.startswith("```"):
            j = i + 1
            buf = []
            while j < len(lines) and not lines[j].startswith("```"):
                buf.append(lines[j])
                j += 1
            name = label
            name = re.sub(r"^\([a-z]\)\s*", "", name).replace(" (붙여 넣기용)", "")
            if sub:
                name = f"{sub} · {name}" if name else sub
            cur["items"].append({"label": name or "문구", "text": "\n".join(buf).strip()})
            i = j
        i += 1
    return sections


CSS = """
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');
:root{--ink:#16181d;--sub:#5b6270;--line:#e4e6eb;--bg:#f3f4f6;--card:#fff;--acc:#0f766e;--acc-d:#0b5a54;--acc-l:#e6f3f1;--warn:#b42318;--ok:#15803d}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:132px}
body{font-family:'Pretendard',-apple-system,'Apple SD Gothic Neo',sans-serif;margin:0;color:var(--ink);background:var(--bg);line-height:1.6;font-size:17px;-webkit-text-size-adjust:100%;word-break:keep-all}
a{color:var(--acc)}
header.top{background:var(--ink);color:#fff;padding:22px 20px 26px}
header.top nav{display:flex;gap:16px;font-size:14px;margin-bottom:18px}
header.top nav a{color:#c9ced8;text-decoration:none}
header.top h1{font-size:28px;line-height:1.3;margin:0 0 8px;font-weight:800;letter-spacing:-.02em}
header.top p{margin:0;color:#c9ced8;font-size:15px}
.wrap{max-width:720px;margin:0 auto}
.bar{position:sticky;top:0;z-index:5;background:rgba(243,244,246,.96);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
.pick{padding:12px 16px 8px}
.pick select{appearance:none;-webkit-appearance:none;width:100%;font:600 18px 'Pretendard',sans-serif;color:var(--ink);padding:12px 44px 12px 14px;border:1.5px solid var(--ink);border-radius:12px;background:#fff url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='14' height='9'%3E%3Cpath d='M1 1l6 6 6-6' stroke='%2316181d' stroke-width='2' fill='none'/%3E%3C/svg%3E") no-repeat right 16px center}
.pick select.set{border-color:var(--acc);background-color:var(--acc-l)}
#guwarn{margin:6px 2px 0;font-size:14px;color:var(--warn)}
.chips{display:flex;gap:8px;overflow-x:auto;padding:4px 16px 12px;scrollbar-width:none}
.chips::-webkit-scrollbar{display:none}
.chips a{flex:none;font-size:14px;font-weight:600;color:var(--ink);background:#fff;border:1px solid var(--line);border-radius:999px;padding:7px 13px;text-decoration:none}
main{padding:8px 16px 48px}
section.sec{margin-top:28px}
section.sec>h2{font-size:22px;font-weight:800;margin:0 0 4px;letter-spacing:-.01em}
section.sec>p.lead{margin:0 0 12px;color:var(--sub);font-size:15px}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:16px;margin:12px 0;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.card h3{font-size:18px;font-weight:700;margin:0 0 4px}
.card .note{margin:0 0 10px}
.card a.dl+.note{margin-top:12px}
.note{color:var(--sub);font-size:15px}
.says{margin:0;padding-left:20px}
.says li{margin:4px 0}
.box{position:relative}
pre{white-space:pre-wrap;word-break:keep-all;overflow-wrap:anywhere;background:#f8f9fb;border:1px solid var(--line);border-radius:12px;padding:14px;font:15px/1.65 'Pretendard',-apple-system,sans-serif;margin:0;color:#2a2e36}
.box.fold pre{max-height:9.6em;overflow:hidden}
.box.fold::after{content:'';position:absolute;left:1px;right:1px;bottom:1px;height:3.2em;border-radius:0 0 12px 12px;background:linear-gradient(rgba(248,249,251,0),#f8f9fb);pointer-events:none}
button.more{display:block;margin:6px 0 0;background:none;border:0;color:var(--sub);font:600 14px 'Pretendard',sans-serif;padding:4px 0;cursor:pointer}
button.c{display:block;width:100%;margin-top:10px;font:700 17px 'Pretendard',sans-serif;padding:14px;border:0;border-radius:12px;background:var(--acc);color:#fff;cursor:pointer}
button.c:active{background:var(--acc-d)}
button.c.ok{background:var(--ok)}
button.c.need{background:var(--warn)}
a.dl{display:block;font:600 17px 'Pretendard',sans-serif;padding:14px;border-radius:12px;background:#fff;border:1.5px solid var(--ink);color:var(--ink);text-decoration:none;margin:10px 0 0;text-align:center}
a.dl.main{background:var(--ink);color:#fff}
details{margin-top:10px}
summary{cursor:pointer;color:var(--sub);font-size:15px;padding:4px 0}
.frames{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin-top:12px}
.frames figure{margin:0;text-align:center;font-size:13px;color:var(--sub)}
.frames img{width:100%;border:1px solid var(--line);border-radius:8px;display:block;margin-bottom:4px}
footer{max-width:720px;margin:0 auto;padding:0 16px 40px;color:var(--sub);font-size:14px}
"""

JS = r"""
const SLUG = %SLUG%;
const DEFAULT_GU = %DEFAULT_GU%;
const base = new URL('../', location.href).href.replace(/\/$/, '');
const sel = document.getElementById('gu');
const BYSLUG = Object.fromEntries(Object.entries(SLUG).map(([k, v]) => [v, k]));
const q = new URLSearchParams(location.search).get('gu');
const fromQ = q && (SLUG[q] ? q : BYSLUG[q]);
const saved = localStorage.getItem('gu');
if (fromQ) sel.value = fromQ; else if (saved && SLUG[saved]) sel.value = saved; else if (SLUG[DEFAULT_GU]) sel.value = DEFAULT_GU;
function syncUrl(){
  const u = new URL(location.href);
  if (sel.value) u.searchParams.set('gu', SLUG[sel.value]); else u.searchParams.delete('gu');
  history.replaceState(null, '', u);
}
function fill(t){
  const gu = sel.value;
  t = t.split('{표 주소}').join(base);
  if (gu) {
    t = t.split('{구 주소}').join(base + '/gu/' + SLUG[gu] + '.html');
    t = t.split('[○○구]').join(gu);
  }
  return t;
}
function render(){
  document.querySelectorAll('pre[data-raw]').forEach(p => { p.textContent = fill(p.dataset.raw); });
  document.getElementById('guwarn').style.display = sel.value ? 'none' : 'block';
  sel.classList.toggle('set', !!sel.value);
}
document.querySelectorAll('.box').forEach(bx => {
  const pre = bx.querySelector('pre');
  const btn = bx.nextElementSibling;
  if (pre.scrollHeight <= pre.clientHeight + 8) { bx.classList.remove('fold'); btn.remove(); return; }
  btn.addEventListener('click', () => {
    const open = bx.classList.toggle('fold');
    btn.textContent = open ? '전체 보기' : '접기';
  });
});
sel.addEventListener('change', () => { localStorage.setItem('gu', sel.value); syncUrl(); render(); });
document.querySelectorAll('button.c').forEach(b => b.addEventListener('click', async () => {
  const p = document.getElementById(b.dataset.for);
  const t = p.textContent;
  if (!sel.value && /\[○○구\]|\{구 주소\}/.test(t)) {
    b.textContent = '먼저 맨 위에서 우리 구를 고르세요';
    b.classList.add('need');
    sel.scrollIntoView({behavior: 'smooth', block: 'center'});
    setTimeout(() => { b.textContent = '복사'; b.classList.remove('need'); }, 4000);
    return;
  }
  let ok = false;
  try { await navigator.clipboard.writeText(t); ok = true; } catch (err) {
    const ta = document.createElement('textarea'); ta.value = t; document.body.appendChild(ta);
    ta.select(); ok = document.execCommand('copy'); ta.remove();
  }
  b.textContent = ok ? '복사했습니다. ChatGPT에 붙여 넣으세요' : '복사가 안 됩니다. 글을 길게 눌러 복사하세요';
  b.classList.toggle('ok', ok);
  setTimeout(() => { b.textContent = '복사'; b.classList.remove('ok'); }, 4000);
}));
if (sel.value) syncUrl();
render();
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--kit", required=True)
    ap.add_argument("--practice", default=None)
    ap.add_argument("--refs", default=None)
    ap.add_argument("--skip", default="")
    ap.add_argument("--order", default="9,0,8,1,2,7", help="절 순서(지침 문구 번호). 교안 순서와 맞춘다")
    ap.add_argument("--default-gu", default="강동구", help="처음 열 때 골라 둘 구(주소에 gu가 없고 저장된 구도 없을 때)")
    ap.add_argument("--writing", default=None, help="글 다듬기 규칙.txt 경로 (8번 절에 내려받기 단추)")
    a = ap.parse_args()

    out = os.path.join(ROOT, "docs", "kit")
    files_dir, img_dir = os.path.join(out, "files"), os.path.join(out, "img")
    for d in (files_dir, img_dir):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)

    src = os.path.join(a.kit, KIT_ZIP)
    if not os.path.exists(src):
        sys.exit(f"키트 파일이 없습니다: {src}")
    with zipfile.ZipFile(src) as z:
        bad = z.testzip()
        if bad:
            sys.exit(f"키트 묶음이 깨졌습니다: {bad}")
    shutil.copy(src, os.path.join(files_dir, KIT_ZIP))
    kit_mb = os.path.getsize(src) / 1e6
    guide = os.path.join(a.kit, KIT_GUIDE)
    if not os.path.exists(guide):
        sys.exit(f"웹자보 지침 파일이 없습니다: {guide}")
    shutil.copy(guide, os.path.join(files_dir, KIT_GUIDE))
    refs_html = ""
    if a.refs:
        figs = []
        for i, name in enumerate(SITUATIONS, 1):
            rs = os.path.join(a.refs, f"refcat_{i}.jpg")
            if not os.path.exists(rs):
                sys.exit(f"모아보기 그림이 없습니다: {rs}")
            dst = os.path.join(img_dir, f"ref_{i}.jpg")
            try:
                from PIL import Image
                im = Image.open(rs).convert("RGB")
                im.thumbnail((900, 900))
                im.save(dst, quality=82)
            except ImportError:
                shutil.copy(rs, dst)
            figs.append(f'<figure><a href="img/ref_{i}.jpg"><img src="img/ref_{i}.jpg" alt="{e(name)} 레퍼런스 10장" loading="lazy"></a>'
                        f'<figcaption>{i}. {e(name)}</figcaption></figure>')
        refs_html = ('<details open><summary class="note">상황별 레퍼런스 일곱 장 (ChatGPT 앱에서 그림이 안 보이면 여기서 번호를 보고 고릅니다)</summary>'
                     f'<div class="frames">{"".join(figs)}</div></details>')
    practice = ""
    if a.practice and os.path.exists(a.practice):
        shutil.copy(a.practice, os.path.join(img_dir, "practice_outline.png"))
        practice = ('<div class="card"><h3>연습용 행사 개요서</h3><p class="note">자기 행사 개요서가 없으면 이 그림을 길게 눌러 사진에 저장하고 씁니다. '
                    '사진은 휴대폰에 있는 행사 사진 아무것이나 씁니다.</p>'
                    '<a class="dl" href="img/practice_outline.png" download>연습용 개요서 받기</a></div>')

    dl_note = ('<p class="note">받은 파일은 아이폰 파일 앱의 다운로드 폴더에 들어갑니다. 눌렀는데 글만 보이거나 아무 일이 없으면 '
               '이 페이지를 사파리(갤럭시는 크롬)에서 다시 열고 누릅니다. 카카오톡이나 다른 앱 안에서 열린 화면은 파일을 받지 못합니다.</p>')
    writing = ""
    if a.writing:
        if not os.path.exists(a.writing):
            sys.exit(f"글 다듬기 규칙 파일이 없습니다: {a.writing}")
        wname = os.path.basename(a.writing)
        shutil.copy(a.writing, os.path.join(files_dir, wname))
        writing = (f'<div class="card"><h3>글 다듬기 규칙 파일</h3><p class="note">글 다듬기 프로젝트의 출처 탭에 올립니다. '
                   f'그다음 "글 다듬어 줘"라고 말하고 글을 붙여 넣으면 됩니다. AI가 쓴 글에 자주 나오는 패턴 22가지와 고치는 법이 들어 있습니다.</p>'
                   f'<a class="dl main" href="files/{e(wname)}" download>{e(wname)} 받기</a>{dl_note}</div>')

    sections = parse(a.md)
    if not sections:
        sys.exit("문구 상자를 찾지 못했습니다")
    n = 0
    body, toc = [], []
    skip = {int(x) for x in a.skip.split(",") if x.strip()}
    sections = [s for s in sections if s["no"] not in skip]
    if a.order:
        rank = {int(x): i for i, x in enumerate(a.order.split(",")) if x.strip()}
        sections.sort(key=lambda s: rank.get(s["no"], 100 + s["no"]))
    for s in sections:
        sid = f"s{s['no']}"
        toc.append(f'<a href="#{sid}">{e(s["title"])}</a>')
        part = [f'<section class="sec" id="{sid}"><h2>{e(s["title"])}</h2>']
        if s["no"] == 1:
            part.append(f"""<div class="card"><h3>웹자보 파일</h3>
<p class="note">아래 두 파일을 모두 받아 웹자보 프로젝트의 출처 탭에 함께 올립니다. webjabo-kit.zip은 풀지 말고 그대로 올립니다. 내 사진 한 장도 올립니다. 그다음 "웹자보 만들어 줘"라고 말하면 됩니다.</p>
<a class="dl main" href="files/{quote(KIT_GUIDE)}" download="{e(KIT_GUIDE)}">1. {e(KIT_GUIDE)} 받기</a>
<a class="dl main" href="files/webjabo-kit.zip" download>2. webjabo-kit.zip 받기 ({kit_mb:.1f}MB)</a>
{dl_note}
<p class="note">webjabo-kit.zip 안에 상황별 레퍼런스 모아보기 일곱 장, 도우미 코드, 규칙, 글꼴(Pretendard, SIL 오픈 폰트 라이선스), 더불어민주당 · 구의회 로고와 하단 이름 줄에 쓰는 의회 마크가 들어 있습니다. 레퍼런스 웹자보의 저작권은 각 의원실에 있습니다.</p>
{refs_html}</div>
{practice}""")
        if s["no"] == 8 and writing:
            part.append(writing)
        if s["no"] in DATA_FILES:
            fname, what, say = DATA_FILES[s["no"]]
            part.append(f'<div class="card"><h3>{e(what)} 파일</h3><p class="note">{e(what)} 프로젝트의 출처 탭에 올립니다. '
                        f'그다음 "{e(say)}"라고 말하면 됩니다. 매일 아침 새 자료로 바뀌니 한 달에 한 번쯤 새로 받아 바꿔 올립니다.</p>'
                        f'<a class="dl main" href="../files/{quote(fname)}" download="{e(fname)}">{e(fname)} 받기</a>{dl_note}</div>')
        for nt in s["notes"]:
            says = "".join(f"<li>{e(x)}</li>" for x in nt["says"])
            part.append(f'<div class="card"><h3>{e(nt["title"])}</h3><p class="note">{e(nt["lead"])}</p><ul class="says">{says}</ul></div>')
        for it in s["items"]:
            if it["label"].startswith("파일 안 지침"):
                os.makedirs(GUIDES, exist_ok=True)
                with open(os.path.join(GUIDES, DATA_FILES[s["no"]][0]), "w", encoding="utf-8") as f:
                    f.write(it["text"] + "\n")
                continue
            n += 1
            pid = f"t{n}"
            head, rest = card_title(it["label"])
            part.append(f'<div class="card"><h3>{e(head)}</h3>')
            if rest:
                part.append(f'<p class="note">{e(rest)}</p>')
            part.append(f'<div class="box fold"><pre id="{pid}" data-raw="{e(it["text"])}">{e(it["text"])}</pre></div><button class="more" type="button">전체 보기</button>')
            part.append(f'<button class="c" data-for="{pid}">복사</button></div>')
        part.append('</section>')
        body.append("\n".join(part))

    options = "".join(f'<option value="{gu}">{gu}</option>' for gu in GU_ORDER)
    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>휴대폰 하나로 끝내는 의정활동 · 강의 자료</title>
<meta name="theme-color" content="#16181d">
<style>{CSS}</style></head><body>
<header class="top"><div class="wrap"><nav><a href="../index.html">처음으로</a><a href="../speeches.html">5분 자유발언</a><a href="../ordinances.html">조례</a></nav>
<h1>휴대폰 하나로 끝내는<br>의정활동</h1>
<p>ChatGPT 프로젝트에 올릴 파일과 붙여 넣을 문구를 모아 둔 곳입니다. 프로젝트를 지웠거나 휴대폰을 바꿨으면 여기서 다시 받습니다.</p></div></header>
<div class="bar"><div class="wrap"><div class="pick"><label for="gu" class="note" style="display:block;margin:0 2px 6px;font-weight:600;color:var(--ink)">우리 구</label>
<select id="gu"><option value="">구를 고르세요</option>{options}</select>
<p id="guwarn">구를 고르면 문구 속 [○○구]와 주소가 우리 구로 바뀝니다.</p></div>
<nav class="chips">{"".join(toc)}</nav></div></div>
<main class="wrap">
{"".join(body)}
</main>
<footer>문구는 ChatGPT가 표에 없는 내용을 지어내지 않게 만들었습니다. 그래도 답에 붙은 원문 링크를 열어 확인한 뒤 씁니다.</footer>
<script>{JS.replace("%SLUG%", json.dumps(SLUG, ensure_ascii=False)).replace("%DEFAULT_GU%", json.dumps(a.default_gu, ensure_ascii=False))}</script>
</body></html>
"""
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("kit built:", n, "문구 상자,", len(sections), "절")


if __name__ == "__main__":
    main()
