"""A small PDF writer for the ops-monitor report. Standard library only, so the Lambda needs no extra package.

It writes A4 pages with the PDF's built-in Helvetica fonts (no font file is embedded): wrapped text in a few
styles, boxes, tables that continue on the next page with their header, bookmarks for the PDF reader's side
panel, and "Page n of N" in the footer.

    doc = Document(title="Ops Monitor 2026-12-04", footer="Ops Monitor, 2026-12-04 06:00, daily run")
    doc.band("Ops Monitor: 16 issues need attention", "Run: 2026-12-04 06:00 ...")
    doc.heading("BAU", bookmark=0)
    doc.paragraph([("How to fix: ", "bold"), ("attach the volume ...", None)], fill=LIGHT_BLUE, bar=BLUE)
    doc.table([("Account", 120), ("Region", 60), ("Issue", None)], rows)
    data = doc.output()        # the PDF, as bytes

Text is a string, or a list of runs: (text, style) pairs, with the styles in STYLES. Characters these fonts
don't have are replaced: "≤" becomes "<=", "→" becomes "->", and anything else outside Windows-1252 "?".
"""
import re
import zlib
from datetime import datetime, timezone

PAGE_W, PAGE_H = 595.28, 841.89   # A4 portrait, in points (1/72 inch)
MARGIN, TOP, BOTTOM = 36, 40, 44   # side margins; space kept at the top and bottom (the footer is in the bottom one)


def rgb(code):
    return tuple(int(code[i:i + 2], 16) / 255 for i in (1, 3, 5))


INK, GREY, RED, AMBER, GREEN, BLUE, WHITE = (rgb(c) for c in (
    "#101828", "#667085", "#B42318", "#B54708", "#067647", "#175CD3", "#FFFFFF"))
DARK, BORDER, HEAD, ZEBRA = rgb("#232F3E"), rgb("#EAECF0"), rgb("#F2F4F7"), rgb("#F9FAFB")
LIGHT_BLUE, LIGHT_RED, LIGHT_AMBER, LIGHT_GREEN = rgb("#EFF8FF"), rgb("#FEF3F2"), rgb("#FFFAEB"), rgb("#ECFDF3")

FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Helvetica-Oblique"}
STYLES = {   # style: (font, colour)
    None: ("F1", INK), "bold": ("F2", INK), "italic": ("F3", GREY), "grey": ("F1", GREY), "greybold": ("F2", GREY),
    "new": ("F2", RED), "red": ("F2", RED), "amber": ("F2", AMBER), "green": ("F2", GREEN), "link": ("F1", BLUE),
    "white": ("F2", WHITE), "whitethin": ("F1", rgb("#D0D5DD")),
}

HELVETICA = (  # Helvetica, character codes 32-255 (WinAnsiEncoding), in 1/1000 of the font size
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556,
    556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 350,
    556, 350, 222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 350, 611, 350, 350, 222, 222, 333, 333, 350, 556, 1000,
    333, 1000, 500, 333, 944, 350, 500, 667, 278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611, 667, 667, 667, 667, 667, 667, 1000, 722,
    667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278, 556, 556, 556, 556, 556, 556, 556, 584,
    611, 556, 556, 556, 556, 500, 556, 500,
)
HELVETICA_BOLD = (  # Helvetica-Bold, the same codes
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611,
    611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 350,
    556, 350, 278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 350, 611, 350, 350, 278, 278, 500, 500, 350, 556, 1000,
    333, 1000, 556, 333, 944, 350, 500, 667, 278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333,
    400, 584, 333, 333, 333, 611, 556, 278, 333, 333, 365, 556, 834, 834, 834, 611, 722, 722, 722, 722, 722, 722, 1000, 722,
    667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,
    556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278, 611, 611, 611, 611, 611, 611, 611, 584,
    611, 611, 611, 611, 611, 556, 611, 556,
)
WIDTHS = {"F1": HELVETICA, "F2": HELVETICA_BOLD, "F3": HELVETICA}   # Helvetica-Oblique has Helvetica's widths

