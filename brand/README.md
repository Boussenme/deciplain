# Deciplain brand

The product is **Deciplain**. The **Guide** (conversation and coordination) and the **Architect** (engineering) are the two
roles inside it. Inside the code they are still called `luna` and `sol`.

![Brand sheet](deciplain-brand-sheet.png)

## The marks
- **DP monogram**: the D flows into the P in one stroke. With the name it is the logo; on its dark square it is the app icon.
- **Guide**: a G in a lavender-on-night round badge.
- **Architect**: an A in a mint-on-forest round badge.

## Files
| Folder | Contents |
|---|---|
| `svg/` | Master vectors: `deciplain-logo-*` (monogram + name), `deciplain-mark-*` (monogram), `deciplain-wordmark-*` (name), in `on-dark`, `on-light`, `mono-white` and `mono-black`; `deciplain-app-icon`, `deciplain-favicon`, `deciplain-guide`, `deciplain-architect`. |
| `png/` | Transparent exports: logo, monogram, the two role badges, `app-icon/` 16 to 1024 px, `favicon/`. |
| `favicon.ico` | 16 / 32 / 48 px. |
| `source/` | `logo_geometry.py` (the shapes), `build_brand.py` (writes every file), `brand_sheet.py`. |

## Colour
| Use | Value |
|---|---|
| App icon square | `#1A1B24` with a `#FDFCFD` monogram |
| Logo on dark / on light | `#F0EEF1` / `#1A1B24` |
| Guide badge / letter | `#28273A` / `#A1ACFB` |
| Architect badge / letter | `#284340` / `#84DABB` |

## Use
Keep clear space around a mark of at least a quarter of its height. Smallest sizes: monogram 12 px tall, full logo
18 px tall. Do not recolour, stretch or add effects. The role badges keep their colours on light and dark.

## Rebuild
```
python3 brand/source/build_brand.py     # SVG, PNG, icons, website copies and frontend/src/components/brandPaths.ts
python3 brand/source/brand_sheet.py     # deciplain-brand-sheet.png
```
Needs Python 3, `google-chrome` and ImageMagick (PNG export). `brandPaths.ts` is generated; the app imports it so the
logo cannot drift from these files.

## What the rename did not touch (on purpose)
Internal identifiers keep their old names so nothing breaks: the browser device-identity store (`luna_sol_device_identity_v2`) and its signing labels, saved preferences, the state folder `~/.local/state/system_orchestrator`, the KDE Wallet entry labels, API paths, test IDs, the launcher file name `luna-sol-orchestrator.desktop`, and the prompt text sent to the AI provider.
