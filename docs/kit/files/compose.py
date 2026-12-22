# -*- coding: utf-8 -*-
"""웹자보 합성기 compose.py  (A 활동 보고 / B 행사 안내 / C 성과 숫자)

사람 얼굴을 바꾸지 않기 위해 원본 사진 픽셀을 크기만 맞춰 그대로 붙인다.
필터, 보정, 이미지 생성은 하지 않는다. 틀과 글자는 코드로 그린다.
필요한 것: Pillow, Pretendard-Bold.ttf, Pretendard-Black.ttf (qrcode는 있으면 쓴다)

ChatGPT 사용 예
    import sys; sys.path.insert(0, '/mnt/data')
    from compose import make
    make(style='A', color='파랑', photo='/mnt/data/사진.jpg',
         title=['반포2동 어르신', '김장 나눔 잔치'], date='2026. 12. 11.(금)',
         org='서초구의회', name='홍길동', out='/mnt/data/자보.png')
"""
import os, re, sys, glob, datetime

from PIL import Image, ImageDraw, ImageFont, ImageOps

W = 1080
MARGIN = 60
STRIP_H = 112

# ---------------------------------------------------------------- 색
PALETTES = {
    '파랑': dict(main='#1E3A8A', deep='#13245A', tint='#EEF2FA', accent='#FFD43B'),
    '빨강': dict(main='#B91C1C', deep='#761212', tint='#FBF0EF', accent='#FFD43B'),
    '중립': dict(main='#1F3A3D', deep='#122427', tint='#EFF3F3', accent='#8FE3CF'),
}
INK = '#111827'
GRAY = '#6B7280'


def _rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _mix(c1, c2, t):
    return tuple(round(a + (b - a) * t) for a, b in zip(c1, c2))


def palette(color):
    """'파랑'·'빨강'·'중립' 또는 '#166534' 같은 색 코드."""
    if color in PALETTES:
        p = PALETTES[color]
        return {k: _rgb(v) for k, v in p.items()}
    if isinstance(color, str) and re.fullmatch(r'#?[0-9A-Fa-f]{6}', color):
        m = _rgb(color)
        return dict(main=m, deep=_mix(m, (0, 0, 0), 0.38), tint=_mix(m, (255, 255, 255), 0.93),
                    accent=_rgb('#FFD43B'))
    raise ValueError('색은 파랑, 빨강, 중립 또는 #RRGGBB 색 코드로 주세요: %r' % (color,))


# ---------------------------------------------------------------- 글꼴
_FONT_CACHE = {}


def _font_dirs():
    here = os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else os.getcwd()
    dirs = [here, os.path.join(here, '글꼴'), '/mnt/data', os.getcwd(),
            os.path.expanduser('~/Library/Fonts'), '/Library/Fonts']
    return [d for d in dirs if os.path.isdir(d)]


def _find_file(names):
    for d in _font_dirs():
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return p
    for n in names:  # 하위 폴더까지
        hits = glob.glob('/mnt/data/**/' + n, recursive=True)
        if hits:
            return hits[0]
    return None


def _fuzzy_font(w):
    """올리면서 이름이 'Pretendard-Bold (1).ttf'처럼 바뀐 경우를 찾는다."""
    others = [x for x in ('extrabold', 'semibold', 'black', 'bold', 'light', 'regular', 'medium', 'thin')
              if x != w.lower()]
    for d in _font_dirs():
        for p in glob.glob(os.path.join(d, '**', '*'), recursive=True):
            n = os.path.basename(p).lower().replace(' ', '')
            if not n.endswith(('.ttf', '.otf')) or 'pretendard' not in n:
                continue
            core = n.replace('pretendard', '')
            if w.lower() in core and not any(o in core for o in others if w.lower() not in o):
                if w.lower() == 'bold' and ('extrabold' in core or 'semibold' in core):
                    continue
                return p
    return None