SUBSTITUTE = str.maketrans({
    "≤": "<=", "≥": ">=", "→": "->", "←": "<-", "↔": "<->", "⇒": "=>", "−": "-",
    "‐": "-", "‑": "-", "✓": "v", "✔": "v", "✗": "x", "✘": "x", " ": " ",
    " ": " ", " ": " ", "​": "", "\t": " ", "\r": ""})
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
TOKENS = re.compile(r"\n| +|[^ \n]+")


def clean(text):
    return CONTROL.sub(" ", str(text).translate(SUBSTITUTE))


def encode(text):
    """Text as the fonts' Windows-1252 bytes ("?" for what they don't have)."""
    return clean(text).replace("\n", " ").encode("cp1252", "replace")


def text_width(data, font, size):
    table = WIDTHS[font]
    return sum(table[b - 32] if b >= 32 else 0 for b in data) * size / 1000


def num(value):
    return (f"{value:.2f}".rstrip("0").rstrip(".") or "0").encode()


def colour(c):
    return b"%s %s %s" % (num(c[0]), num(c[1]), num(c[2]))


def pdf_string(data):
    out = bytearray(b"(")
    for b in data:
        if b in (0x28, 0x29, 0x5C):          # ( ) \ are escaped
            out += b"\\" + bytes([b])
        elif 32 <= b < 127:
            out.append(b)
        else:
            out += b"\\%03o" % b
    return bytes(out + b")")


def runs_of(text):
    """A string, or a list of (text, style) runs, as runs."""
    if text is None:
        return []
    if isinstance(text, str):
        return [(text, None)]
    return [(t, s) for t, s in text]


def paragraphs_of(cell):
    """A table cell as a list of paragraphs (each a list of runs). A cell is a string, a list of runs, or a list
    of those (one paragraph each)."""
    if cell is None or cell == "":
        return []
    if isinstance(cell, str):
        return [[(cell, None)]]
    if cell and all(isinstance(part, tuple) for part in cell):
        return [runs_of(cell)]
    return [runs_of(part) for part in cell if part]


def fit(data, font, size, room):
    """How many bytes from the start of data fit in room points."""
    table, total = WIDTHS[font], 0.0
    for n, b in enumerate(data):
        total += (table[b - 32] if b >= 32 else 0) * size / 1000
        if total > room:
            return n
    return len(data)


