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
:root{--b:#1E3A8A}
*{box-sizing:border-box}
body{font-family:-apple-system,'Apple SD Gothic Neo','Pretendard',sans-serif;margin:0;color:#111;background:#f6f7f9;line-height:1.6;font-size:17px}
main{max-width:760px;margin:0 auto;padding:16px}
h1{font-size:26px;margin:8px 0 4px}
h2{font-size:22px;margin:36px 0 8px;padding-top:8px;border-top:2px solid #dde1e7}
h3{font-size:18px;margin:20px 0 6px}
.note{color:#555;font-size:15px}
.pick{position:sticky;top:0;background:#fff;border:1px solid #dde1e7;border-radius:12px;padding:12px;margin:12px 0;z-index:2}
select{font-size:20px;padding:8px 10px;border-radius:8px;width:100%}
pre{white-space:pre-wrap;word-break:keep-all;overflow-wrap:anywhere;background:#fff;border:1px solid #dde1e7;border-radius:10px;padding:12px;font:15px/1.6 -apple-system,'Apple SD Gothic Neo',sans-serif;margin:6px 0}
button.c{font-size:18px;padding:10px 18px;border:0;border-radius:10px;background:var(--b);color:#fff;width:100%}
button.c.ok{background:#166534}
a.dl{display:block;font-size:18px;padding:12px;border-radius:10px;background:#fff;border:1px solid var(--b);color:var(--b);text-decoration:none;margin:8px 0;text-align:center}
a.dl.main{background:var(--b);color:#fff}
.frames{display:flex;gap:8px}
.frames figure{margin:0;flex:1;text-align:center;font-size:14px}
.frames img{width:100%;border:1px solid #dde1e7;border-radius:6px}
nav a{margin-right:10px}\nsummary{margin:10px 0;cursor:pointer}\nbutton.c.need{background:#b00020}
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
}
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
        practice = ('<h3>연습용 행사 개요서</h3><p class="note">자기 행사 개요서가 없으면 이 그림을 길게 눌러 사진에 저장하고 씁니다. '
                    '사진은 휴대폰에 있는 행사 사진 아무것이나 씁니다.</p>'
                    '<a class="dl" href="img/practice_outline.png" download>연습용 개요서 받기</a>')

    writing = ""
    if a.writing:
        if not os.path.exists(a.writing):
            sys.exit(f"글 다듬기 규칙 파일이 없습니다: {a.writing}")
        wname = os.path.basename(a.writing)
        shutil.copy(a.writing, os.path.join(files_dir, wname))
        writing = (f'<h3>글 다듬기 규칙 파일</h3><p class="note">글 다듬기 프로젝트의 프로젝트 파일에 올립니다. '
                   f'AI가 쓴 글에 자주 나오는 패턴 22가지와 고치는 법이 들어 있습니다.</p>'
                   f'<a class="dl main" href="files/{e(wname)}" download>{e(wname)} 받기</a>')

    sections = parse(a.md)
    if not sections:
        sys.exit("문구 상자를 찾지 못했습니다")
    n = 0
    body, toc = [], []
    for s in sections:
        sid = f"s{s['no']}"
        toc.append(f'<a href="#{sid}">{s["no"]}. {e(s["title"])}</a>')
        part = [f'<h2 id="{sid}">{s["no"]}. {e(s["title"])}</h2>']
        if s["no"] == 1:
            part.append(f"""<h3>웹자보 키트</h3>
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
<figure><img src="img/frame_C.png" alt="C 성과 숫자 틀"><figcaption>C 성과 숫자</figcaption></figure></div>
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
            part.append(f'<h3>{e(num)} · {e(head)}</h3>')
            if rest:
                part.append(f'<p class="note">{e(rest)}</p>')
            part.append(f'<pre id="{pid}" data-raw="{e(it["text"])}">{e(it["text"])}</pre>')
            part.append(f'<button class="c" data-for="{pid}">복사</button>')
        body.append("\n".join(part))

    options = "".join(f'<option value="{gu}">{gu}</option>' for gu in GU_ORDER)
    page = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>휴대폰 하나로 끝내는 의정활동 · 강의 자료</title>
<style>{CSS}</style></head><body><main>
<nav class="note"><a href="../index.html">처음으로</a><a href="../speeches.html">5분 자유발언</a><a href="../ordinances.html">조례</a></nav>
<h1>강의 자료</h1>
<p>휴대폰 하나로 끝내는 의정활동 · ChatGPT로 만드는 나만의 자동화 비서. 강의가 끝나도 이 쪽은 그대로 있습니다. 프로젝트를 지웠거나 휴대폰을 바꿨으면 여기서 다시 복사합니다.</p>
<div class="pick"><label for="gu"><b>우리 구 고르기</b></label>
<select id="gu"><option value="">구를 고르세요</option>{options}</select>
<p id="guwarn" class="note" style="color:#b00020">구를 고르면 문구 속 [○○구]와 주소가 우리 구로 바뀝니다.</p></div>
<p class="note">{" · ".join(toc)}</p>
{"".join(body)}
<p class="note" style="margin-top:40px">문구는 ChatGPT가 표에 없는 내용을 지어내지 않게 만들었습니다. 그래도 답에 붙은 원문 링크를 열어 확인한 뒤 씁니다.</p>
</main>
<script>{JS.replace("%SLUG%", json.dumps(SLUG, ensure_ascii=False))}</script>
</body></html>
"""
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print("kit built:", n, "문구 상자,", len(sections), "절")


if __name__ == "__main__":
    main()
