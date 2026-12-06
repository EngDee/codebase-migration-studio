---
description: "Brand assets shipped by the Codebase Migration Studio design system (logos, icons, illustrations, photography, fonts, videos) with exact import paths. Read before adding any logo, icon, illustration, image, video, or font to the app: use these real assets instead of placeholders, stock photos, or generated images."
---

# Codebase Migration Studio — Assets

These files are copied into `src/design-system/{slug}/assets/` in this project — never generate, placeholder, or substitute an asset that exists here.

Raw files import directly, e.g. `import logo from "@/design-system/{slug}/assets/logos/logo.svg"`.
R2 pointer files (`.asset.json`) are imported as JSON — use the `url` property, e.g. `import hero from "@/design-system/{slug}/assets/hero.png.asset.json"` then `<img src={hero.url} />`.
The full machine-readable catalog lives in this library's `design-system.json` (`assets` array).

## Logos

- `@/design-system/{slug}/assets/ccak-logo.png.asset.json` (png, R2 pointer)

## Fonts

- `@/design-system/{slug}/assets/fonts/Inter-variable.ttf` (ttf)
- `@/design-system/{slug}/assets/fonts/Montserrat-variable.ttf` (ttf)

## Images

- `@/design-system/{slug}/assets/president-signature.png.asset.json` (png, R2 pointer)

