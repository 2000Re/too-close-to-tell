"""どアップから始めて、答えで一気に引く動画(1080x1920・30fps)。

  0秒〜      どアップ。「WHAT IS IT? / Guess before it zooms out!」と3択。少しずつ引く(ヒントが増える)
  残り3秒    3・2・1
  答え       一気に全体まで引いて、正解の選択肢が光る。作品の情報
  最後       「Did you get it right? Tell me in the comments!」
"""
import math

from PIL import Image, ImageDraw, ImageFilter

import media as M
from media import W, H

CREDIT = "The Metropolitan Museum of Art · Open Access (CC0)"
STORY_WIDER = 1.4        # 冒頭の案(2026-12-08 のサンプル)で、最初の寄りをこの倍だけ引く
HINT_ZOOM = 2.3          # 答えまでに、最初の幅のこの倍まで引く
THINK = 3.0              # 「Last chance」から答えまでの秒数(3・2・1)


def make_canvas(img):
    """写真を暗い背景(展示ケースのよう)の上に、縁をなじませて置く。引ききったときに全体が 9:16 に収まる大きさ。"""
    iw, ih = img.size
    full_w = max(iw, ih * W / H) * 1.06
    cwi, chi = int(full_w), int(full_w * H / W)
    pad_x, pad_y = (cwi - iw) // 2, (chi - ih) // 2
    canvas = Image.new("RGB", (cwi, chi), (12, 14, 20))
    mask = Image.new("L", img.size, 0)
    feather = int(min(iw, ih) * 0.07)
    ImageDraw.Draw(mask).rounded_rectangle([feather, feather, iw - feather, ih - feather], radius=feather, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(feather * 0.7))
    canvas.paste(img, (pad_x, pad_y), mask)
    return canvas, pad_x, pad_y


HEADER_H = 270      # 冒頭の帯の版の、上の帯の高さ
READ_SEC = 2.4      # 答えのあと、画面の作品名・説明・年数を読める時間(読み上げはしないので)

# 毎回ちがう言い回し(繰り返しの多い動画に見えないように)。番号で回すので、同じ番号なら作り直しても同じ
LINES = {
    "q": ["What is it?", "Can you tell what this is?", "What are we looking at?", "Any idea what this is?",
          "What could this be?"],
    "lock": ["Lock in your answer!", "Make your pick!", "Got a guess?", "Choose one!", "Final answer?"],
    # 選択肢なしの回(2026-12-05〜)
    "c_none": ["No choices this time. Type your guess in the comments!", "No hints. Comment your guess!",
               "Think you know? Drop your guess in the comments!"],
    "lock_none": ["Got a guess?", "Final answer?", "Lock in your guess!"],
    # 最後の一言: 答えをコメントしたくなる問いと、毎日続くシリーズだと伝える一言(登録につなげる。2026-11-21〜)
    "outro": ["What did you guess? Follow for a new mystery object every day!",
              "Tell me your guess, and follow for tomorrow's object!",
              "Did it fool you? Follow for a new close-up every day!",
              "Comment your first guess, and follow for more!",
              "How fast did you get it? Follow for daily mystery objects!"],
}


# 昔の台所・家事の道具の回(catalog.KITCHEN)の言い回し
KITCHEN_LINES = {
    # 2026-11-29〜 「何に使った？」を当てる(選択肢は使い方。catalog.USES)
    "q": ["This old everyday tool looks strange up close. What was it used for?",
          "People used this every day long ago. What was it for?",
          "An old everyday tool, way too close. What did people use it for?"],
    "outro": ["Would you still use this today? Tell me below, and follow for more!",
              "Did it fool you? Follow for more strange old tools!",
              "Have you ever seen one of these? Comment below!"],
}


def vary(number, key, kitchen=False):
    opts = KITCHEN_LINES[key] if kitchen and key in KITCHEN_LINES else LINES[key]
    return opts[(number + sum(map(ord, key))) % len(opts)]


