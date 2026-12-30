---
name: websites-with-tailwind
description: How a new website is set up with Next.js and Tailwind CSS 4, and what makes it look like a real one of its kind.
---

# Websites with Tailwind CSS

Tailwind CSS is the standard for the look of new websites, unless the owner or the existing project uses something else. An existing project keeps its own way.

## Setup (Tailwind CSS 4)

- `package.json`: `tailwindcss` and `@tailwindcss/postcss` as devDependencies, with the current version 4.
- `postcss.config.mjs`: `export default { plugins: { "@tailwindcss/postcss": {} } };`
- `app/globals.css` starts with `@import "tailwindcss";`. There is no `tailwind.config.js` and no `@tailwind base` in version 4.
- The colours, fonts, sizes and shadows of the design are tokens in `@theme { --color-ink: ...; --font-display: ...; }`. Use them as `bg-ink`, `font-display`. Do not
  scatter hex values and `[13px]` over the pages.
- Fonts come from npm (`@fontsource-variable/...`), never from another server: the build has no internet.
- Repeated parts are components, not copied class lists. `@apply` is only for text that comes from data, such as article bodies.
- Class names must be written out in full in the code. `bg-${color}-500` is never found by Tailwind.

## What real sites of a kind do

Before the first line, name three well-known sites of the same kind and what people expect there. Then decide what is taken over and what is your own. For example:

- **Blog or magazine**: photos carry the page; a strong first story, several story sizes, many stories to choose from, clear sections, dates and authors.
- **Shop**: products with photos and prices at once, filters, trust, a short way to the basket.
- **Tool or dashboard**: the most important number or action first, dense but calm, real empty and loading states.
- **Restaurant or local business**: photos, opening hours, address, menu and one clear action.

The first screen must say what the site is about without a scroll. Large empty areas are only good when they are a decision.

## Check before you end

- Look at every page at 390, 768 and 1440 pixels. Nothing is cut off, nothing scrolls sideways.
- Headings do not break in the middle of a compound word: use `text-balance`, and a non-breaking hyphen in words like T‑shirt.
- Tables become readable on a phone.
- Hover, focus, empty, loading and error states exist.
