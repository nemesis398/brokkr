"""Tables of three and five columns, plain or with one highlighted column.

brokkr fills no table, so a table is drawn: each column is one field (a heading and five rows, the rows in the
field's second style), and the lines between the rows are separate shapes on a fixed pitch (an exact line
height and the space before each row only, which renderers agree on). That makes a slide two to five elements:
`text` is the column heading and `detail` is its list of five rows, each on one line. The lines stay where
they are, so give a column the five rows it was drawn for.
"""
from . import _textkit as tk

PT = tk.PT
ROWS = 5
HEAD, LINE, GAPPT = 24, 20, 24  # pt: the heading's line, a row's line (each at least its type), the space before a row
TOP = 1900000
TEXT_Y = TOP + 120000  # the text boxes start a little below the highlight's bar
INSET = 45720  # the top inset of a text box
SIZES = {3: (1, 3), 5: (3, None)}  # heading and row body level by the number of columns (None: caption)


def table(columns, highlight):
    def draw(slide, ctx):
        i, M = ctx.ids, ctx.M
        colw = ctx.CW // columns
        head_pt, row_pt = (ctx.BODY[n] if n else ctx.CAPTION_PT for n in SIZES[columns])
        head, line = tk.line(HEAD, head_pt), tk.line(LINE, row_pt)
        pitch = line + GAPPT
        base = TEXT_Y + INSET + head * PT  # the foot of the heading line
        first_row = base + GAPPT * PT
        bottom = first_row + ((ROWS - 1) * pitch + line) * PT + 12 * PT  # the line under the last row
        out = []
        for k in range(columns):
            x, parts = M + k * colw, []
            hot = k == highlight
            if hot:
                parts += [ctx.panel(i(), "Highlight", (x, TOP, colw, bottom + 120000 - TOP)),
                          ctx.bar(i(), "Highlight bar", (x, TOP, colw, 38100),
                                  radius=ctx.style and ctx.style.panel_radius)]
            paras = [tk.para(f"[Column {k + 1}]" if k else "[Criterion]", head_pt, True, "accent1" if hot else "tx1",
                             tk.spacing(line=head))]
            paras += [tk.para(f"[Row {r + 1}]" if k else f"[Row {r + 1} label]", row_pt, False, "tx1",
                              tk.spacing(line=line, before=GAPPT)) for r in range(ROWS)]
            parts.append(tk.tbox(ctx, f"Column text {k + 1}", (x + 100000, TEXT_Y, colw - 200000,
                                                                 INSET * 2 + (head + ROWS * pitch) * PT), paras))
            out.append(ctx.group(i(), f"Column {k + 1}", parts))
        for r in range(ROWS + 1):  # the lines: under the heading, between the rows, under the last row
            y = base + (GAPPT - 12 + r * pitch) * PT
            out.append(ctx.rect(i(), f"Rule {r + 1}", (M, y, ctx.CW, 19050 if r == 0 else 9525), fill="tx2"))
        ctx.add(slide, "".join(out) + ctx.note())
    return draw


def compositions(ctx):
    out = []
    for columns in (3, 5):
        out.append(dict(name=f"table-{columns}-columns", title=f"A table of {columns} columns and five rows",
                        tags=["table"], layout="Title Only", kind="table", count=columns, variant=1,
                        draw=table(columns, None)))
        out.append(dict(name=f"table-{columns}-highlight",
                        title=f"A table of {columns} columns with one column highlighted",
                        tags=["table"], layout="Title Only", kind="table", count=columns, variant=2,
                        draw=table(columns, columns // 2)))
    return out