def render(img, spot, text, tts, out):
    """img: 写真、spot: spot.choose() の結果、text: describe.texts() の結果。秒数を返す。"""
    canvas, pad_x, pad_y = make_canvas(img)
    cw, ch = canvas.size
    sx, sy, start_w = spot[0] + pad_x, spot[1] + pad_y, spot[2]
    # 引ききったときは、物全体がゆとりをもって収まる範囲(写真全体ではなく)。上の文字と下の答えの帯の分も空ける
    x0, y0, x1, y1 = spot[3]
    ex, ey = (x0 + x1) / 2 + pad_x, (y0 + y1) / 2 + pad_y + (y1 - y0) * 0.10
    end_w = min(max((x1 - x0) * 1.3, (y1 - y0) * 1.85 * W / H), cw, ch * W / H)

    no_choices = bool(text.get("no_choices"))
    story = bool(text.get("_story") and text.get("story_q"))
    if story:                     # 冒頭の案: いつ・どこの物かを言ってから問う。最初の絵も STORY_WIDER 倍引く
        start_w *= STORY_WIDER
    lines = {
        "q": (text["story_q"] + (" What was it for?" if text.get("kitchen") else " What is it?")) if story else
             vary(text.get("number", 1), "q", text.get("kitchen")),
        "c": vary(text.get("number", 1), "c_none") if no_choices else text["say_choices"],
        "lock": vary(text.get("number", 1), "lock_none" if no_choices else "lock"),
        "ans": text["say_answer"],
        # 作品の説明(say_info)は読み上げず、画面に出すだけ(2026-11-21〜。答えのあとに離れる人が多かったので短くした)
        "outro": (text.get("teaser") or {}).get("outro") or vary(text.get("number", 1), "outro", text.get("kitchen")),
    }
    clips, dur = M.say_all(tts, lines)
    at = {"q": 0.1}
    # 間は短めに(1本 18 秒前後。長いと最後まで見てもらいにくい)
    at["c"] = at["q"] + dur["q"] + 0.15
    at["lock"] = at["c"] + dur["c"] + 0.15
    reveal = at["lock"] + dur["lock"] + THINK
    pull = (reveal, reveal + 1.3)
    at["ans"] = pull[1] - 0.2
    at["info"] = at["ans"] + 0.25               # 答えを言い始めたら、作品名・説明・年数を画面に出す
    at["outro"] = at["ans"] + dur["ans"] + 0.3
    # 画面の説明を読める時間を READ_SEC 以上とる。最後の間は 0.3 秒(くり返し再生につなげやすく)
    end = max(at["outro"] + dur["outro"] + 0.3, at["info"] + 0.4 + READ_SEC)
    effects = [(M.sfx_whoosh(), 0.0), *M.countdown_ticks(reveal), (M.sfx_whoosh(), pull[0]), (M.sfx_ding(), at["ans"])]
    wav = out / "audio.wav"
    M.write_audio(wav, end, clips, at, effects)

    def camera(t):
        w_hint = start_w * HINT_ZOOM
        if t < pull[0]:
            return sx, sy, start_w * HINT_ZOOM ** ((t / pull[0]) ** 1.3)
        u = M.ease((t - pull[0]) / (pull[1] - pull[0]))
        return sx + (ex - sx) * u, sy + (ey - sy) * u, math.exp(math.log(w_hint) + (math.log(end_w) - math.log(w_hint)) * u)

    def view(t):
        cx, cy, w = camera(t)
        w = min(w, cw, ch * W / H)
        h = w * H / W
        x0 = min(max(0.0, cx - w / 2), cw - w)
        y0 = min(max(0.0, cy - h / 2), ch - h)
        return canvas.resize((W, H), Image.Resampling.BICUBIC, box=(x0, y0, x0 + w, y0 + h)).convert("RGBA")

    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))            # 上下の暗い帯(文字を読みやすく)
    sd = ImageDraw.Draw(shade)
    for y in range(0, 360):
        sd.line([0, y, W, y], fill=(6, 8, 14, int(215 * (1 - y / 360) ** 1.4)))
    for y in range(H - 520, H):
        sd.line([0, y, W, y], fill=(6, 8, 14, int(225 * ((y - (H - 520)) / 520) ** 1.2)))

    kicker = M.text_layer(["WHAT WAS IT FOR?" if text.get("kitchen") else "WHAT IS IT?"],
                          M.font(M.SANS_BOLD, 80 if text.get("kitchen") else 88), M.WHITE, shadow=230)
    # 冒頭の帯の版(2026-11-28〜): 上に暗い帯を置き、問いと3択を最初のコマから帯の中に出す(Wait, That Big? の冒頭に
    # 合わせた。「視聴を継続」が 13〜31% と低かったため)。下の選択肢が読み上げで出始めたら、帯の中の3択は消える
    header = bool(text.get("header"))
    band = mini_row = None
    if header:
        band = Image.new("RGBA", (W, HEADER_H + 40), (0, 0, 0, 0))
        bd = ImageDraw.Draw(band)
        bd.rectangle([0, 0, W, HEADER_H], fill=(8, 10, 16, 238))
        for k in range(40):
            bd.line([0, HEADER_H + k, W, HEADER_H + k], fill=(8, 10, 16, int(238 * (1 - k / 40) ** 2)))
        minis = [M.pill(c, (220, 220, 230), w=300, hgt=64, size=30) for c in text["choices"]]
        gap = 6
        mini_row = Image.new("RGBA", (sum(m.width for m in minis) + gap * 2, minis[0].height), (0, 0, 0, 0))
        x = 0
        for m in minis:
            mini_row.alpha_composite(m, (x, 0))
            x += m.width + gap
    # 2026-11-29〜 100年以上前の物は、最初から年数を出す(「古い物の謎」だと一瞬で伝える)
    sub_text = "What was it used for?" if text.get("kitchen") else "Guess before it zooms out!"
    if text.get("age_line"):
        sub_text = f"{text['age_line'][:-1]}. {sub_text}"
    sub = M.text_layer([sub_text], M.font(M.SANS_BOLD, 40), M.GOLD + (255,), shadow=220)
    if story:
        kicker = M.text_layer([text["story_big"]], M.font(M.SANS_BOLD, 84), M.GOLD + (255,), shadow=230)
        q2 = "What was it for?" if text.get("kitchen") else "What is it?"
        sub = M.text_layer([f"{text['story_sub']}. {q2}" if text.get("story_sub") else q2],
                           M.font(M.SANS_BOLD, 52), M.WHITE, shadow=230)
    pills = [M.pill(c, (220, 220, 230), w=320, size=34) for c in text["choices"]]
    right = M.pill(text["choices"][text["correct"]], (220, 220, 230), w=320, size=34, glow=True)
    prompt = M.text_layer(["Comment your guess below!"], M.font(M.SANS_BOLD, 46), (235, 235, 240, 255), shadow=230)
    f_count = M.font(M.SANS_BOLD, 150)
    t_lines, t_font = M.fit_lines(text["title"], M.SANS_BOLD, W - 160, [56, 50, 44, 40], max_lines=2)
    title = M.text_layer(t_lines, t_font, M.GOLD + (255,), shadow=230, spacing=1.1)
    m_lines, m_font = M.fit_lines(text["meta"], M.SANS, W - 160, [32, 28, 26], max_lines=2)
    meta = M.text_layer(m_lines, m_font, (235, 235, 240, 255), shadow=220)
    credit = M.text_layer([CREDIT], M.font(M.SANS, 24), (190, 195, 210, 235), shadow=180)
    age_line = (M.text_layer([text["age_line"]], M.font(M.SANS_BOLD, 72), M.GOLD + (255,), shadow=240)
                if text.get("age_line") else None)
    info_h = title.height + meta.height + 10
    info_y = 1665                                  # 選択肢の下

    def frame(t):
        im = view(t)
        im.alpha_composite(shade)
        if header:
            im.alpha_composite(band, (0, 0))
            im.alpha_composite(kicker, (0, 40))
            a_mini = 1 - M.ease((t - at["c"]) / 0.3)
            if a_mini > 0:
                im.alpha_composite(M.with_alpha(mini_row, a_mini), ((W - mini_row.width) // 2, 180))
            a_sub = (1 - a_mini) * (1 - M.ease((t - pull[0]) / 0.3))     # 3択が消えたあとは、いつもの一言
            if a_sub > 0:
                im.alpha_composite(M.with_alpha(sub, a_sub), (0, 180))
        else:
            im.alpha_composite(kicker, (0, 90))
            a_sub = 1 - M.ease((t - pull[0]) / 0.3)
            if a_sub > 0:
                im.alpha_composite(M.with_alpha(sub, a_sub), (0, 200))
        if 0 < reveal - t <= THINK:                            # 3・2・1
            n = math.ceil(reveal - t)
            ph = (reveal - t) - (n - 1)
            a = M.ease(ph / 0.25) * M.ease((1 - ph + 0.6) / 0.6)
            ImageDraw.Draw(im).text((W / 2, 1390), str(n), font=f_count, fill=(255, 255, 255, int(255 * a)),
                                    anchor="mm", stroke_width=8, stroke_fill=(10, 12, 18, int(255 * a)))
        rr = M.ease((t - at["ans"]) / 0.3)
        if no_choices:                                         # 選択肢なしの回: 答えのときに正解だけを真ん中に出す
            if rr > 0:
                im.alpha_composite(M.with_alpha(right, rr), ((W - right.width) // 2, 1505))
            elif 0 < M.ease((t - at["c"]) / 0.3):
                im.alpha_composite(M.with_alpha(prompt, M.ease((t - at["c"]) / 0.3)), (0, 1515))
        for k, pl in enumerate([] if no_choices else pills):                         # 3択(順に出す)。答えで正解が光り、ほかは暗くなる
            px = 20 + k * 345
            a_in = M.ease((t - at["c"] - 0.35 * k) / 0.25)
            if k == text["correct"] and rr > 0:
                im.alpha_composite(M.with_alpha(pl, 1 - rr), (px, 1505))
                im.alpha_composite(M.with_alpha(right, rr), (px, 1505))
            elif a_in > 0:
                im.alpha_composite(M.with_alpha(pl, a_in * (1 - 0.7 * rr)), (px, 1505))
        M.timer_bar(im, t, 0.0, reveal, y=1690)
        ri = M.ease((t - at["info"]) / 0.4)
        if ri > 0:
            M.band(im, info_y - 14, info_y + info_h + 4, ri, x0=60, x1=W - 60)
            im.alpha_composite(M.with_alpha(title, ri), (0, info_y - 8))
            im.alpha_composite(M.with_alpha(meta, ri), (0, info_y + title.height))
            if age_line is not None:                           # 「Over 330 years old!」(3・2・1 の数字があった場所)
                M.band(im, 1338, 1340 + age_line.height + 6, ri * 0.8, x0=110, x1=W - 110)
                im.alpha_composite(M.with_alpha(age_line, ri), (0, 1340))
        im.alpha_composite(credit, (0, 1868))
        return im

    M.render(out / "video.mp4", wav, end, frame)
    # サイトの一覧に出す、どアップの1枚(文字なし・答えが分からない)
    view(0.0).convert("RGB").resize((360, 640), Image.Resampling.LANCZOS).save(out / "closeup.jpg", quality=85)
    # サムネイル用に、答えの場面の1枚も残す
    frame(at["info"] + 1.0).convert("RGB").save(out / "reveal.jpg", quality=90)
    return end
