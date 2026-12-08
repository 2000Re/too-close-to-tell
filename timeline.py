"""通常動画(横長)「〇〇の歴史」(2026-12-05〜。それまでは10問のクイズ Mystery Objects)。

1つの種類(ティーポット・時計など)の作品を、作られた順に6点並べる。11/30 のサンプル(ティーポット)が好評だったので、
クイズをやめてこの形にした。毎週、まだ出していない種類(THEMES の順)にする。

作品・年・地域・素材はメトロポリタン美術館のデータ(Open Access、CC0)だけから。手で書いた説明はない。
使う作品: パブリックドメイン・写真あり・作品の名前(objectName)がその種類・作られた年の幅が30年以内・地域(culture か国名)がある・
カラー写真を優先(6点そろわないときだけ白黒の写真で埋める。2026-12-07〜)・catalog.BANNED の語を含まない。年代が散らばるように6点選ぶ(最初と最後を含めて等間隔)。
"""
import json
import random
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import catalog as K
import describe
import media as M
import met

N_ITEMS = 6
SEG = 11.0                       # 1点の長さ(YouTube のチャプターは10秒以上)
SEARCH_MAX = 160
# 検索する Met の部門: 全体(アメリカ部門の物が上位に多い)・ヨーロッパの彫刻と工芸(12)・アジア美術(6)・イスラム美術(14)
DEPARTMENTS = [None, 12, 6, 14]
MAX_SAME = 2                     # 同じ地域(region)の作品は6点のうちこれまで
NEAR = 12                        # 年代の位置から、前後これだけの候補を見る
MAX_ERRORS = 5                   # 続けてこの回数取れなければ、その種類はあきらめる                 # 1つの種類で、詳しく見る作品の数の上限(美術館の API に負荷をかけない)
# 種類 → 題名に使う複数形(catalog.CATEGORIES の中で、時代の幅がある身近な物)
THEMES = {
    "teapot": "Teapots", "clock": "Clocks", "spoon": "Spoons", "violin": "Violins", "helmet": "Helmets",
    "shoes": "Shoes", "candlestick": "Candlesticks", "teacup": "Teacups", "watch": "Pocket Watches",
    "fan": "Folding Fans", "bottle": "Bottles", "guitar": "Guitars", "chess": "Chess Pieces", "lock": "Locks",
    "globe": "Globes", "hat": "Hats", "scissors": "Scissors", "trumpet": "Trumpets", "basket": "Baskets",
    "shield": "Shields", "saddle": "Saddles", "drum": "Drums",
}


def origin(o):
    return describe.clean(o.get("culture")) or describe.place(o) or ""


def colorful(img):
    """白黒・セピアの写真でないか(彩度の平均)。"""
    hsv = np.asarray(img.convert("HSV").resize((96, 96)), dtype=np.float32)
    return float(hsv[..., 1].mean()) / 255 >= 0.08


def region(o):
    """地域のまとめ方: 「British (American market)」→ British、「American」→ American。"""
    return origin(o).split("(")[0].split(",")[0].strip().lower()


def year_mid(o):
    return (o["objectBeginDate"] + o["objectEndDate"]) / 2


def year_say(o):
    b, e = o["objectBeginDate"], o["objectEndDate"]
    return f"In {b}" if b == e else f"Around {round((b + e) / 2 / 10) * 10}"


