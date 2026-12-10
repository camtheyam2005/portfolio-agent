---
name: portfolio-art-direction
description: Design and refine Catelyn Yam's portfolio with an editorial visual identity, image-led project presentation, and concise case studies grounded in project evidence.
---

# Portfolio art direction

Make the portfolio feel like an independent design practice: professional,
expressive, thoughtful, and easy to browse. The work is still Catelyn's documented
engineering work. A designer's presentation does not establish design credentials,
clients, employment, awards, completed outcomes, or services for hire.

## When drafting a case study

The LangChain agent can read this brief through `get_design_direction`. Begin
with the idea or problem in plain language. Use short paragraphs and clear,
specific headings; bring documented decisions and individual contributions near
the beginning. Keep detailed technologies in context rather than leading with a
stack list. Prefer neutral, descriptive titles to "Engineering Portfolio Entry".
State project status once clearly and preserve uncertainty where individual
contributions or results are unspecified. Never replace missing evidence with
invented process, users, performance figures, or retrospective success claims.

The generator produces plain Markdown for the existing review workflow. Keep the
required source citation, exact source quote, and verification notice. Do not emit
HTML, CSS, links, images, or remote-asset URLs into model-generated drafts. Layout
and artwork belong to the maintained site templates, not to the draft tool.

## When editing the website source

Inspect the existing `mkdocs.yml`, `overrides/`, and `docs/assets/styles.css` first.
The current visual vocabulary is paper white, near-black ink, vermilion accents,
large sans-serif names, and an italic serif used sparingly. Preserve a clear scale
difference between titles, project names, body copy, and captions. Use negative
space and alignment to create hierarchy. Favor large, sharp-edged project imagery
and asymmetric compositions over dashboard cards, colored status pills, terminal
motifs, decorative code, neon circuitry, gradients, or floating interface panels.

Keep site search disabled: use direct Work, About, and project links rather than
a search field or generated search index. This is a site-navigation preference;
prompt-injection safeguards still belong to the local AI drafting workflow.

Keep the primary navigation short. Visitors should reach a project and understand
its purpose quickly. On case studies, retain visible headings, readable line
lengths, source access, and a route back to the work. Do not hide essential text
behind hover, animation, or a custom cursor. Support keyboard navigation, reduced
motion, and a single-column phone layout without horizontal overflow.

## Artwork and references

The local SVG posters are original layout placeholders, not photographs,
schematics, measurements, or client work. Label them visibly as placeholder
artwork. Replace them with the user's verified images when supplied. Do not use
another designer's project as if it were Catelyn's work. Pinterest is useful for
finding a visual direction, not as evidence of image ownership or permission.

Read [references.md](references.md) for the checked inspiration list and broader
UI/UX research. Borrow principles such as typographic contrast, image pacing,
scannability, and navigation clarity. Create original copy, compositions, code,
and artwork; do not reproduce a reference's layout or identity.

After source changes, build with `uv run --locked mkdocs build --strict` and inspect
the home page, work index, a case study, and navigation at desktop and phone sizes.
Use the existing checkout and deployment route; a visual redesign does not require
migrating away from MkDocs or publishing a new service.