def break_at(data, n):
    """Where to break a word too long for a line (an ARN, a path): after / : - , . = when that keeps more than half."""
    for i in range(n, max(n // 2, 1), -1):
        if data[i - 1:i] in (b"/", b":", b"-", b",", b".", b"=", b"_"):
            return i
    return max(n, 1)


def wrap(runs, size, max_w):
    """The runs as lines no wider than max_w: each line a list of segments (style, bytes, x, width)."""
    lines, line, state = [], [], {"x": 0.0, "space": None}

    def push(style, data, w):
        x = state["x"]
        if line and line[-1][0] == style and abs(line[-1][2] + line[-1][3] - x) < 0.01:
            s, d, x0, w0 = line[-1]
            line[-1] = (s, d + data, x0, w0 + w)
        else:
            line.append((style, data, x, w))
        state["x"] = x + w

    def newline():
        lines.append(list(line))
        line.clear()
        state["x"], state["space"] = 0.0, None

    for text, style in runs:
        font = STYLES[style][0]
        for tok in TOKENS.findall(clean(text)):
            if tok == "\n":
                newline()
                continue
            data = tok.encode("cp1252", "replace")
            w = text_width(data, font, size)
            if tok.startswith(" "):
                if line:                       # spaces at the start of a line are dropped
                    state["space"] = (style, data, w)
                continue
            space = state["space"]
            if line and state["x"] + (space[2] if space else 0) + w > max_w:
                newline()
            elif space:
                push(*space)
            state["space"] = None
            while data and state["x"] + w > max_w:   # longer than a whole line: break it
                n = fit(data, font, size, max_w - state["x"])
                if n == 0 and line:
                    newline()
                    continue
                cut = break_at(data, max(n, 1))
                push(style, data[:cut], text_width(data[:cut], font, size))
                newline()
                data = data[cut:]
                w = text_width(data, font, size)
            if data:
                push(style, data, w)
    lines.append(list(line))
    return lines


def plain(text):
    return "".join(t for t, _ in runs_of(text))


class Document:
    def __init__(self, title="", footer=""):
        self.title, self.footer = title, footer
        self.pages = []    # each page: a list of PDF drawing operators (bytes)
        self.marks = []    # bookmarks: (level, title, page index, y)
        self.width = PAGE_W - 2 * MARGIN
        self.add_page()

    # ------------------------------------------------------------------ pages and drawing
    def add_page(self):
        self.pages.append([])
        self.y = PAGE_H - TOP

    def at_top(self):
        return self.y >= PAGE_H - TOP - 0.01

    def room(self):
        return self.y - BOTTOM

    def need(self, height):
        """Start a new page unless height points are left on this one."""
        if height > self.room() and not self.at_top():
            self.add_page()

    def space(self, height):
        if not self.at_top():
            self.y -= height

    def op(self, data):
        self.pages[-1].append(data)

    def rect(self, x, y, w, h, fill=None, stroke=None, line=0.6):
        ops = []
        if fill:
            ops.append(colour(fill) + b" rg")
        if stroke:
            ops.append(colour(stroke) + b" RG " + num(line) + b" w")
        paint = b"B" if fill and stroke else b"f" if fill else b"S"
        ops.append(b"%s %s %s %s re %s" % (num(x), num(y), num(w), num(h), paint))
        self.op(b" ".join(ops))

    def hline(self, x1, x2, y, c=BORDER, width=0.5):
        self.op(colour(c) + b" RG " + num(width) + b" w %s %s m %s %s l S" % (num(x1), num(y), num(x2), num(y)))

    def draw(self, x, baseline, segments, size):
        ops = []
        for style, data, dx, _w in segments:
            font, c = STYLES[style]
            ops.append(b"BT /%s %s Tf %s rg %s %s Td %s Tj ET" % (
                font.encode(), num(size), colour(c), num(x + dx), num(baseline), pdf_string(data)))
        if ops:
            self.op(b" ".join(ops))

    @staticmethod
    def baseline(size, lead):
        return (lead - size) / 2 + 0.8 * size   # from the top of a line

    # ------------------------------------------------------------------ content
    def bookmark(self, title, level=0):
        self.marks.append((level, plain(title), len(self.pages) - 1, self.y))

    def band(self, title, subtitle):
        """The dark title block at the top of the report."""
        t_lines = wrap([(title, "white")], 15, self.width - 24)
        s_lines = wrap([(subtitle, "whitethin")], 8.5, self.width - 24)
        h = 14 + len(t_lines) * 19 + len(s_lines) * 11.5 + 8
        self.need(h)
        self.rect(MARGIN, self.y - h, self.width, h, fill=DARK)
        y = self.y - 12
        for line in t_lines:
            self.draw(MARGIN + 12, y - 14.5, line, 15)
            y -= 19
        y -= 2
        for line in s_lines:
            self.draw(MARGIN + 12, y - 8.5, line, 8.5)
            y -= 11.5
        self.y -= h + 10

    def tiles(self, items):
        """A row of boxes: [(label, value, style)]."""
        gap, h = 6, 46
        w = (self.width - gap * (len(items) - 1)) / len(items)
        self.need(h + 10)
        for k, (label, value, style) in enumerate(items):
            x = MARGIN + k * (w + gap)
            self.rect(x, self.y - h, w, h, stroke=BORDER)
            self.draw(x + 9, self.y - 15, wrap([(label, "grey")], 8, w - 18)[0], 8)
            self.draw(x + 9, self.y - 37, wrap([(value, style)], 18, w - 18)[0], 18)
        self.y -= h + 10

    def heading(self, text, size=12, bookmark=None, mark=None, before=10, after=3, keep=48):
        """A bold heading, kept on the same page as at least keep points of what follows it. bookmark: its level in
        the bookmarks (0 or 1); mark: the bookmark's text, if not the heading's."""
        self.space(before)
        self.need(size * 1.35 + keep)
        if bookmark is not None:
            self.bookmark(mark or text, bookmark)
        runs = [(text, "bold")] if isinstance(text, str) else text
        self.paragraph(runs, size=size, after=after)

    def banner(self, text, sub="", bookmark=None):
        """A dark full-width bar that starts a part of the report (BAU, FinOps)."""
        lines = wrap([(text, "white")], 13, self.width - 24)
        s_lines = wrap([(sub, "whitethin")], 8.5, self.width - 24) if sub else []
        h = 10 + len(lines) * 17 + len(s_lines) * 11.5 + 6
        self.need(h + 60)
        if bookmark is not None:
            self.bookmark(text, bookmark)
        self.rect(MARGIN, self.y - h, self.width, h, fill=DARK)
        y = self.y - 8
        for line in lines:
            self.draw(MARGIN + 12, y - 13, line, 13)
            y -= 17
        for line in s_lines:
            self.draw(MARGIN + 12, y - 9, line, 8.5)
            y -= 11.5
        self.y -= h + 6

    def paragraph(self, text, size=9, indent=0, after=4, lead=None, fill=None, bar=None, pad=0):
        """Wrapped text. fill: a background colour; bar: a coloured bar on the left; pad: space inside the box."""
        lead = lead or size * 1.32
        inset = pad + (5 if bar else 0)
        lines = wrap(runs_of(text), size, self.width - indent - inset - pad)
        i = 0
        while i < len(lines):
            fits = int((self.room() - 2 * pad) // lead)
            left = len(lines) - i
            if fits < 1 or (fits < left and left <= 6 and not self.at_top()):   # keep short paragraphs whole
                self.add_page()
                continue
            n = min(fits, left)
            h = n * lead + 2 * pad
            if fill:
                self.rect(MARGIN + indent, self.y - h, self.width - indent, h, fill=fill)
            if bar:
                self.rect(MARGIN + indent, self.y - h, 3, h, fill=bar)
            for k in range(n):
                self.draw(MARGIN + indent + inset, self.y - pad - k * lead - self.baseline(size, lead),
                          lines[i + k], size)
            self.y -= h
            i += n
        self.y -= after

    def table(self, columns, rows, size=8, pad=3.5, header=True, zebra=True, after=8):
        """columns: [(title, width)], with one width None for the rest of the line.
        rows: per row a list of cells, or {"span": text, "fill": colour} for a row across every column (a group
        heading). A cell: a string, a list of runs, or a list of those (each starts a new line)."""
        fixed = sum(w for _, w in columns if w)
        widths = [w if w else self.width - fixed for _, w in columns]
        lead = size * 1.3
        full_page = PAGE_H - TOP - BOTTOM - (lead + 2 * pad) * 2

        def lines_of(cell, w):
            out = []
            for para in paragraphs_of(cell):
                out.extend(wrap(para, size, w - 2 * pad))
            return out or [[]]

        def draw_header():
            h = lead + 2 * pad
            self.rect(MARGIN, self.y - h, self.width, h, fill=HEAD)
            x = MARGIN
            for (title, _), w in zip(columns, widths):
                self.draw(x + pad, self.y - pad - self.baseline(size, lead), wrap([(title, "greybold")], size, w - 2 * pad)[0],
                          size)
                x += w
            self.y -= h

        if header:
            self.need(3 * (lead + 2 * pad))
            draw_header()
        for n, row in enumerate(rows):
            if isinstance(row, dict):
                cells, ws, fill = [lines_of(row["span"], self.width)], [self.width], row.get("fill", HEAD)
            else:
                cells, ws = [lines_of(c, w) for c, w in zip(row, widths)], widths
                fill = ZEBRA if zebra and n % 2 else None
            total, start = max(len(c) for c in cells), 0
            while start < total:
                fits = int((self.room() - 2 * pad) // lead)
                left = total - start
                if fits < 1 or (fits < left and left * lead <= full_page and not self.at_top()):
                    self.add_page()             # the row fits on a new page: don't split it
                    if header:
                        draw_header()
                    continue
                k = min(fits, left)
                h = k * lead + 2 * pad
                if fill:
                    self.rect(MARGIN, self.y - h, self.width, h, fill=fill)
                x = MARGIN
                for lines, w in zip(cells, ws):
                    for j, line in enumerate(lines[start:start + k]):
                        self.draw(x + pad, self.y - pad - j * lead - self.baseline(size, lead), line, size)
                    x += w
                self.hline(MARGIN, MARGIN + self.width, self.y - h)
                self.y -= h
                start += k
        self.y -= after

    # ------------------------------------------------------------------ the file
    def footer_ops(self, index, count):
        size, y = 7.5, BOTTOM - 22
        right = [("Page %d of %d" % (index + 1, count), "grey")]
        right_w = sum(text_width(encode(t), STYLES[s][0], size) for t, s in right)
        left = wrap([(self.footer, "grey")], size, PAGE_W - 2 * MARGIN - right_w - 20)[0]
        ops = [colour(BORDER) + b" RG 0.5 w %s %s m %s %s l S" % (num(MARGIN), num(y + 10), num(PAGE_W - MARGIN),
                                                                    num(y + 10))]
        for style, data, dx, _w in left + [(s, encode(t), PAGE_W - 2 * MARGIN - right_w, 0) for t, s in right]:
            font, c = STYLES[style]
            ops.append(b"BT /%s %s Tf %s rg %s %s Td %s Tj ET" % (font.encode(), num(size), colour(c),
                                                                   num(MARGIN + dx), num(y), pdf_string(data)))
        return ops

    def output(self):
        objs = []

        def add(body=None):
            objs.append(body)
            return len(objs)

        catalog, pages = add(), add()
        fonts = {key: add(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % name.encode())
                 for key, name in FONTS.items()}
        resources = b"<< /Font << " + b" ".join(b"/%s %d 0 R" % (k.encode(), v) for k, v in fonts.items()) + b" >> >>"
        page_ids = []
        for index, content in enumerate(self.pages):
            stream = zlib.compress(b"\n".join(content + self.footer_ops(index, len(self.pages))))
            contents = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
            page_ids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Resources %s /Contents %d 0 R >>"
                                % (pages, num(PAGE_W), num(PAGE_H), resources, contents)))
        objs[pages - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % p for p in page_ids),
                                                                       len(page_ids))
        outlines = self.outline(add, objs, page_ids)
        objs[catalog - 1] = (b"<< /Type /Catalog /Pages %d 0 R" % pages
                             + (b" /Outlines %d 0 R /PageMode /UseOutlines" % outlines if outlines else b"") + b" >>")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S").encode()
        info = add(b"<< /Title " + pdf_string(encode(self.title)) + b" /Producer (ops-monitor) /CreationDate (D:"
                   + stamp + b"Z) >>")
        out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for number, body in enumerate(objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
        out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(objs) + 1, catalog, info, xref)
        return bytes(out)

    def outline(self, add, objs, page_ids):
        """The bookmarks: level 0 entries, each with its level 1 entries under it."""
        if not self.marks:
            return None
        root, top = add(), []
        for level, title, page, y in self.marks:
            node = {"id": add(), "title": title, "page": page, "y": y, "kids": []}
            if level == 0 or not top:
                node["parent"] = root
                top.append(node)
            else:
                node["parent"] = top[-1]["id"]
                top[-1]["kids"].append(node)

        def write(siblings):
            for k, node in enumerate(siblings):
                parts = [b"/Title " + pdf_string(encode(node["title"])), b"/Parent %d 0 R" % node["parent"],
                         b"/Dest [%d 0 R /XYZ null %s null]" % (page_ids[node["page"]], num(min(node["y"] + 6, PAGE_H)))]
                if k:
                    parts.append(b"/Prev %d 0 R" % siblings[k - 1]["id"])
                if k < len(siblings) - 1:
                    parts.append(b"/Next %d 0 R" % siblings[k + 1]["id"])
                if node["kids"]:
                    parts += [b"/First %d 0 R" % node["kids"][0]["id"], b"/Last %d 0 R" % node["kids"][-1]["id"],
                              b"/Count %d" % len(node["kids"])]
                    write(node["kids"])
                objs[node["id"] - 1] = b"<< " + b" ".join(parts) + b" >>"

        write(top)
        count = len(top) + sum(len(n["kids"]) for n in top)
        objs[root - 1] = b"<< /Type /Outlines /First %d 0 R /Last %d 0 R /Count %d >>" % (top[0]["id"], top[-1]["id"],
                                                                                         count)
        return root