def font(weight, size):
    """weight: 'Bold' 또는 'Black'. Black이 없으면 ExtraBold, 그다음 Bold."""
    size = int(round(size))
    key = (weight, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    order = {'Black': ['Black', 'ExtraBold', 'Bold'], 'Bold': ['Bold', 'ExtraBold', 'Black']}[weight]
    f = None
    for w in order:
        p = _find_file(['Pretendard-%s.ttf' % w, 'Pretendard-%s.otf' % w]) or _fuzzy_font(w)
        if p:
            f = ImageFont.truetype(p, size)
            break
    if f is None:
        p = _find_file(['PretendardVariable.ttf', 'PretendardVariable.otf'])
        if p:
            f = ImageFont.truetype(p, size)
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
    if f is None:
        raise FileNotFoundError('Pretendard 글꼴을 찾지 못했습니다. 프로젝트에 Pretendard-Bold.ttf와 '
                                'Pretendard-Black.ttf를 올려 주세요. 다른 글꼴로 대신 만들지 않습니다.')
    _FONT_CACHE[key] = f
    return f


# ---------------------------------------------------------------- 글자 도구
def text_w(s, f, track=0):
    if not s:
        return 0
    if track == 0:
        return f.getlength(s)
    return sum(f.getlength(ch) for ch in s) + track * (len(s) - 1)


def draw_text(d, xy, s, f, fill, track=0, anchor='ls'):
    """anchor 'ls'(왼쪽·글자 바닥선) 기준. track은 자간(px)."""
    x, y = xy
    if track == 0:
        d.text((x, y), s, font=f, fill=fill, anchor=anchor)
        return
    for ch in s:
        d.text((x, y), ch, font=f, fill=fill, anchor=anchor)
        x += f.getlength(ch) + track


def _wrap(s, f, max_w, track, max_lines):
    """띄어쓰기 단위로 줄을 나눈다. 두 줄이면 폭이 고르게 나뉘는 자리를 고른다."""
    s = ' '.join(str(s).split())
    if text_w(s, f, track) <= max_w:
        return [s]
    words = s.split(' ')
    if max_lines >= 2 and len(words) > 1:
        best = None
        for i in range(1, len(words)):
            a, b = ' '.join(words[:i]), ' '.join(words[i:])
            wa, wb = text_w(a, f, track), text_w(b, f, track)
            if max(wa, wb) <= max_w and (best is None or max(wa, wb) < best[0]):
                best = (max(wa, wb), [a, b])
        if best:
            return best[1]
    # 욕심껏 채우기 (세 줄 이상 또는 단어 하나가 긴 경우)
    lines, cur = [], ''
    for wd in words:
        t = (cur + ' ' + wd).strip()
        if text_w(t, f, track) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = wd
            while text_w(cur, f, track) > max_w and len(cur) > 1:  # 단어 자체가 길면 글자 단위
                k = len(cur)
                while k > 1 and text_w(cur[:k], f, track) > max_w:
                    k -= 1
                lines.append(cur[:k])
                cur = cur[k:]
    if cur:
        lines.append(cur)
    return lines


def fit(s, weight, max_w, size_max, size_min, max_lines=1, track_em=0.0, lines=None):
    """글자가 폭에 들어갈 때까지 크기를 줄인다. 글자를 자르거나 빼지 않는다.
    lines가 주어지면 그 줄바꿈을 그대로 쓴다. 반환: (줄 목록, 글꼴, 자간, 넘침 여부)"""
    size = size_max
    while True:
        f = font(weight, size)
        tr = round(track_em * size, 2)
        if lines:
            ls = [' '.join(str(x).split()) for x in lines]
            ok = all(text_w(x, f, tr) <= max_w for x in ls)
        else:
            ls = _wrap(s, f, max_w, tr, max_lines)
            ok = len(ls) <= max_lines and all(text_w(x, f, tr) <= max_w for x in ls)
        if ok:
            return ls, f, tr, False
        if size <= size_min:
            return ls, f, tr, True
        size = max(size_min, size - 2)


def _size(f):
    return f.size


# ---------------------------------------------------------------- 사진
def load_photo(path):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)  # 휴대폰 사진의 회전 정보만 반영(픽셀 손실 없음)
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA')
        bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    return im.convert('RGB')


