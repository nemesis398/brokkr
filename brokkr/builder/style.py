"""A package's optional style: the shapes its kit and master draw beyond brokkr's plain geometry.

Spec.style is a Style or None. None draws what brokkr always drew, byte for byte. Every hook of a Style is off
by default, so a package switches on only what it names. A color is a theme slot (bg1, tx1, bg2, tx2, accent1 to
accent6), which one drawing serves every flavor with, or the name of a color of the flavor's palette
(Flavor.palette), which each flavor resolves to its own hex (an a:srgbClr); a theme slot wins over a palette color
of the same name. Measures are EMU unless a field says otherwise.
"""
from dataclasses import dataclass, replace
from typing import Optional

THEME_SLOTS = ("bg1", "tx1", "bg2", "tx2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
               "hlink", "folHlink")
SCRIPT_FLOOR = 24  # pt: a script line below it fills in and, in a light color, misses the large-text contrast


@dataclass(frozen=True)
class Shadow:
    """An outer shadow under every card.

    slot       the theme slot of its color
    alpha      its opacity, above 0 and at most 1
    blur       its blur radius, EMU
    distance   how far it falls from the card, EMU
    direction  the direction it falls in, degrees clockwise from the right: 90 is straight down
    """
    slot: str
    alpha: float
    blur: int
    distance: int
    direction: int = 90


@dataclass(frozen=True)
class Eyebrow:
    """A short line in small capitals above a title: the master's title and chapter layouts gain a placeholder
    for it, and ctx.eyebrow() draws one in a composition. It is set at the caption size.

    slot      the theme slot of its color on the ground (on an accent band or ground it takes bg1, as the title)
    spacing   the letter spacing in em
    caps      whether it is set in capitals (cap="all")
    """
    slot: str
    spacing: float = 0.0
    caps: bool = True


@dataclass(frozen=True)
class Script:
    """The subtitle of the master's title and chapter layouts as a script line, in the spec's display font.

    size   points, SCRIPT_FLOOR or more
    slot   the theme slot of its color on the ground; None keeps the layout's (on an accent band or ground it
           stays bg1)
    """
    size: float
    slot: Optional[str] = None


@dataclass(frozen=True)
class Style:
    """The optional style hooks.

    card_radius    the corner radius of every card (a kit composition's Sheet), EMU; 0 keeps the corners square
    panel_radius   the corner radius of every panel (a highlighted column, a band behind a row), EMU
    shadow         a Shadow under every card, or None
    card_fill      the theme slot of a card's fill instead of bg2; None keeps bg2 (an accent card keeps its accent)
    card_border    the theme slot of a 1 pt line around every card; None draws none
    eyebrow        an Eyebrow above the title and chapter titles, or None
    script         a Script subtitle on the title and chapter layouts, or None
    pills          number badges, tags and chips drawn fully rounded
    """
    card_radius: int = 0
    panel_radius: int = 0
    shadow: Optional[Shadow] = None
    card_fill: Optional[str] = None
    card_border: Optional[str] = None
    eyebrow: Optional[Eyebrow] = None
    script: Optional[Script] = None
    pills: bool = False

    def colors(self):
        """[(field, color)] of every color the style names."""
        named = [("card_fill", self.card_fill), ("card_border", self.card_border)]
        named += [("shadow.slot", self.shadow.slot)] if self.shadow else []
        named += [("eyebrow.slot", self.eyebrow.slot)] if self.eyebrow else []
        named += [("script.slot", self.script.slot)] if self.script else []
        return [(k, v) for k, v in named if v is not None]

    def resolved(self, palette, slots):
        """This style for one flavor: every color that is no theme slot of SLOTS and a name of PALETTE ({name:
        "#hex"}) replaced by its hex, which the shapes draw as an a:srgbClr. Itself when nothing changes."""
        def hexed(v):
            return palette[v].upper() if v is not None and v not in slots and v in palette else v
        if all(hexed(v) == v for _, v in self.colors()):
            return self
        return replace(
            self, card_fill=hexed(self.card_fill), card_border=hexed(self.card_border),
            shadow=self.shadow and replace(self.shadow, slot=hexed(self.shadow.slot)),
            eyebrow=self.eyebrow and replace(self.eyebrow, slot=hexed(self.eyebrow.slot)),
            script=self.script and replace(self.script, slot=hexed(self.script.slot)))

    def problems(self, slots, display, palette=()):
        """What is wrong with this style, one line each: a color that is no theme slot of SLOTS and no name of
        PALETTE, a measure out of range, a script line below SCRIPT_FLOOR or without a DISPLAY font."""
        out = [f"style.{k} {v!r} is no theme slot of {slots} and no palette color of the flavor"
               for k, v in self.colors() if v not in slots and v not in palette]
        measures = [("card_radius", self.card_radius), ("panel_radius", self.panel_radius)]
        if self.shadow:
            measures += [("shadow.blur", self.shadow.blur), ("shadow.distance", self.shadow.distance)]
            if not 0 < self.shadow.alpha <= 1:
                out.append(f"style.shadow.alpha {self.shadow.alpha!r} is not above 0 and at most 1")
        out += [f"style.{k} {v!r} is no whole number of EMU, 0 or more" for k, v in measures
                if isinstance(v, bool) or not isinstance(v, int) or v < 0]
        if self.eyebrow and self.eyebrow.spacing < 0:
            out.append(f"style.eyebrow.spacing {self.eyebrow.spacing!r} is below 0")
        if self.script:
            if self.script.size < SCRIPT_FLOOR:
                out.append(f"style.script.size {self.script.size:g} pt is below {SCRIPT_FLOOR} pt, where a script"
                           f" line fills in")
            if not display:
                out.append("style.script needs the spec's display font, fonts.display")
        return out
