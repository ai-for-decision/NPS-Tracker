# Post card styles

Twelve looks for the Instagram / Threads card images made from a live session. Every style shows **the same numbers**
from the funds' disclosures in the same order; only the design changes. Each strip shows the title card, a fund card,
a holding card and the closing card, drawn from the October 2026 demo session.

**Pick one:** in the app, *Content studio → Post styles* (preview every card, download a zip as JPG or PNG, or
click *Use for drafts*), or in a terminal `nps annotate styles --use <name>`. The choice is saved in
`content/post_style.yaml`; commit and push it so the 9am routine uses it.

Design rules every style follows (checked by tests): numbers always in a clear typeface (Inter, tabular digits),
never handwriting; text contrast at least 4.5 : 1 (WCAG AA); status always written in words, never colour alone;
decoration never sits under text; 72 px safe margins; same card, same file name, in every style.

## Midnight (`midnight`)

Dark navy with a gold accent. Calm, premium, easy on the eyes at night.  
**Best for:** Default. Works for every post; strong on dark-mode feeds.

![Midnight style: title, fund, holding and closing cards](midnight.jpg)

## Newsprint (`newsprint`)

Cream paper, black ink, a serif headline and newspaper rules. Feels like a research note.  
**Best for:** Serious explainers and month-end summaries; builds trust.

![Newsprint style: title, fund, holding and closing cards](newsprint.jpg)

## Pencil sketch (`pencil`)

Graphite on sketchbook paper: hand-drawn boxes, hatching and circled labels. Numbers stay crisp.  
**Best for:** Teaching posts and 'what changed' stories; feels personal and approachable.

![Pencil sketch style: title, fund, holding and closing cards](pencil.jpg)

## Marker board (`marker`)

Thick black marker on a whiteboard with highlighter swipes for each status. Energetic and sketchy.  
**Best for:** Hooks and Reels covers; the boldest of the hand-drawn looks.

![Marker board style: title, fund, holding and closing cards](marker.jpg)

## Watercolour (`watercolour`)

Soft painted washes on textured paper with a brush-lettered headline. Warm and human.  
**Best for:** Long-term and 'calm investing' themes; stands out in a busy finance feed.

![Watercolour style: title, fund, holding and closing cards](watercolour.jpg)

## Pop colour (`pop`)

Neo-brutalist: one bold colour per status, white cards with thick black outlines and hard shadows.  
**Best for:** Scroll-stopping carousels; the status (bought, sold) is readable from across the room.

![Pop colour style: title, fund, holding and closing cards](pop.jpg)

## Glass gradient (`glass`)

Deep violet-to-teal gradient with glowing light and frosted-glass panels. Modern app look.  
**Best for:** Tech-savvy, younger audience; looks native on Instagram and Threads.

![Glass gradient style: title, fund, holding and closing cards](glass.jpg)

## Risograph (`riso`)

Two-ink print look: fluorescent pink and blue, halftone dots, slight misregistration and grain.  
**Best for:** Creator-brand feel; distinctive and artsy while staying data-first.

![Risograph style: title, fund, holding and closing cards](riso.jpg)

## Neon night (`neon`)

Near-black with glowing neon tubes: cyan frames, magenta accents, each status in its own neon colour.  
**Best for:** Night-time posts, Reels covers and 'big move' alerts; maximum energy.

![Neon night style: title, fund, holding and closing cards](neon.jpg)

## Sparkle (`sparkle`)

Midnight plum with gold glitter and twinkling stars; gold-edged panels. Celebratory but classy.  
**Best for:** Milestones, year-end and 'best month' round-ups; special-occasion posts.

![Sparkle style: title, fund, holding and closing cards](sparkle.jpg)

## Festive (`festive`)

Deep maroon with a marigold garland, string lights and confetti; cream panels with gold borders.  
**Best for:** Festival-season posts (Diwali, New Year, Holi month) and celebratory specials.

![Festive style: title, fund, holding and closing cards](festive.jpg)

## Confetti (`confetti`)

Bright white with colourful confetti, playful shapes and a rainbow top bar. Lively and friendly.  
**Best for:** Beginner-friendly explainers and good-news months; light and cheerful.

![Confetti style: title, fund, holding and closing cards](confetti.jpg)

---

Regenerate these examples with `nps annotate examples`. Fonts and their licences: `nps/content/fonts/README.md`.
