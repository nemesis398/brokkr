"""A helper for the text-and-detail compositions (numbered, comparison, table, next steps, closing): a text box
whose paragraphs each carry their own spacing, which ctx.text does not do (it gives every paragraph one ppr).

Not a composition module: the registry skips names that start with an underscore."""
import re

PT = 12700  # one point in EMU
BOLD = ' b="1"'  # the attribute of a bold run


def spacing(line=None, before=0, after=0):
    """The pPr children for an exact line height and the space before and after, all in points."""
    out = f'<a:lnSpc><a:spcPts val="{round(line * 100)}"/></a:lnSpc>' if line else ""
    return out + f'<a:spcBef><a:spcPts val="{round(before * 100)}"/></a:spcBef>' \
                 f'<a:spcAft><a:spcPts val="{round(after * 100)}"/></a:spcAft>'


def line(pt, size):
    """An exact line height of at least PT points that is never shorter than its type, SIZE in hundredths of a
    point: a larger scale grows the line instead of setting glyphs taller than it."""
    return max(pt, -(-size // 100))


def para(text, size, bold=False, color="tx1", ppr="", algn=None):
    p_pr = f'<a:pPr algn="{algn}">{ppr}</a:pPr>' if algn else (f"<a:pPr>{ppr}</a:pPr>" if ppr else "")
    return (f'<a:p>{p_pr}<a:r><a:rPr lang="en-US" sz="{size}"{BOLD if bold else ""}>'
            f'<a:solidFill><a:schemeClr val="{color}"/></a:solidFill></a:rPr><a:t>{text}</a:t></a:r>'
            f'<a:endParaRPr lang="en-US" sz="{size}"/></a:p>')


def tbox(ctx, name, box, paras, anchor=None):
    """A text box (ctx.text's frame) holding these paragraphs, built with para()."""
    xml = ctx.text(ctx.ids(), name, box, [("x", ctx.CAPTION_PT)], anchor=anchor)
    return re.sub(r"(<a:lstStyle/>).*(</p:txBody>)", lambda m: m.group(1) + "".join(paras) + m.group(2), xml, flags=re.S)


def hair(ctx, x, y, cx, color="tx2", h=9525):
    """A hairline across cx EMU: a thin rectangle in a scheme color."""
    return ctx.rect(ctx.ids(), "Rule", (x, y, cx, h), fill=color)