def cover(im, box_w, box_h, fx=0.5, fy=0.4):
    """비율을 지킨 채 칸을 꽉 채우고 넘치는 쪽만 자른다.
    fx, fy: 원본에서 꼭 살릴 곳(얼굴들의 가운데)의 위치. 0=왼쪽·위, 1=오른쪽·아래.
    반환: (붙일 사진, 정보 dict)"""
    w, h = im.size
    s = max(box_w / w, box_h / h)
    nw, nh = max(box_w, round(w * s)), max(box_h, round(h * s))
    left = min(max(round(fx * nw - box_w / 2), 0), nw - box_w)
    top = min(max(round(fy * nh - box_h / 2), 0), nh - box_h)
    out = im.resize((nw, nh), Image.LANCZOS).crop((left, top, left + box_w, top + box_h))
    info = dict(scale=s, resized=(nw, nh), crop=(left, top),
                cut_left=left / nw, cut_right=(nw - box_w - left) / nw,
                cut_top=top / nh, cut_bottom=(nh - box_h - top) / nh)
    return out, info


def _round_mask(size, r):
    m = Image.new('L', size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), r, fill=255)
    return m


def place_photo(canvas, im, box, fx, fy, radius, report, name='사진', small=False):
    x, y, bw, bh = box
    if im is None:  # 틀만 뽑을 때: 사진 칸을 투명하게 비운다
        hole = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
        mask = _round_mask((bw, bh), radius) if radius else None
        canvas.paste(hole, (x, y), mask)
        return None
    ph, info = cover(im, bw, bh, fx, fy)
    mask = _round_mask((bw, bh), radius) if radius else None
    canvas.paste(ph.convert('RGBA'), (x, y), mask)
    info['box'] = box
    report['photo'] = info
    cuts = []
    for k, lab in (('cut_left', '왼쪽'), ('cut_right', '오른쪽'), ('cut_top', '위'), ('cut_bottom', '아래')):
        if info[k] > 0.005:
            cuts.append('%s %d%%' % (lab, round(info[k] * 100)))
    report['notes'].append('%s 자른 양: %s' % (name, ', '.join(cuts) if cuts else '없음'))
    if small:
        report['warnings'].append('작은 사진 칸이라 사진 일부만 들어갑니다. 의원 얼굴이 칸 가운데에 오고 '
                                  '가장자리 사람 얼굴이 반쯤 잘리지 않았는지 보세요 (fx, fy로 조정).')
    elif max(info['cut_left'], info['cut_right']) > 0.12:
        report['warnings'].append('사진 좌우가 12% 넘게 잘렸습니다. 가장자리 사람이 잘렸는지 확인하세요 (fx로 조정).')
    if max(info['cut_top'], info['cut_bottom']) > 0.2:
        report['warnings'].append('사진 위아래가 20% 넘게 잘렸습니다. 얼굴이 잘렸는지 확인하세요 (fy로 조정).')
    if info['scale'] > 1.5:
        report['warnings'].append('사진이 작아 %.1f배 키웠습니다. 흐릴 수 있으니 원본 사진을 받으세요.' % info['scale'])
    return info


# ---------------------------------------------------------------- 날짜 점검
_WD = '월화수목금토일'


def check_date(s, report):
    if not s:
        return
    pats = [r'(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})\s*[.일]?\s*\(?\s*([월화수목금토일])',
            ]
    for p in pats:
        for m in re.finditer(p, s):
            y, mo, d, wd = int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)
            try:
                real = _WD[datetime.date(y, mo, d).weekday()]
            except ValueError:
                report['warnings'].append('없는 날짜입니다: %s' % m.group(0))
                continue
            if real != wd:
                report['warnings'].append('요일이 틀렸습니다: %d. %d. %d.은 %s요일입니다 (적힌 것: %s)'
                                          % (y, mo, d, real, wd))


