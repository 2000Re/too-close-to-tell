"""視聴者の「この種類の物を見たい」リクエスト(12/5 の議題9、2026-12-05〜。今はオフ)。

Wait, That Big? の国のリクエストと同じ作り:
- scan_requests.py が毎日、最近の動画のコメントから物の種類(catalog.CATEGORIES: 時計・ティーポット・刀など)の名前を拾い、
  requests_candidates.md に一覧を作る
- 出したいものをユーザーが requests.json に書き足す(自動では足さない)。例:
    [{"id": 1, "category": "clock", "note": "#45 のコメント", "added": "2026-12-20"}]
- ENABLED が True のとき、まだ出していないリクエストの種類を先に出す(priority: true を先に、あとは古い順)。台所の回は除く。
  題名の頭に「Viewer request:」。投稿すると youtube_upload.py が done と video_id を書く
- コメントの本文と書いた人の名前は残さない
"""
import json
import re
import unicodedata
from pathlib import Path

import catalog as K

ENABLED = False           # TCTT の「選択肢なし」の実験が終わってから True にする
ROOT = Path(__file__).resolve().parent
FILE = ROOT / "requests.json"
IRREGULAR = {"watch": "watches", "glass": "glasses", "knife": "knives", "shoe": "shoes", "scissors": "scissors",
             "chess piece": "chess pieces", "suit of armor": "suits of armor", "mortar and pestle": "mortars and pestles"}


def _fold(s):
    return unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", s)).encode("ascii", "ignore").decode().lower()


def aliases():
    """{小文字の言い方: catalog.CATEGORIES の key}。名前・ラベル(冠詞を除く)・その複数形。"""
    out = {}
    for cat, (queries, names, _banned, label, tag) in K.CATEGORIES.items():
        words = set(queries) | set(names) | {tag, re.sub(r"^(a|an|the|pair of) ", "", label)}
        for w in list(words):
            w = _fold(w)
            words |= {IRREGULAR.get(w, w + "s")}
        for w in words:
            w = _fold(w)
            if len(w) >= 3:
                out.setdefault(w, cat)
    return out


ALIASES = aliases()


def find_in_text(text):
    low = " " + re.sub(r"[^\w' .-]", " ", _fold(text)) + " "
    found = []
    for a in sorted(ALIASES, key=len, reverse=True):
        pat = rf"(?<![\w]){re.escape(a)}(?![\w])"
        if re.search(pat, low):
            if ALIASES[a] not in found:
                found.append(ALIASES[a])
            low = re.sub(pat, " ", low)
    return found


def load():
    try:
        return json.loads(FILE.read_text() or "[]")
    except (OSError, ValueError):
        return []


def pick():
    if not ENABLED:
        return None
    for r in sorted(load(), key=lambda r: (not r.get("priority"), r.get("id", 0))):
        if not r.get("done") and r.get("category") in K.CATEGORIES:
            return r
    return None
