"""강의 자료 쪽(docs/kit/)을 만든다.

입력
  --md   지침 문구.md (볼트의 강의 프로젝트 폴더). ## 0. ~ ## 7. 절 안의 ``` 문구 상자를 모두 뽑는다.
  --kit  웹자보 키트 폴더 (compose.py, 자보 규칙.txt, 글꼴/, 틀 미리보기/)
  --practice  연습용 개요서 그림(선택)

출력
  docs/kit/index.html            구 고르기 + 복사 버튼 + 키트 내려받기
  docs/kit/files/                키트 파일 넷 + 글꼴 라이선스 + webjabo-kit.zip
  docs/kit/img/                  틀 미리보기 세 장, 연습용 개요서

문구 속 [○○구]·{구 주소}·{표 주소}는 쪽을 연 휴대폰에서 자바스크립트가 바꾼다.
표 주소는 이 쪽 주소의 한 단계 위 폴더다. 그래서 저장소 이름이 정해지지 않아도 그대로 돈다.
"""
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

KIT_FILES = ["compose.py", "자보 규칙.txt", "글꼴/Pretendard-Bold.ttf", "글꼴/Pretendard-Black.ttf"]
LICENSE = "글꼴/Pretendard 라이선스 (OFL).txt"
e = html.escape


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
.note{color:var(--sub);font-size:15px}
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
.frames{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:12px}
.frames figure{margin:0;text-align:center;font-size:13px;color:var(--sub)}
.frames img{width:100%;border:1px solid var(--line);border-radius:8px;display:block;margin-bottom:4px}
footer{max-width:720px;margin:0 auto;padding:0 16px 40px;color:var(--sub);font-size:14px}
"""

JS = r"""
const SLUG = %SLUG%;
const base = new URL('../', location.href).href.replace(/\/$/, '');
const sel = document.getElementById('gu');
const BYSLUG = Object.fromEntries(Object.entries(SLUG).map(([k, v]) => [v, k]));
const q = new URLSearchParams(location.search).get('gu');
const fromQ = q && (SLUG[q] ? q : BYSLUG[q]);
const saved = localStorage.getItem('gu');
if (fromQ) sel.value = fromQ; else if (saved && SLUG[saved]) sel.value = saved;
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
    ap.add_argument("--writing", default=None, help="글 다듬기 규칙.txt 경로 (8번 절에 내려받기 단추)")
    a = ap.parse_args()

    out = os.path.join(ROOT, "docs", "kit")
    files_dir, img_dir = os.path.join(out, "files"), os.path.join(out, "img")
    for d in (files_dir, img_dir):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)

    names = []
    for rel in KIT_FILES + [LICENSE]:
        src = os.path.join(a.kit, rel)
        if not os.path.exists(src):
            sys.exit(f"키트 파일이 없습니다: {src}")
        shutil.copy(src, os.path.join(files_dir, os.path.basename(rel)))
        names.append(os.path.basename(rel))
    with zipfile.ZipFile(os.path.join(files_dir, "webjabo-kit.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            z.write(os.path.join(files_dir, n), n)
    for k in "ABC":
        shutil.copy(os.path.join(a.kit, "틀 미리보기", f"틀_{k}_파랑.png"), os.path.join(img_dir, f"frame_{k}.png"))
    practice = ""
    if a.practice and os.path.exists(a.practice):
        shutil.copy(a.practice, os.path.join(img_dir, "practice_outline.png"))
        practice = ('<div class="card"><h3>연습용 행사 개요서</h3><p class="note">자기 행사 개요서가 없으면 이 그림을 길게 눌러 사진에 저장하고 씁니다. '
                    '사진은 휴대폰에 있는 행사 사진 아무것이나 씁니다.</p>'
                    '<a class="dl" href="img/practice_outline.png" download>연습용 개요서 받기</a></div>')

    writing = ""
    if a.writing:
        if not os.path.exists(a.writing):
            sys.exit(f"글 다듬기 규칙 파일이 없습니다: {a.writing}")
        wname = os.path.basename(a.writing)
        shutil.copy(a.writing, os.path.join(files_dir, wname))
        writing = (f'<div class="card"><h3>글 다듬기 규칙 파일</h3><p class="note">글 다듬기 프로젝트의 프로젝트 파일에 올립니다. '
                   f'AI가 쓴 글에 자주 나오는 패턴 22가지와 고치는 법이 들어 있습니다.</p>'
                   f'<a class="dl main" href="files/{e(wname)}" download>{e(wname)} 받기</a></div>')

    sections = parse(a.md)
    if not sections:
        sys.exit("문구 상자를 찾지 못했습니다")
    n = 0
    body, toc = [], []
    for s in sections:
        sid = f"s{s['no']}"
        toc.append(f'<a href="#{sid}">{s["no"]}. {e(s["title"])}</a>')
        part = [f'<section class="sec" id="{sid}"><h2>{s["no"]}. {e(s["title"])}</h2>']
        if s["no"] == 1:
            part.append(f"""<div class="card"><h3>웹자보 키트</h3>
<p class="note">자보 프로젝트에 올릴 묶음 파일 하나입니다. 받은 webjabo-kit.zip을 풀지 말고 그대로 프로젝트 파일에 올립니다.</p>
<a class="dl main" href="files/webjabo-kit.zip" download>웹자보 키트 받기 (webjabo-kit.zip)</a>
<details><summary class="note">묶음이 올라가지 않으면 파일 넷을 따로 받습니다</summary>
<a class="dl" href="files/compose.py" download>compose.py</a>
<a class="dl" href="files/{e("자보 규칙.txt")}" download>자보 규칙.txt</a>
<a class="dl" href="files/Pretendard-Bold.ttf" download>Pretendard-Bold.ttf</a>
<a class="dl" href="files/Pretendard-Black.ttf" download>Pretendard-Black.ttf</a>
</details>
<p class="note">글꼴은 Pretendard(SIL 오픈 폰트 라이선스)입니다. <a href="files/{e(os.path.basename(LICENSE))}">라이선스 전문</a></p>
<div class="frames"><figure><img src="img/frame_A.png" alt="A 활동 보고 틀"><figcaption>A 활동 보고</figcaption></figure>
<figure><img src="img/frame_B.png" alt="B 행사 안내 틀"><figcaption>B 행사 안내</figcaption></figure>
<figure><img src="img/frame_C.png" alt="C 성과 숫자 틀"><figcaption>C 성과 숫자</figcaption></figure></div></div>
{practice}""")
        if s["no"] == 8 and writing:
            part.append(writing)
        k = 0
        for it in s["items"]:
            n += 1
            k += 1
            pid = f"t{n}"
            label = it["label"]
            m = re.match(r"^(\d+-\d+)\.\s*(.*)$", label)
            if m:
                num, label = m.group(1), m.group(2)
            elif len(s["items"]) == 1:
                num = str(s["no"])
            else:
                num = f'{s["no"]}-{k}'
            head, _, rest = label.partition(". ")
            part.append(f'<div class="card"><h3>{e(num)} · {e(head)}</h3>')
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
<p>ChatGPT에 붙여 넣을 문구와 파일을 모아 둔 곳입니다. 프로젝트를 지웠거나 휴대폰을 바꿨으면 여기서 다시 복사합니다.</p></div></header>
<div class="bar"><div class="wrap"><div class="pick"><label for="gu" class="note" style="display:block;margin:0 2px 6px;font-weight:600;color:var(--ink)">우리 구</label>
<select id="gu"><option value="">구를 고르세요</option>{options}</select>
<p id="guwarn">구를 고르면 문구 속 [○○구]와 주소가 우리 구로 바뀝니다.</p></div>
<nav class="chips">{"".join(toc)}</nav></div></div>
<main class="wrap">
{"".join(body)}
</main>
<footer>문구는 ChatGPT가 표에 없는 내용을 지어내지 않게 만들었습니다. 그래도 답에 붙은 원문 링크를 열어 확인한 뒤 씁니다.</footer>
<script>{JS.replace("%SLUG%", json.dumps(SLUG, ensure_ascii=False))}</script>
</body></html>
"""
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("kit built:", n, "문구 상자,", len(sections), "절")


if __name__ == "__main__":
    main()
