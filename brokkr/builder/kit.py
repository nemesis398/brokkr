"""The kit: one slide per composition of brokkr/compositions/, drawn on the package's master.

A card, a step and a rule hold a text and its detail in one shape (a first paragraph at body size, the rest at
caption size), so a kit slide takes at most seven elements of text.
"""
from . import shapes
from .master import EYEBROW_IDX, LOGO_ONS, logo_box, logo_key
from .style import SCRIPT_FLOOR, THEME_SLOTS
from .shapes import CW, H, M, NS, W, content_box, group, rect, text
from .stable import save


class Ids:
    def __init__(self):
        self.n = 100

    def __call__(self):
        self.n += 1
        return self.n


LOGO_REF = "brokkr-logo-"  # ctx.logo's stand-in for the relationship of its image, which ctx.add makes
NOTE = "Sample note: the kit's own remark, never part of a deck"
SPACED = '<a:spcAft><a:spcPts val="400"/></a:spcAft>'


class Ctx:
    """What a composition module gets, one per flavor: `compositions(ctx)` and every draw(slide, ctx).

    spec, flavor     the package's Spec and the name of the flavor being built
    dark             whether the flavor's ground is dark
    palette          {name: "#hex"}: the flavor's named colors as the package gives them (for a test or a note; a
                     drawing names scheme colors instead, so one drawing serves every flavor)
    fonts            the spec's Fonts: heading, body, display (or None), code (falls back to body)
    W, H, M, CW      the slide, the side margin and the width between the margins, in EMU
    TITLE_PT, CAPTION_PT, DISPLAY_PT, QUOTE_PT, NUMBER_PT, BODY    the type scale in hundredths of a point; BODY
                     by level 1 to 3, a level the scale does not give taking the caption
    SPACED           an a:spcAft paragraph property, 4 pt, for the ppr of a shape that holds several paragraphs
    ids()            the next free shape id on the slide being drawn (build_kit resets it for each slide)
    rect(sid, name, box, fill=, geom=, line=, paras=, txbox=, algn=, ppr=, anchor=, nowrap=)   shape XML; box is
                     (x, y, cx, cy); paras are (text, size[, bold[, scheme color]])
    text(sid, name, box, paras, algn=, ppr=, anchor=)     a rect that is a text box
    group(sid, name, children)     children's shape XML grouped under one name (what deck.py treats as a part)
    style            the spec's Style (builder/style.py) with its palette colors resolved for the flavor, or None
    EYEBROW_IDX      the idx of the eyebrow placeholder the title and chapter layouts carry when the style
                     has an eyebrow, else None
    card(sid, name, box, fill="bg2", **rect's keywords)    a card, the sheet a text sits on, in the style's
                     radius, fill, border and shadow
    panel(sid, name, box, fill="bg2", **rect's keywords)   a panel behind a column or a row, in the panel radius
    bar(sid, name, box, fill="accent1", radius=None)       an accent bar on a card's edge, clear of its corners
    badge(sid, name, box, geom="rect", **rect's keywords)  a number badge, a pill when the style says pills
    tag(sid, name, box, **rect's keywords)                 a tag or a chip, a pill when the style says pills
    eyebrow(sid, name, box, text, algn=, anchor=, slot=)   a text box holding an eyebrow line at the caption
                     size, in the style's eyebrow color, capitals and spacing (slot overrides the color)
    script(sid, name, box, text, size, algn=, slot=)       a text box holding a script line in the display font
                     at SIZE (hundredths of a point, SCRIPT_FLOOR or more), in the style's script color, else tx1
                     (slot overrides it); a ValueError below the floor or without fonts.display
    Each of these draws exactly what rect() draws when the spec has no style, so a composition uses them for
    every card, panel, badge and tag and stays the same without one.
    logo(on="ground")    the flavor's logo as a picture named Logo in the master's spot, for a drawing that covers
                     the layout's (a picture over the whole slide); on is the ground under it, which picks the
                     image: "ground" or "accent" as on a layout (on the accent the image follows the text
                     there), or "light" or "dark" for a photo; "" when the flavor has no logo. ctx.add relates
                     its image to the slide
    note()           the kit's own note shape, named Note 1, which never comes along to a deck
    add(slide, xml)  append shape XML (one or several shapes) to the slide
    content_box()    (x, y, cx, cy) of the content placeholder: the area under the title rule
    """

    def __init__(self, spec, flavor):
        fl = spec.flavor(flavor)
        s = spec.scale
        self.spec, self.flavor, self.dark, self.palette = spec, fl.name, fl.dark, dict(fl.palette)
        self.fonts = spec.fonts
        self.W, self.H, self.M, self.CW = W, H, M, CW
        self.TITLE_PT, self.CAPTION_PT, self.DISPLAY_PT, self.QUOTE_PT, self.NUMBER_PT = (
            s.hp(s.title), s.hp(s.caption), s.hp(s.display), s.hp(s.quote), s.hp(s.number))
        self.BODY = {level: self.CAPTION_PT for level in (1, 2, 3)} | {k: s.hp(v) for k, v in s.body.items()}
        self.SPACED = SPACED
        self.ids = Ids()
        self.rect, self.text, self.group = rect, text, group
        self.style = spec.style.resolved(fl.palette, THEME_SLOTS) if spec.style is not None else None
        self.EYEBROW_IDX = EYEBROW_IDX if self.style is not None and self.style.eyebrow is not None else None
        self._logo = fl.logo

    def card(self, sid, name, box, fill="bg2", **kw):
        return shapes.card(sid, name, box, self.style, fill=fill, **kw)

    def panel(self, sid, name, box, fill="bg2", **kw):
        return shapes.panel(sid, name, box, self.style, fill=fill, **kw)

    def bar(self, sid, name, box, fill="accent1", radius=None):
        return shapes.bar(sid, name, box, self.style, fill=fill, radius=radius)

    def badge(self, sid, name, box, geom="rect", **kw):
        return shapes.badge(sid, name, box, self.style, geom=geom, **kw)

    def tag(self, sid, name, box, **kw):
        return shapes.tag(sid, name, box, self.style, **kw)

    def eyebrow(self, sid, name, box, words, algn=None, anchor=None, slot=None):
        eyebrow = self.style.eyebrow if self.style is not None else None
        color = slot or (eyebrow.slot if eyebrow else "tx2")
        return text(sid, name, box, [(words, self.CAPTION_PT, False, color)], algn=algn, anchor=anchor,
                    rpr=shapes.eyebrow_rpr(eyebrow, self.CAPTION_PT))

    def script(self, sid, name, box, words, size, algn=None, slot=None):
        if size < SCRIPT_FLOOR * 100:
            raise ValueError(f"ctx.script: {size / 100:g} pt is below {SCRIPT_FLOOR} pt, where a script line fills in")
        if not self.fonts.display:
            raise ValueError("ctx.script needs the spec's display font, fonts.display")
        script = self.style.script if self.style is not None else None
        color = slot or (script.slot if script is not None and script.slot else "tx1")
        return text(sid, name, box, [(words, size, False, color)], algn=algn, font=self.fonts.display)

    def logo(self, on="ground"):
        if on not in LOGO_ONS:
            raise ValueError(f"ctx.logo: on={on!r} is no ground of {LOGO_ONS}")
        if self._logo is None:
            return ""
        which = logo_key(self.dark, on)
        return shapes.picture(self.ids(), "Logo", logo_box(self._logo), LOGO_REF + which)

    def note(self):
        return text(self.ids(), "Note 1", (M, 5900000, 8000000, 340000), [(NOTE, self.CAPTION_PT, False, "tx2")])

    def content_box(self):
        return content_box()

    def add(self, slide, xml):
        from pptx.oxml import parse_xml
        for which in ("on_light", "on_dark"):  # ctx.logo's image, related to this slide
            ref = f'r:embed="{LOGO_REF}{which}"'
            if ref in xml:
                rid = slide.part.get_or_add_image_part(str(getattr(self._logo, which)))[1]
                xml = xml.replace(ref, f'r:embed="{rid}"')
        tree = slide.shapes._spTree
        for el in parse_xml(f"<p:spTree {NS}>{xml}</p:spTree>"):
            tree.append(el)


