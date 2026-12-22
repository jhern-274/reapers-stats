"""Tournament summary as one shareable PNG: the player table (every column, no scrolling)
plus team summary, team AVG by game and tournament leaders. Drawn with Pillow in the
same colors as the Summary tab.
"""
import io

from PIL import Image, ImageDraw

from card_export import _font, _gradient

BG = (24, 28, 39)
PANEL = (32, 37, 51)
ROW_ALT = (37, 42, 57)
LINE = (58, 64, 82)
TEXT = (236, 238, 244)
MUTED = (160, 166, 182)
HEAD_TOP, HEAD_BOT = (194, 85, 127), (143, 61, 110)
AVG_BG = (176, 76, 120)
RATE_BG = (52, 44, 62)
BEST_BG = (40, 84, 62)
PAD = 32


def _w(text, font):
    return font.getlength(str(text))


def _header_bar(img, box, text, font):
    x0, y0, x1, y1 = box
    img.paste(_gradient((x1 - x0, y1 - y0), [(0, HEAD_TOP), (1, HEAD_BOT)], 180), (x0, y0))
    ImageDraw.Draw(img).text(((x0 + x1) / 2, (y0 + y1) / 2), text, font=font, fill=(255, 255, 255), anchor="mm")


def _fit(text, font, max_w):
    """text, shortened with … so it fits max_w."""
    if _w(text, font) <= max_w:
        return text
    while text and _w(text + "…", font) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


