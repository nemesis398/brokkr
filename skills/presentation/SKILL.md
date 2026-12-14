---
name: presentation
description: Plan and build a presentation from a topic to a checked pptx on a design package's master. Interviews for audience, mode, length and message, writes the storyline and claim titles, picks compositions from the package's kit library, writes deck.yaml, lints its story, builds it with brokkr, renders every slide and looks at it. Use when the user wants a deck, a presentation (Präsentation, Folien), a pitch, a demo or a talk planned or built, a deck.yaml written or revised, or a deck's storyline, titles or flow fixed.
---

# Presentation: one message, one source, every slide looked at

A deck goes from a topic to a pptx in ten steps. The source of truth is one
`deck.yaml`; brokkr's deck builder turns it into slides on the design package's
own master and layouts and refuses what leaves the template. This skill decides
what goes into the file. brokkr's root is the folder two levels above this one.

**The design package decides the look and the house rules.** Find it first: the
`--package DIR` given, else `BROKKR_PACKAGE`, else the package brokkr is
vendored into (the nearest folder above brokkr with a `design.yaml`). Then read
the package's own notes (a `NOTES.md` beside its `design.yaml`, where it has
one) before step 1: they name its layouts, its colors, its kit library, its
modes, where its master lives, where its decks are kept, and anything else this
skill leaves to the package. Where they and this skill disagree, the package
wins on its look and its house rules; this skill wins on how a deck is made.

When the user asks for the personal design (`packages/personal/`), there are two
packages: a deck takes `personal-mocha` (`--package packages/personal/mocha`), and
a document or a sheet takes `personal-latte` (`--package packages/personal/latte`),
unless the user names the other.

Write the skill's questions and reports in the language of the conversation.
Write the deck in the language of its audience, with the prose rules of that
language.

## Tools

```bash
python3 skills/presentation/lint.py lint [--package DIR] DECK.yaml   # the story rules below
python3 -m brokkr deck build [--package DIR] DECK.yaml OUT.pptx       # the template rules
python3 -m brokkr deck fields [--package DIR] KIT#SLIDE               # a kit composition's text fields
python3 -m brokkr deck render [--package DIR] OUT.pptx PNG_DIR        # one PNG per slide
```

They need Python with python-pptx and PyYAML, and `pdftoppm` (poppler) for the
render. The build needs the package's master and kits, which may live outside
the package (its `design.yaml` names where, with a variable such as
`$REFERENCE/...`). `render` runs the ONLYOFFICE Document Builder through
`podman` with no network; `BROKKR_BUILDER_DIR` and `BROKKR_IMAGE` point at it.
The lint needs only brokkr and the package's `design.yaml` and tokens.

Which steps run where:

| Surface | Runs | Hands on |
| --- | --- | --- |
| A Claude Code session with the package's master | all ten steps | nothing |
| A chat without the master | steps 1 to 7: interview, material, storyline, titles, compositions, `deck.yaml`, the artifact draft | `deck.yaml` to a session with the master for steps 8 to 10 |
| A cloud environment with Document Builder but no master | steps 1 to 7, the lint, and a render of a pptx built elsewhere (call `docbuilder` directly when there is no `podman`) | the build to a session with the master |

A session that hands on says so in its handover, with the path or the text of
`deck.yaml`, and the receiving session starts at step 8.

## 1. Interview

Ask four questions before anything else, in one round, in the question dialog
where the surface has one:

| Question | Why it matters |
| --- | --- |
| Who sits in front of it, and what do they already know? | Decides which terms need a slide of their own. |
| Mode: is it presented, or read alone? The package names its modes in `rules.modes`. | Decides how much text a slide carries. |
| How long: minutes on stage, or pages to read? | Decides the slide count. |
| What should the audience think or do afterward, in one sentence? | This sentence is the message; every slide serves it. |

When an answer is missing and nobody can be asked, choose, write the choice as
a comment at the top of `deck.yaml`, and name it in the handover.