def find_items(cat, log=print):
    names = [n.lower() for n in K.CATEGORIES[cat][1]]
    # 2026-12-07〜 部門ごとに検索して交互に並べる(全体の検索の上位はアメリカ部門の物ばかりだったため)
    lists = []
    for dep in DEPARTMENTS:
        for q in K.CATEGORIES[cat][0]:
            try:
                lists.append(met.search(q, dep))
            except Exception as e:  # noqa: BLE001
                log(f"  {cat}: 検索できません(部門 {dep}、{e})")
    ids = []
    for k in range(max(map(len, lists), default=0)):
        for lst in lists:
            if k < len(lst) and lst[k] not in ids:
                ids.append(lst[k])
    found = []
    errors = 0
    for oid in ids[:SEARCH_MAX]:
        # Met は一時的に 403 などを返し続けることがある(2026-12-07 の定期実行が止まった)。1点取れなくても次の作品へ。
        # 続けて MAX_ERRORS 回失敗したら、この種類はあきらめて次の種類にする
        try:
            o = met.obj(oid)
            errors = 0
        except Exception as e:  # noqa: BLE001
            errors += 1
            log(f"  {oid}: 取れません({e})")
            if errors >= MAX_ERRORS:
                log(f"  {cat}: 続けて {errors} 回失敗したので、次の種類にします")
                return []
            continue
        if not o or not o.get("isPublicDomain") or not o.get("primaryImage"):
            continue
        if not any(n in (o.get("objectName") or "").lower() for n in names):
            continue
        text = " ".join(str(o.get(k) or "") for k in ("objectName", "title", "medium", "tags")).lower()
        if any(b in text for b in K.BANNED) or any(b in text for b in K.CATEGORIES[cat][2]):
            continue
        b, e = o.get("objectBeginDate"), o.get("objectEndDate")
        if not isinstance(b, int) or not isinstance(e, int) or b <= 0 or e < b or e - b > 30 or not origin(o):
            continue
        found.append(o)
    found.sort(key=year_mid)
    # 同じ年代ばかりにならないよう、等間隔に候補を選び、白黒の写真なら隣の作品に替える
    if len(found) < N_ITEMS:
        return []
    picked, used, gray = [], set(), []
    count = {}
    imgs = {}

    def image_of(o):
        if o["objectID"] not in imgs:
            try:
                imgs[o["objectID"]] = met.image(o)
            except Exception:  # noqa: BLE001
                imgs[o["objectID"]] = None
        return imgs[o["objectID"]]

    def pick_slot(j0, cap, near=NEAR):
        """年代の位置 j0 に近い作品(near 点まで。None なら全部)から、カラー写真で、同じ地域が cap 点未満のものを1点。"""
        for j in sorted(range(len(found)), key=lambda j: abs(j - j0))[:near]:
            o = found[j]
            if o["objectID"] in used or (cap and count.get(region(o), 0) >= cap):
                continue
            img = image_of(o)
            if img is None:
                continue
            if colorful(img):
                picked.append((o, img))
                used.add(o["objectID"])
                count[region(o)] = count.get(region(o), 0) + 1
                return True
            if not any(g[0]["objectID"] == o["objectID"] for g in gray):
                gray.append((o, img))
        return False

    # 2026-12-07〜 同じ地域は MAX_SAME 点まで(メトロポリタン美術館はアメリカの物が多く、American ばかりになっていた)。
    # どうしても足りない年代だけ、地域の上限なしで選び直す
    slots = [round(i * (len(found) - 1) / (N_ITEMS - 1)) for i in range(N_ITEMS)]
    missing = [j0 for j0 in slots if not pick_slot(j0, MAX_SAME)]
    # 2026-12-08〜 上限なしで選び直す前に、上限を守ったまま、年代の近さを問わず全部の候補から探す
    # (12/8 の確かめで、ティーポットの6点のうち American が3点になった。年代は少しずれても、地域の偏りを減らす)
    missing = [j0 for j0 in missing if not pick_slot(j0, MAX_SAME, None)]
    for j0 in missing:
        if not pick_slot(j0, None):
            log(f"  {cat}: 年代 {year_mid(found[j0])} ごろのカラー写真が見つからない")
    # 2026-12-07〜 カラー写真が6点そろわないときだけ、白黒の写真で埋める(ユーザーの判断。見つかった順)
    for o, img in gray:
        if len(picked) >= N_ITEMS:
            break
        if o["objectID"] not in used:
            picked.append((o, img))
            used.add(o["objectID"])
            log(f"  {cat}: 白黒の写真で埋めます({o['objectID']}、{year_mid(o)})")
    picked.sort(key=lambda p: year_mid(p[0]))
    log(f"  {cat}: 候補 {len(found)} 点 → {[(year_mid(o), origin(o)) for o, _ in picked]}")
    return picked if len(picked) == N_ITEMS else []