# ---------------------------------------------------------------- 이름 띠
def name_strip(canvas, P, H, org, name, role, logo, report):
    d = ImageDraw.Draw(canvas)
    top = H - STRIP_H
    d.rectangle((0, top, W, H), fill=P['deep'] + (255,))
    x = MARGIN
    if logo:
        lg = Image.open(logo)
        lg = ImageOps.exif_transpose(lg).convert('RGBA')
        lh = 60
        lw = round(lg.width * lh / lg.height)
        if lw > 260:
            lw, lh = 260, round(lg.height * 260 / lg.width)
        lg = lg.resize((lw, lh), Image.LANCZOS)
        canvas.alpha_composite(lg, (x, top + (STRIP_H - lh) // 2))
        x += lw + 26
    base = top + STRIP_H // 2 + 14
    left = ' '.join(t for t in (org, role) if t)
    f1 = font('Bold', 34)
    f2 = font('Black', 42)
    if left:
        draw_text(d, (x, base), left, f1, (255, 255, 255, 215))
        x += text_w(left, f1) + 16
    if name:
        draw_text(d, (x, base), name, f2, (255, 255, 255, 255), track=-0.5)
        x += text_w(name, f2, -0.5)
    if x > W - MARGIN:
        report['warnings'].append('이름 띠 글자가 길어 오른쪽으로 넘칩니다. 줄여 주세요.')
    if not org or not name:
        report['warnings'].append('이름 띠에 구의회 이름이나 의원 이름이 비어 있습니다.')
    report['texts'].append(('이름 띠', (left + ' ' + (name or '')).strip()))
    return top


def _rec(report, label, lines):
    report['texts'].append((label, ' / '.join(lines) if isinstance(lines, list) else lines))


def _title_lines(title):
    if title is None:
        return None, ''
    if isinstance(title, (list, tuple)):
        ls = [str(t).strip() for t in title if str(t).strip()]
        return ls[:2], ' '.join(ls)
    t = str(title)
    if '|' in t or '\n' in t:
        ls = [x.strip() for x in re.split(r'[|\n]', t) if x.strip()]
        return ls[:2], ' '.join(ls)
    return None, t


# ---------------------------------------------------------------- A 활동 보고
def style_a(canvas, d, P, H, im, kw, report):
    tl, tstr = _title_lines(kw.get('title'))
    lines, ft, tr, over = fit(tstr, 'Black', W - 2 * MARGIN, 96, 58, 2, -0.025, tl)
    if over:
        report['warnings'].append('제목이 길어 두 줄에 다 들어가지 않습니다. 제목을 줄여 주세요.')
    lh = round(ft.size * 1.24)
    date_line = '  ·  '.join(x for x in (kw.get('date'), kw.get('place')) if x)
    dls, fd, trd, over_d = fit(date_line, 'Bold', W - 2 * MARGIN, 40, 28, 1)
    block = lh * len(lines) + (24 + round(fd.size * 1.2) if date_line else 0)

    strip_top = H - STRIP_H
    if im is not None:
        nat = round(W * im.height / im.width)
    else:
        nat = H
    slot_h = kw.get('photo_h') or min(H, max(nat, round(H * 0.52)))
    slot_h = int(min(H, slot_h))
    full = slot_h >= H - 2
    if full:
        text_top = strip_top - 50 - block
    else:
        r0, r1 = slot_h + 12, strip_top - 34
        text_top = r0 + max(0, (r1 - r0 - block) // 2) if block <= r1 - r0 else strip_top - 44 - block
    solid_top = min(slot_h, text_top - 56)
    fade_h = 300 if full else 170
    fade_top = max(0, solid_top - fade_h)

    place_photo(canvas, im, (0, 0, W, slot_h), kw.get('fx', 0.5), kw.get('fy', 0.4), 0, report)

    # 색 띠: 위는 투명, 아래로 갈수록 진해진다(부드러운 곡선)
    band = Image.new('RGBA', (W, H - fade_top), P['main'] + (0,))
    alpha = Image.new('L', (1, H - fade_top))
    for yy in range(H - fade_top):
        if yy < solid_top - fade_top:
            t = yy / max(1, solid_top - fade_top)
            a = t * t * (3 - 2 * t)
        else:
            a = 1.0
        alpha.putpixel((0, yy), int(round(a * 255)))
    band.putalpha(alpha.resize((W, H - fade_top)))
    canvas.alpha_composite(band, (0, fade_top))
    d = ImageDraw.Draw(canvas)

    y = text_top
    for i, ln in enumerate(lines):
        col = P['accent'] if (len(lines) == 2 and i == 0) else (255, 255, 255)
        draw_text(d, (MARGIN, y + round(ft.size * 0.95)), ln, ft, col + (255,), tr)
        y += lh
    _rec(report, '제목', lines)
    if date_line:
        y += 24
        draw_text(d, (MARGIN, y + round(fd.size * 0.95)), dls[0], fd, (255, 255, 255, 225))
        _rec(report, '날짜·장소', dls[0])
    report['clean_zone'] = (0, fade_top)
    if im is not None and report.get('photo'):
        info = report['photo']
        orig_frac = (info['crop'][1] + fade_top) / info['resized'][1]
        report['notes'].append('사진이 그대로 보이는 구역: 위에서 %dpx까지 (원본 사진의 위쪽 %d%%). '
                               '그 아래는 색 띠가 덮습니다. 얼굴이 이 구역 안에 있어야 합니다.'
                               % (fade_top, round(orig_frac * 100)))


# ---------------------------------------------------------------- B 행사 안내
def _info_rows(kw):
    rows = []
    for lab, key in (('일시', 'date'), ('장소', 'place'), ('대상', 'target'), ('문의', 'contact')):
        if kw.get(key):
            rows.append((lab, kw[key]))
    for r in kw.get('rows') or []:
        if isinstance(r, str):
            r = r.split('|', 1)
        rows.append((str(r[0]).strip(), str(r[1]).strip()))
    return rows


def _qr_image(kw, report):
    if kw.get('qr_img'):
        return Image.open(kw['qr_img']).convert('RGB')
    if kw.get('qr'):
        try:
            import qrcode
            q = qrcode.QRCode(border=1, box_size=10, error_correction=qrcode.constants.ERROR_CORRECT_M)
            q.add_data(kw['qr'])
            q.make(fit=True)
            return q.make_image(fill_color='black', back_color='white').convert('RGB')
        except ImportError:
            report['warnings'].append('qrcode 라이브러리가 없어 QR을 넣지 못했습니다. QR 이미지를 따로 올려 주세요.')
    return None


def style_b(canvas, d, P, H, im, kw, report):
    strip_top = H - STRIP_H
    d.rectangle((0, 0, W, strip_top), fill=P['tint'] + (255,))
    tl, tstr = _title_lines(kw.get('title'))
    lines, ft, tr, over = fit(tstr, 'Black', W - 2 * MARGIN, 92, 56, 2, -0.025, tl)
    if over:
        report['warnings'].append('제목이 길어 두 줄에 다 들어가지 않습니다. 제목을 줄여 주세요.')
    lh = round(ft.size * 1.22)
    y_title = 70
    y = y_title + lh * len(lines)
    sub = kw.get('sub')
    if sub:
        sls, fs, _, _ = fit(sub, 'Bold', W - 2 * MARGIN, 42, 30, 2)
        y += 14 + round(fs.size * 1.3) * len(sls)
    photo_y = y + 40

    rows = _info_rows(kw)
    qr = _qr_image(kw, report)
    qr_w = 236 if qr is not None else 0
    chip_w, chip_h = 132, 60
    val_x = MARGIN + chip_w + 24
    val_w = W - MARGIN - val_x - (qr_w + 28 if qr_w else 0)
    laid = []
    for lab, val in rows:
        vls, fv, _, ov = fit(val, 'Bold', val_w, 40, 28, 2)
        if ov:
            report['warnings'].append('%s 칸 글자가 깁니다. 줄여 주세요: %s' % (lab, val))
        rh = max(chip_h, round(fv.size * 1.28) * len(vls))
        laid.append((lab, vls, fv, rh))
    gap = 18
    info_h = sum(r[3] for r in laid) + gap * max(0, len(laid) - 1)
    info_h = max(info_h, qr_w + 40 if qr_w else 0)
    photo_h = strip_top - 52 - info_h - 46 - photo_y
    if photo_h < 300:
        report['warnings'].append('글자가 많아 사진 칸이 작습니다(%dpx). 제목이나 칸 수를 줄이세요.' % photo_h)
        photo_h = max(photo_h, 200)
    # 칸이 사진 자체 비율보다 길쭉해지면(스토리 규격 등) 사진 비율에 맞춰 줄이고 남는 높이를 위아래로 나눈다
    if im is not None:
        nat_h = round((W - 2 * MARGIN) * im.height / im.width)
        if photo_h > nat_h:
            shift = (photo_h - nat_h) // 2
            photo_h = nat_h
            y_title += shift
            photo_y += shift

    head_bottom = photo_y + photo_h // 2
    d.rectangle((0, 0, W, head_bottom), fill=P['main'] + (255,))
    yy = y_title
    for ln in lines:
        draw_text(d, (MARGIN, yy + round(ft.size * 0.95)), ln, ft, (255, 255, 255, 255), tr)
        yy += lh
    _rec(report, '제목', lines)
    if sub:
        yy += 14
        for ln in sls:
            draw_text(d, (MARGIN, yy + round(fs.size * 0.95)), ln, fs, P['accent'] + (255,))
            yy += round(fs.size * 1.3)
        _rec(report, '부제', sls)

    place_photo(canvas, im, (MARGIN, photo_y, W - 2 * MARGIN, photo_h),
                kw.get('fx', 0.5), kw.get('fy', 0.4), 14, report)
    d = ImageDraw.Draw(canvas)
    report['clean_zone'] = (photo_y, photo_y + photo_h)

    y = photo_y + photo_h + 46
    fl = font('Bold', 32)
    for lab, vls, fv, rh in laid:
        cy = y + rh // 2
        d.rounded_rectangle((MARGIN, cy - chip_h // 2, MARGIN + chip_w, cy + chip_h // 2), 10, fill=P['main'] + (255,))
        d.text((MARGIN + chip_w / 2, cy), lab, font=fl, fill=(255, 255, 255, 255), anchor='mm')
        lhv = round(fv.size * 1.28)
        ty = cy - lhv * len(vls) / 2
        for ln in vls:
            d.text((val_x, ty + lhv / 2), ln, font=fv, fill=_rgb(INK) + (255,), anchor='lm')
            ty += lhv
        _rec(report, lab, vls)
        y += rh + gap
    if qr is not None:
        qx = W - MARGIN - qr_w
        qy = photo_y + photo_h + 46
        d.rounded_rectangle((qx, qy, qx + qr_w, qy + qr_w), 12, fill=(255, 255, 255, 255))
        q = qr.resize((qr_w - 28, qr_w - 28), Image.NEAREST)
        canvas.paste(q, (qx + 14, qy + 14))
        cap = kw.get('qr_caption', 'QR 코드로 신청')
        if cap:
            fc = font('Bold', 26)
            d.text((qx + qr_w / 2, qy + qr_w + 26), cap, font=fc, fill=P['main'] + (255,), anchor='mm')
            _rec(report, 'QR 안내', cap)
        report['notes'].append('QR 내용: %s' % (kw.get('qr') or '올린 QR 이미지'))


# ---------------------------------------------------------------- C 성과 숫자
def style_c(canvas, d, P, H, im, kw, report):
    strip_top = H - STRIP_H
    d.rectangle((0, 0, W, strip_top), fill=(255, 255, 255, 255))
    head_h = round(H * 0.42)
    d.rectangle((0, 0, W, head_h), fill=P['main'] + (255,))

    pw = 340
    ph = head_h - 2 * 64
    px = W - MARGIN - pw
    place_photo(canvas, im, (px, 64, pw, ph), kw.get('fx', 0.5), kw.get('fy', 0.35), 14, report,
                small=True)
    d = ImageDraw.Draw(canvas)
    report['clean_zone'] = (64, 64 + ph)

    col_w = px - 48 - MARGIN
    tl, tstr = _title_lines(kw.get('title'))
    tls, ftt, trt, ov1 = fit(tstr, 'Bold', col_w, 46, 30, 2, -0.01, tl)
    big = kw.get('big', '')
    bls, fb, trb, ov2 = fit(big, 'Black', col_w, 176, 70, 1, -0.03)
    suf = kw.get('big_suffix', '')
    sls, fsu, trs, ov3 = fit(suf, 'Black', col_w, 96, 50, 1, -0.02) if suf else ([], None, 0, False)
    if ov1 or ov2 or ov3:
        report['warnings'].append('위쪽 글자가 길어 칸에 다 들어가지 않습니다. 줄여 주세요.')
    lt = round(ftt.size * 1.3)
    blocks = lt * len(tls) + 18 + round(fb.size * 1.08) + (round(fsu.size * 1.1) if suf else 0)
    y = 64 + max(0, (ph - blocks) // 2)
    for ln in tls:
        draw_text(d, (MARGIN, y + round(ftt.size * 0.95)), ln, ftt, (255, 255, 255, 235), trt)
        y += lt
    _rec(report, '제목', tls)
    y += 18
    draw_text(d, (MARGIN - round(fb.size * 0.03), y + round(fb.size * 0.92)), bls[0], fb, P['accent'] + (255,), trb)
    _rec(report, '큰 숫자', bls[0])
    y += round(fb.size * 1.08)
    if suf:
        draw_text(d, (MARGIN, y + round(fsu.size * 0.92)), sls[0], fsu, (255, 255, 255, 255), trs)
        _rec(report, '큰 숫자 뒷말', sls[0])

    items = []
    for it in kw.get('items') or []:
        if isinstance(it, str):
            it = it.rsplit('|', 1)
        items.append((str(it[0]).strip(), str(it[1]).strip()))
    note = kw.get('note')
    note_h = 0
    if note:
        nls, fn, _, _ = fit(note, 'Bold', W - 2 * MARGIN, 26, 22, 2)
        note_h = round(fn.size * 1.35) * len(nls) + 16
    t0 = head_h + 44
    t1 = strip_top - 40 - note_h
    n = max(1, len(items))
    if len(items) > 8:
        report['warnings'].append('항목이 8개를 넘습니다. 큰 것만 남기거나 두 장으로 나누세요.')
    pitch = min(112, (t1 - t0) / n)
    rh = pitch - 14
    amt_w = 280
    y = t0 + max(0, ((t1 - t0) - pitch * n) / 2)
    for name_, amt in items:
        d.rounded_rectangle((MARGIN, y, W - MARGIN, y + rh), 12, fill=P['tint'] + (255,))
        d.rounded_rectangle((W - MARGIN - amt_w, y, W - MARGIN, y + rh), 12, fill=P['main'] + (255,))
        d.rectangle((W - MARGIN - amt_w, y, W - MARGIN - amt_w + 14, y + rh), fill=P['main'] + (255,))
        nls_, fnm, _, ovn = fit(name_, 'Bold', W - 2 * MARGIN - amt_w - 56, min(40, round(rh * 0.42)), 24,
                                2 if rh >= 84 else 1)
        if ovn:
            report['warnings'].append('항목 이름이 깁니다. 줄여 주세요: %s' % name_)
        lhn = round(fnm.size * 1.22)
        ty = y + rh / 2 - lhn * len(nls_) / 2
        for ln in nls_:
            d.text((MARGIN + 28, ty + lhn / 2), ln, font=fnm, fill=_rgb(INK) + (255,), anchor='lm')
            ty += lhn
        als, fa, tra, ova = fit(amt, 'Black', amt_w - 40, min(44, round(rh * 0.46)), 24, 1)
        if ova:
            report['warnings'].append('금액 글자가 깁니다: %s' % amt)
        d.text((W - MARGIN - 28, y + rh / 2), als[0], font=fa, fill=(255, 255, 255, 255), anchor='rm')
        _rec(report, '항목', '%s : %s' % (' '.join(nls_), als[0]))
        y += pitch
    if note:
        yy = strip_top - 40 - note_h + 16
        for ln in nls:
            d.text((MARGIN, yy + round(fn.size * 0.675)), ln, font=fn, fill=_rgb(GRAY) + (255,), anchor='lm')
            yy += round(fn.size * 1.35)
        _rec(report, '출처·설명', nls)


# ---------------------------------------------------------------- 진입점
SIZES = {'세로': 1350, '정사각': 1080, '스토리': 1920}


def make(style='A', color='파랑', photo=None, title='', date='', place='', target='', contact='',
         org='', name='', role='의원', logo=None, items=None, big='', big_suffix='', note='',
         sub='', rows=None, qr=None, qr_img=None, qr_caption='QR 코드로 신청',
         fx=None, fy=None, photo_h=None, size='세로', out='자보.png', frame_only=False, quiet=False):
    """웹자보 한 장을 만든다. 반환: 점검 보고 dict (texts, notes, warnings, out)"""
    style = str(style).strip().upper()[:1]
    if style not in 'ABC':
        raise ValueError('style은 A, B, C 중 하나입니다.')
    H = SIZES.get(size, size if isinstance(size, int) else 1350)
    P = palette(color)
    report = dict(style=style, color=color, size=(W, H), texts=[], notes=[], warnings=[])
    im = None
    if not frame_only:
        if not photo:
            raise ValueError('사진 경로(photo)가 없습니다.')
        im = load_photo(photo)
        report['photo_size'] = im.size
    kw = dict(title=title, date=date, place=place, target=target, contact=contact, items=items,
              big=big, big_suffix=big_suffix, note=note, sub=sub, rows=rows, qr=qr, qr_img=qr_img,
              qr_caption=qr_caption, photo_h=photo_h)
    if fx is not None:
        kw['fx'] = fx
    if fy is not None:
        kw['fy'] = fy
    check_date(date, report)

    canvas = Image.new('RGBA', (W, H), P['main'] + (255,))
    d = ImageDraw.Draw(canvas)
    {'A': style_a, 'B': style_b, 'C': style_c}[style](canvas, d, P, H, im, kw, report)
    name_strip(canvas, P, H, org, name, role, logo, report)

    if frame_only:
        canvas.save(out)
    else:
        canvas.convert('RGB').save(out, optimize=True)
    report['out'] = out
    if not quiet:
        print_report(report)
    return report


def print_report(r):
    print('완성: %s  (꼴 %s, %s, %dx%d)' % (r['out'], r['style'], r['color'], r['size'][0], r['size'][1]))
    print('[이미지에 넣은 글자] 정리표와 한 줄씩 대조하세요')
    for lab, t in r['texts']:
        print('  - %s: %s' % (lab, t))
    for n in r['notes']:
        print('[참고] ' + n)
    for w_ in r['warnings']:
        print('[확인 필요] ' + w_)
    if not r['warnings']:
        print('[확인 필요] 없음')


def export_frames(outdir='틀', sample=True):
    """사진 칸이 투명한 틀 PNG 9장(A·B·C × 파랑·빨강·중립)을 뽑는다. 강의 화면용."""
    os.makedirs(outdir, exist_ok=True)
    demo = dict(
        A=dict(title=['행사 이름 첫 줄', '행사 이름 둘째 줄'], date='2027. 1. 15.(금)  ·  장소'),
        B=dict(title=['행사 이름 첫 줄', '행사 이름 둘째 줄'], date='2027. 1. 15.(금) 오후 2시',
               place='장소', target='대상', contact='문의처'),
        C=dict(title='○○년 ○○ 예산', big='○○억 원', big_suffix='확보',
               items=['사업 이름|○억 원'] * 4),
    )
    for st in 'ABC':
        for c in ('파랑', '빨강', '중립'):
            make(style=st, color=c, org='○○구의회', name='○○○', frame_only=True, quiet=True,
                 out=os.path.join(outdir, '틀_%s_%s.png' % (st, c)), **demo[st])


if __name__ == '__main__' and 'ipykernel' not in sys.modules:
    # 명령줄 실행용. ChatGPT(주피터)에서 exec로 불러올 때는 아무것도 하지 않는다.
    import argparse, json
    ap = argparse.ArgumentParser(description='웹자보 합성기')
    ap.add_argument('--json', help='모든 값을 담은 JSON 파일')
    ap.add_argument('--frames', help='틀 PNG를 뽑을 폴더')
    a, _ = ap.parse_known_args()
    if a.frames:
        export_frames(a.frames)
    elif a.json:
        with open(a.json, encoding='utf-8') as fh:
            make(**json.load(fh))