| | presented | read alone |
| --- | --- | --- |
| Elements | a composition with parts, each part a few words; the speaker says the rest | up to the package's `rules.max_elements`, full sentences |
| Speaker notes | carry the detail, the examples and every framework name | optional |
| Source line | for each number that needs a source | on every slide with a fact |
| Length | about one content slide per two minutes | as many views as the message needs, no more |

## 2. Material

Read the material that was prepared for presentations before searching
anywhere else: notes that already hold checked claim titles and a figure for
the topic (the package's notes or the user's say where they live). Then read
the rest of those notes. Only then search elsewhere, and say where each fact
came from. A topic without prepared material is a finding: name it in the
handover.

## 3. Storyline

Write the message, then three to five chapters that carry it, then one view
per step of the argument. The chapters become the agenda items, and where the
package sets `rules.chapter_is_agenda_item`, each chapter slide repeats its
agenda item word for word: the chapter slide tells the audience where in the
talk they are, and the claim title tells them what this slide proves.

Every chapter slide after the agenda also carries the whole agenda as a
progress strip under its subtitle, its own item in the package's accent, so a
chapter title that is not an agenda item word for word is an error in the lint.

The standing rule is that every content slide carries the current agenda item
in its header, word for word, so that the position in the talk stays visible on
every slide. A master whose content layouts have no header placeholder gives
the builder nowhere to put it, and then only the chapter slides carry it. Name
that gap in the handover.

Then map the vocabulary. List every term the deck uses and the slide that
introduces it, and walk the slides in order: a term used before its
introduction is the defect behind every *the order makes no sense*. Fix it by
introducing the term, not by reordering. A term that nothing in the deck can
introduce, such as a vendor framework, goes into the speaker notes; offer the
user the choice between a slide of its own, a line on the slide and the notes.

A pronoun hides the same defect. For a deck language the package gives rules
for (`rules.language`), the lint names every pronoun from its list on a slide;
check that its antecedent stands on the same slide.

## 4. Claim titles

A claim title is a full sentence with a finite verb that says what the slide
proves, and it ends with one of the package's `rules.claim_end` characters,
usually a full stop. One claim per title: two sentences mean two slides.

```text
weak    Build pipeline architecture
weak    The pipeline runs on three runners and the cache keeps the images, and there is a dashboard
good    Every build starts from a clean commit.
```

The layouts in the package's `rules.named_layouts` (title, agenda, chapter,
quote and contact slides, as a rule) carry a name, not a claim, and no end mark.

## 5. Compositions from the library

For each view, find the composition that carries its claim, not the one that
holds the most text. A content placeholder is anchored at the top; a short list
in it leaves most of the slide empty, and the same block on every slide is what
makes a deck stiff.

| The view has | Default composition |
| --- | --- |
| a sequence: steps, a timeline, a workflow | a kit slide tagged for processes or timelines |
| a comparison: before and after, with and without | a kit slide tagged for comparisons |
| levels, layers or a structure that builds up | a kit slide tagged for hierarchies or architectures |
| several numbers | a kit slide tagged for figures |
| a trend or a comparison in numbers | a kit slide holding a chart, its data from `chart:` |
| two or three equal parts | `two-content`, `three-content` |
| one number or one name beside a short list | a layout with a side panel, where the package has one |
| one sentence that carries the chapter | a slide that is that sentence: `quote` |
| a screenshot or a photo | an image layout, the picture from `picture:` |

The package's notes name its tags and its layouts. Search the library index
(`paths.library_index` in `design.yaml`) by tag and look at the kit's render
before choosing:

```bash
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); [print(f\"{e['kit']}#{e['slide']}\", e['layout'], e.get('title', ''), sep=' | ') for e in d['slides'] if sys.argv[2] in e.get('tags', []) and not e.get('hidden')]" INDEX.json TAG
```