def render_summary_png(d: dict) -> bytes:
    """d: title, subtitle, game_heads [(label, sub)], cols [label], rate_cols [label],
    rows [{rank, name, games [str], cols [str], rates [str], avg}], tiles [(label, value, highlight)],
    by_game [(label, h_ab, avg, best)], leaders [(label, value)], note."""
    f_title, f_sub = _font(40, 800), _font(22, 500)
    f_head, f_head_sub = _font(21, 800), _font(15, 600)
    f_cell, f_cell_b, f_avg = _font(22, 500), _font(22, 700), _font(24, 800)
    f_card, f_tile_k, f_tile_v = _font(24, 800), _font(17, 700), _font(38, 900)
    f_small, f_note = _font(20, 500), _font(17, 400)

    # column widths from content
    heads = (["#", "Player"] + [g[0] for g in d["game_heads"]] + ["H/AB"] + d["cols"] + d["rate_cols"] + ["AVG"])
    subs = ["", ""] + [g[1] for g in d["game_heads"]] + [""] * (1 + len(d["cols"]) + len(d["rate_cols"]) + 1)
    n_g = len(d["game_heads"])
    split = lambda sb: (" ".join(sb.split(" ")[:2]), " ".join(sb.split(" ")[2:])) if sb else ("", "")
    widths = []
    for i, h in enumerate(heads):
        vals = []
        for r in d["rows"]:
            cells = [str(r["rank"]), r["name"]] + r["games"] + [r["h_ab"]] + r["cols"] + r["rates"] + [r["avg"]]
            vals.append(cells[i])
        w = max([_w(h, f_head)] + [min(max(_w(x, f_head_sub) for x in split(subs[i])), 150)]
                + [_w(v, f_cell_b) for v in vals])
        widths.append(int(w) + (28 if i else 20))
    table_w = sum(widths)
    W = max(table_w, 1100) + 2 * PAD

    head_h, row_h = 92 if n_g else 52, 46
    table_h = head_h + row_h * len(d["rows"])
    card_h = 300
    H = PAD + 110 + table_h + 30 + card_h + 70
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)

    # title
    dr.text((PAD, PAD), d["title"], font=f_title, fill=TEXT)
    dr.text((PAD, PAD + 54), d["subtitle"], font=f_sub, fill=MUTED)

    # table
    x0, y0 = PAD, PAD + 110
    img.paste(_gradient((table_w, head_h), [(0, HEAD_TOP), (1, HEAD_BOT)], 180), (x0, y0))
    x = x0
    for i, (h, sb) in enumerate(zip(heads, subs)):
        cx = x + widths[i] / 2
        if i == len(heads) - 1:
            dr.rectangle((x, y0, x + widths[i], y0 + head_h), fill=HEAD_BOT)
        if sb:
            l1, l2 = split(sb)
            dr.text((cx, y0 + 24), h, font=f_head, fill=(255, 255, 255), anchor="mm")
            dr.text((cx, y0 + 52), l1, font=f_head_sub, fill=(255, 230, 240), anchor="mm")
            dr.text((cx, y0 + 72), _fit(l2, f_head_sub, widths[i] - 10), font=f_head_sub, fill=(255, 230, 240), anchor="mm")
        else:
            dr.text((x + 14, y0 + head_h / 2) if i == 1 else (cx, y0 + head_h / 2), h, font=f_head,
                    fill=(255, 255, 255), anchor="lm" if i == 1 else "mm")
        x += widths[i]
    rate_start = 2 + n_g + 1 + len(d["cols"])
    for ri, r in enumerate(d["rows"]):
        y = y0 + head_h + ri * row_h
        dr.rectangle((x0, y, x0 + table_w, y + row_h), fill=ROW_ALT if ri % 2 else PANEL)
        cells = [str(r["rank"]), r["name"]] + r["games"] + [r["h_ab"]] + r["cols"] + r["rates"] + [r["avg"]]
        x = x0
        for i, v in enumerate(cells):
            if rate_start <= i < len(cells) - 1:
                dr.rectangle((x, y, x + widths[i], y + row_h), fill=RATE_BG)
            if i == len(cells) - 1:
                dr.rectangle((x, y, x + widths[i], y + row_h), fill=AVG_BG)
            font = f_avg if i == len(cells) - 1 else (f_cell_b if i in (1, 2 + n_g) or i >= rate_start else f_cell)
            fill = MUTED if (i == 0 or v == "—") else TEXT
            if i == 1:
                dr.text((x + 14, y + row_h / 2), v, font=font, fill=fill, anchor="lm")
            else:
                dr.text((x + widths[i] / 2, y + row_h / 2), v, font=font, fill=fill, anchor="mm")
            x += widths[i]
        dr.line((x0, y + row_h - 1, x0 + table_w, y + row_h - 1), fill=LINE)

    # cards
    cy = y0 + table_h + 30
    gap = 20
    cw = (W - 2 * PAD - 2 * gap) // 3
    boxes = [(PAD + i * (cw + gap), cy, PAD + i * (cw + gap) + cw, cy + card_h) for i in range(3)]
    for b, title in zip(boxes, ("Team Summary", "Team AVG by Game", "Tournament Leaders")):
        dr.rounded_rectangle(b, 14, fill=PANEL, outline=LINE, width=2)
        _header_bar(img, (b[0] + 2, b[1] + 2, b[2] - 2, b[1] + 48), title, f_card)
    dr = ImageDraw.Draw(img)

    # team tiles: 3 per row
    tiles = d["tiles"]
    tw, th = (cw - 40) // 3, 104
    for i, (k, v, hi) in enumerate(tiles):
        tx = boxes[0][0] + 12 + (i % 3) * (tw + 8)
        ty = boxes[0][1] + 62 + (i // 3) * (th + 10)
        if hi:
            img.paste(_gradient((tw, th), [(0, HEAD_TOP), (1, HEAD_BOT)], 180), (tx, ty))
        else:
            dr.rounded_rectangle((tx, ty, tx + tw, ty + th), 10, fill=ROW_ALT)
        dr.text((tx + tw / 2, ty + 26), k, font=f_tile_k, fill=(255, 255, 255) if hi else MUTED, anchor="mm")
        dr.text((tx + tw / 2, ty + 68), str(v), font=f_tile_v, fill=(255, 255, 255) if hi else TEXT, anchor="mm")

    # team AVG by game
    bx0, by = boxes[1][0], boxes[1][1] + 58
    rh = min(34, (card_h - 70) // max(len(d["by_game"]) + 1, 1))
    cols_x = (bx0 + 18, bx0 + cw * 0.55, bx0 + cw - 40)
    for lab, x in zip(("Game", "Hits / AB", "AVG"), cols_x):
        dr.text((x, by + rh / 2), lab, font=f_tile_k, fill=MUTED, anchor="lm" if x == cols_x[0] else "mm")
    for i, (lab, hab, avg, best) in enumerate(d["by_game"]):
        y = by + rh * (i + 1)
        if best:
            dr.rectangle((bx0 + 2, y, bx0 + cw - 2, y + rh), fill=BEST_BG)
        f = f_cell_b if best else f_small
        dr.text((cols_x[0], y + rh / 2), lab, font=f, fill=TEXT, anchor="lm")
        dr.text((cols_x[1], y + rh / 2), hab, font=f, fill=TEXT, anchor="mm")
        dr.text((cols_x[2], y + rh / 2), avg, font=f, fill=TEXT, anchor="mm")

    # leaders
    lx0, ly = boxes[2][0], boxes[2][1] + 62
    lh = min(38, (card_h - 74) // max(len(d["leaders"]), 1))
    for i, (lab, val) in enumerate(d["leaders"]):
        y = ly + i * lh
        dr.text((lx0 + 18, y + lh / 2), lab, font=f_cell_b, fill=TEXT, anchor="lm")
        vf = f_small
        while _w(val, vf) > cw * 0.55 and vf.size > 12:
            vf = _font(vf.size - 1, 500)
        dr.text((lx0 + cw - 18, y + lh / 2), val, font=vf, fill=TEXT, anchor="rm")

    dr.text((PAD, H - 44), d.get("note", ""), font=f_note, fill=MUTED)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