def build(args, L):
    """L は longform(mix・render・チャプター・投稿)。meta.json まで書く。"""
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    hp = Path(args.history) if args.history else None
    long_history = json.loads(hp.read_text().strip() or "[]") if hp and hp.exists() else []
    number = max([h["number"] for h in long_history], default=0) + 1
    done = {h.get("theme") for h in long_history}
    order = [c for c in THEMES if c not in done] + [c for c in THEMES if c in done]
    rng = random.Random(f"timeline:{number}:{args.seed or ''}")
    items, cat = [], None
    for c in order[:6]:                 # 作品が足りない種類は次へ
        try:
            items = find_items(c)
        except Exception as e:  # noqa: BLE001   検索そのものが失敗したときも次の種類へ
            print(f"  {c}: 検索できません({e})")
            items = []
        if items:
            cat = c
            break
    if not items:
        raise SystemExit("6点そろう種類が見つかりませんでした")
    plural = THEMES[cat]
    y0, y1 = items[0][0]["objectBeginDate"], items[-1][0]["objectEndDate"]
    span = y1 - y0
    tts = M.make_tts(args.tts)
    W, H = L.W, L.H
    PANEL = L.PANEL_W
    GOLD, WHITE = M.GOLD, (245, 245, 250)

    pics = []
    for o, im in items:
        k = min((W - PANEL - 120) / im.width, (H - 160) / im.height)
        pics.append(im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS))
    bgc = (22, 24, 32, 255)

    def panel(d, o, k, a):
        d.rectangle([0, 0, PANEL, H], fill=L.NAVY + (255,))
        d.text((PANEL / 2, 64), f"{plural.upper()} THROUGH TIME", font=L.font(30), fill=GOLD + (255,), anchor="mm")
        d.text((PANEL / 2, 112), f"{k + 1} / {N_ITEMS}", font=L.font(34), fill=WHITE + (255,), anchor="mm")
        al = int(255 * a)
        d.text((PANEL / 2, 300), describe.clean(o.get("objectDate")), font=L.font(76), fill=GOLD + (al,), anchor="mm")
        d.text((PANEL / 2, 400), origin(o)[:28], font=L.font(38), fill=WHITE + (al,), anchor="mm")
        y = 470
        fr = L.font(28, bold=False)
        line = ""
        for wd in describe.clean(o.get("medium")).split():
            if fr.getlength(line + " " + wd) > PANEL - 100 and line:
                d.text((PANEL / 2, y), line, font=fr, fill=(210, 210, 220, al), anchor="mm")
                y += 38
                line = wd
                if y > 590:
                    line = ""
                    break
            else:
                line = (line + " " + wd).strip()
        if line:
            d.text((PANEL / 2, y), line, font=fr, fill=(210, 210, 220, al), anchor="mm")
        x0, x1, yb = 80, PANEL - 80, 900                 # 年表の帯
        d.line([x0, yb, x1, yb], fill=(80, 80, 96, 255), width=6)
        for j, (oo, _) in enumerate(items):
            xx = x0 + (x1 - x0) * (year_mid(oo) - y0) / max(1, span)
            r = 13 if j == k else 7
            d.ellipse([xx - r, yb - r, xx + r, yb + r], fill=(GOLD if j == k else (150, 150, 160)) + (255,))
        d.text((x0, yb + 26), str(y0), font=L.font(24, bold=False), fill=(180, 180, 190, 255), anchor="lt")
        d.text((x1, yb + 26), str(y1), font=L.font(24, bold=False), fill=(180, 180, 190, 255), anchor="rt")
        d.text((PANEL / 2, H - 40), L.CREDIT_TEXT, font=L.font(20, bold=False), fill=(160, 160, 170, 255), anchor="mm")

    def item_seg(k):
        o, p = items[k][0], pics[k]
        say = f"{year_say(o)}. {origin(o)}."
        clips, dur = M.say_all(tts, {"say": say})

        def frame(t):
            im = Image.new("RGBA", (W, H), bgc)
            a = min(1.0, t / 0.5)
            z = 1 + 0.04 * min(1.0, t / SEG)
            pp = p.resize((int(p.width * z), int(p.height * z)), Image.BILINEAR)
            cx, cy = PANEL + (W - PANEL) // 2, H // 2
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            layer.paste(pp, (cx - pp.width // 2, cy - pp.height // 2))
            im.alpha_composite(M.with_alpha(layer, a))
            panel(ImageDraw.Draw(im), o, k, a)
            return im
        title = describe.clean(o.get("title"))[:60]
        return dict(clips=clips, at={"say": 0.5}, effects=[(M.sfx_pop(), 0.2)], end=max(SEG, 0.5 + dur["say"] + 2.0),
                    frame=frame, thumb_t=3.0, key=f"met:{o['objectID']}",
                    chapter=f"{describe.clean(o.get('objectDate'))} · {origin(o)}",
                    answer=f"{describe.clean(o.get('objectDate'))} · {origin(o)} · {title} — "
                           f"{o.get('objectURL') or 'https://www.metmuseum.org/'}")

    def title_seg(lines, big, small, chapter):
        clips, dur = M.say_all(tts, lines)

        def frame(t):
            im = Image.new("RGBA", (W, H), bgc)
            d = ImageDraw.Draw(im)
            d.text((W / 2, H / 2 - 40), big, font=L.font(80), fill=WHITE + (int(255 * min(1, t / 0.5)),), anchor="mm")
            d.text((W / 2, H / 2 + 50), small, font=L.font(44, bold=False), fill=GOLD + (255,), anchor="mm")
            d.text((W / 2, H - 40), L.CREDIT_TEXT, font=L.font(20, bold=False), fill=(160, 160, 170, 255), anchor="mm")
            return im
        return dict(clips=clips, at={k: 0.3 + i * 0.0 for i, k in enumerate(lines)}, effects=[(M.sfx_whoosh(), 0.0)],
                    end=max(SEG, 0.3 + sum(dur.values()) + 1.5), frame=frame, chapter=chapter)

    intro = title_seg({"q": f"{span} years of {plural.lower()}, in the order they were made. All from the Metropolitan "
                            f"Museum of Art."},
                      f"{plural} through time", f"{span} years in {N_ITEMS} {plural.lower()}", "Intro")
    outro = title_seg({"q": f"Which one would you use? Tell me in the comments!"},
                      "Which one would you use?", "Tell me in the comments!", "Which one would you use?")
    segs = [intro] + [item_seg(k) for k in range(N_ITEMS)] + [outro]
    m, total = L.mix(segs)
    starts = L.starts_of(segs)
    L.check_chapters(starts, total)
    wav = out / "audio.wav"
    L.write_wav(wav, m)
    print(f"動画を書き出しています({total:.0f} 秒)", flush=True)
    L.render(out / "video.mp4", wav, segs, total)
    wav.unlink()
    thumb(segs, plural, span, out / "thumbnail.jpg", L)
    title = f"{plural} Through Time: {span} Years in {N_ITEMS} Museum Objects 🔍"
    desc = [f"{span} years of {plural.lower()}, in the order they were made. Every object is from the Metropolitan "
            "Museum of Art (Open Access). Dates, places and materials come from the museum's records. 🔍", "",
            "Chapters:"]
    desc += [f"{L.stamp(st)} {sg['chapter']}" for sg, st in zip(segs, starts)]
    desc += ["", "The objects:"] + [sg["answer"] for sg in segs[1:-1]]
    desc += ["", "Images: The Metropolitan Museum of Art, Open Access (CC0). This channel is not affiliated with the museum.",
             "", f"Daily mystery close-ups: {L.CHANNEL}", f"Website: {L.SITE}/", "",
             "#history #museum #antiques #design"]
    meta = {
        "number": number,
        "theme": cat,
        "keys": [sg["key"] for sg in segs[1:-1]],
        "categories": [cat] * N_ITEMS,
        "date": datetime.now(L.TZ).date().isoformat(),
        "video": "video.mp4",
        "thumbnail": "thumbnail.jpg",
        "seconds": round(total, 1),
        "title": title[:100],
        "description": "\n".join(desc).replace("<", "‹").replace(">", "›")[:4900],
        "tags": ["history", "museum", "antiques", "design history", "metropolitan museum", plural.lower(), "timeline"],
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print(f"完了: {out / 'video.mp4'}({total:.0f} 秒)")
    print(meta["description"])


def thumb(segs, plural, span, path, L):
    """サムネイル(1280x720): 最初と最後の作品を左右に並べ、題名と年数。"""
    W, H = L.W, L.H
    img = Image.new("RGBA", (W, H), (22, 24, 32, 255))
    a = segs[1]["frame"](3.0).crop((L.PANEL_W, 0, W, H))
    b = segs[-2]["frame"](3.0).crop((L.PANEL_W, 0, W, H))
    half = (W - 40) // 2
    for k, im in enumerate((a, b)):
        im = im.resize((half, int(im.height * half / im.width)))
        img.alpha_composite(im, (k * (half + 40), 140))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 170], fill=(10, 12, 18, 235))
    d.text((W / 2, 85), f"{plural.upper()}: {span} YEARS", font=L.font(96), fill=M.GOLD + (255,), anchor="mm")
    img.convert("RGB").resize((1280, 720), Image.LANCZOS).save(path, quality=90)