Most kit compositions are drawn on a title-only layout. Build such a view as
`title-only` with `library: kit#slide`: the builder copies the kit's drawn
shapes, numbers and pictograms onto the slide and fills its text fields from
the elements, in the order `deck fields kit#slide` lists them. `text` fills a
field, `detail` the field's smaller second style or else the next field, and
`slot: n` jumps to field n. Where the kit's field shows several lines (a column
of three points under a heading), give `detail` as a list, one paragraph per
entry in the kit's own paragraph style; the element limit counts elements, not
these lines. A field left empty takes its drawing with it, and a text that does
not fit the kit's box at the kit's size is refused. Do not trade the
composition for a content placeholder because that one builds by itself.

Rules for every view:

- One message per view, at most the package's `rules.max_elements` elements,
  one highlight. `deck.yaml` has no highlight key: in the pptx the claim title
  is the highlight; in the artifact draft of step 7 mark at most one element.
- No composition twice in a row and none more than three times in the deck. A
  composition is the shape of the placeholders a slide fills, so two layouts
  with the same geometry count as one. Fourteen slides with one bullet list in
  the same place read as stiff even when the word count is right.
- Count the text objects on each slide. One means a list pretending to be a
  structure; three to six mean the slide has parts. When a run of slides
  shares one shape, reach for a device: a slide that is one sentence, numbered
  badges, a figure, or a kit composition.
- A line of more than four words needs a verb. Nominal style is what makes a
  slide stiff.
- Something concrete on most views: a number, a name, a command, a date.

### Pictograms, code and numbers

Three element keys make a text slide less empty. Each takes its look from the
package, never from the source.

- `icon: NAME` puts a pictogram from the package's pictogram index beside the
  element (with `rules.icon_source: library`, nothing from another icon set);
  the builder refuses an unknown name and picks the light or dark variant by
  the ground under it. In a content placeholder or on the agenda it is the
  item's picture bullet, on a kit field it replaces the field's number badge
  (use it where the parts are no sequence, such as rules or open questions) or
  sits left of the text, and on a chapter slide it stands large above the
  title.
- `code: true` sets the text, line breaks kept, in a box in the package's code
  font and colors at the master's body size: real configuration or console
  output, a few lines. `lang:` names its Pygments lexer for syntax colors, and
  `image: true` renders it as a picture instead (terminal output with its own
  colors). Code closes its slot: text before it, code boxes after, stacked.
  Not on a kit field.
- `emphasis: number` sets a short number (`40+`, `90 %`) at the package's
  display-number size; the words go into its `detail`. Not on a kit field.

A kit composition drawn on a layout with a placeholder, such as a dark side
panel, is built as `type: title-only` with `library:` and that `layout:`.
`deck fields` lists the panel after the drawn fields; elements with `slot:` set
to its number fill it like a content slot, so `icon`, `code` and `emphasis`
work there.

### Charts and pictures

Two slide keys bring data and pictures in; neither counts toward the element
limit.

- `chart:` replaces the data of the chart a kit composition brought, in the
  chart and in its embedded workbook. `categories` is a list of strings (quote
  a year: `["2024", "2025"]`), `series` a list of `name` and `values`, one
  number per category. The chart keeps the kit's type and colors, the values
  take the number format of the kit's first series, and a series added takes
  the look of the kit's last one. A slide with more than one chart names the
  shape in `chart.name`. A slide with no chart, an XY or bubble chart, or a
  chart linked to an outside workbook is refused.
- `picture:` fills the layout's picture placeholder with a PNG, JPEG or SVG
  file, its path relative to `deck.yaml`, cropped to fill and never
  distorted. A layout with more than one picture placeholder takes
  `{path: ..., slot: N}`, N counted in reading order.

```yaml
- type: title-only
  claim: Builds grew in spring.
  library: basics#12
  elements: [Builds per week]
  chart:
    categories: [Jan, Feb, Mar, Apr]
    series:
      - {name: Builds, values: [12, 18, 15, 21]}
      - {name: Failures, values: [3, 2, 4, 1.5]}
```

## 6. deck.yaml