def compositions():
    """The compositions package (brokkr/compositions/), whose discover(ctx) gives the kit's entries in order."""
    from .. import compositions as package
    return package


def build_kit(dest, spec, ctx):
    """Write kits/KIT.pptx from the registry, the shared compositions and then the spec's own, and return the
    library entries, one per slide in order."""
    from pptx import Presentation
    kit = spec.kit
    prs = Presentation(dest / "master.pptx")
    layouts = {l.name: l for l in prs.slide_masters[0].slide_layouts}
    entries = []
    for n, comp in enumerate(compositions().discover(ctx, spec.compositions), 1):
        layout, keep = comp["layout"], comp.get("placeholders", {})
        slide = prs.slides.add_slide(layouts[layout])
        for p in list(slide.placeholders):
            idx = p.placeholder_format.idx
            if idx == 0:
                p.text_frame.text = comp.get("heading") or f"A {comp['name']} composition"
            elif idx in keep:
                p.text_frame.text = keep[idx]
            else:
                p._element.getparent().remove(p._element)
        ctx.ids = Ids()
        comp["draw"](slide, ctx)
        entries.append({"kit": kit, "slide": n, "title": comp["title"], "layout": layout, "kind": "kit",
                        "tags": list(comp["tags"]), "name": comp["name"], "hidden": bool(comp.get("hidden")),
                        "render": f"{kit}/slide-{n:03d}.png"})
    (dest / "kits").mkdir(exist_ok=True)
    save(prs, dest / "kits" / f"{kit}.pptx", f"{spec.title} {kit} kit")
    return entries