The shape is in brokkr's `docs/commands.md`. Write `notes` for every content slide of a
presented deck. Text that does not fit is shortened, never made smaller: the
template's sizes are the text budget, and the builder refuses any key that sets
a size, color or font.

- In most content layouts, level 1 renders as a bold lead line and level 2 as
  plain body text. Where a view really is a list, give it one level-1 lead and
  its lines at level 2, since a list of level-1 lines is a slide in bold. A
  view with parts is no list: give each part its own placeholder or a kit
  composition (step 5).
- Write the text of a `{text: ...}` element in double quotes. An unquoted
  comma, colon or question mark inside the braces breaks the YAML or turns
  half a sentence into an unknown key.

### Motion

Motion only where it carries the message, so less is more. Builds are for
slides whose order is the point: steps that happen one after the other, a
second run that proves the first, a sequence the speaker walks through. A list
of parts that are all true at once stays still.

- `click: true` on an element fades it in on its own click, in element order.
  In a placeholder the element's paragraphs build; a code element builds its
  box; on a kit slide the field comes with the drawing that belongs to it (its
  group, its frame, the lines that touch it, its pictogram). A field in a group
  with other fields cannot build alone, and the builder says so.
- `click: with` on the element after a clicked one brings it on that same click,
  so a number, its caption and its code box arrive together.
- Every chapter slide gets Morph: from the agenda, its items glide into the
  chapter's progress strip; from any other slide it plays as a fade. Morph
  needs PowerPoint 2019 or later and falls back to a fade elsewhere.
- `transition: morph` on any other slide gives it the same transition, for two
  slides that show the same shapes moved.

Entrances are a plain fade of 0.3 s and transitions Morph or its fade, fast
(0.7 s), nothing else. The render shows every slide in its final state, so
check the build order in PowerPoint before the deck goes out.

Where the file goes: the package's notes say where its decks are kept. A deck
with confidential content stays outside any repository. In a chat, give
`deck.yaml` as a file or a code block.

A figure from the material cannot be placed by the builder. Give the view a
`title-only` slide or an image layout, describe the figure in `notes`, and list
it in the handover for placing by hand.

## 7. Slides artifact

Where the surface has a Slides artifact, draft the deck there from the same
content as `deck.yaml` before anything is built, and change both together
until the user is satisfied with the draft. Mark the kit compositions in the
draft as what they will become, not as lists. In Claude Code, skip this step.

## 8. Lint and build

```bash
python3 skills/presentation/lint.py lint DECK.yaml
python3 -m brokkr deck build DECK.yaml OUT.pptx
```

Fix every lint error and read every warning. The lint's last line counts the
content slides, the compositions, the longest run of one composition and the
slides with one text object; read it against the rules in step 5. When the
builder refuses a slide, do what the message says: shorten the text or split
the slide. Never work around a refusal.

## 9. Render and look at every slide

```bash
python3 -m brokkr deck render OUT.pptx PNG_DIR
```

Open every PNG, one by one, and look for text that runs out of its box, a
claim of three or more lines, an empty area where the layout expected content,
and two slides in a row that look alike. Ignore the builder's "Unregistered
Version" watermark and a substitute for a font the render machine lacks. A form
metric without a look at a render that could have come back wrong proves
nothing.

When a slide is two thirds empty below a short text block, the view has the
wrong composition, not too little text: the placeholders are anchored at the
top, so splitting the text across two or three of them leaves the same empty
band. Go back to step 5 and build the view as the kit composition that draws
its parts, or make it a slide that is one sentence. Do not fill the space with
more lines. A kit slide renders with its drawing and its filled fields; check
that no kit sample text is left and that the composition reads like the kit's
render.

## 10. Handover

Give the paths of `deck.yaml`, the pptx and the PNGs; the slide count; every
choice made without the user's answer; every slide that needs hand work (each
figure or picture that `chart:` and `picture:` could not place); the topics that lacked prepared material;
and the follow-ups the skill cannot do yet, such as a running agenda header on
a master without a header placeholder (step 3). A session that hands on names
the steps still to run. The user judges the deck. Do not grade it.
