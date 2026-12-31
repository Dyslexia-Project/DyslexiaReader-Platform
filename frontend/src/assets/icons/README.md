# Dyslexia Reader icon set

Simple, high-contrast line icons for the reading UI. Designed for cognitive
accessibility per WCAG COGA and icon-accessibility guidance:

- **Always pair an icon with a visible text label.** Icons alone are ambiguous
  for many users, including dyslexic readers. One meaning per icon.
- Drawn on a 24×24 grid, `stroke="currentColor"`, 2px stroke, no fill, rounded
  joins — so they inherit the theme text color and reach ≥3:1 contrast.
- Render at ≥24px inside a ≥44×44px touch target.
- **Decorative use** (icon next to a text label that already names the action):
  add `aria-hidden="true"` to the `<svg>`.
- **Informative use** (icon is the only label, e.g. an icon-only toggle):
  give it `role="img"` and an `aria-label`, and keep a visible text label too.

Sources: [W3C COGA icons](https://www.w3.org/WAI/WCAG2/supplemental/patterns/o1p07-icons-used/),
[216digital](https://216digital.com/6-ways-to-improve-icon-accessibility-in-web-design/),
[iconly](https://iconly.ai/blog/icon-accessibility/),
[pikaicons](https://pikaicons.com/blog/icon-accessibility).
Content was rephrased for compliance with licensing restrictions.

## Icons

| File | Meaning | Pair with label |
| --- | --- | --- |
| `read.svg` | Start reading aloud | "Read" |
| `pause.svg` | Pause reading | "Pause" |
| `stop.svg` | Stop reading | "Stop" |
| `comfort.svg` | Open reading-comfort settings | "Reading comfort" |
| `settings.svg` | App settings | "Settings" |
| `font.svg` | Font family | "Font" |
| `text-size.svg` | Text size | "Text size" |
| `letter-spacing.svg` | Letter spacing | "Letter spacing" |
| `word-spacing.svg` | Word spacing | "Word spacing" |
| `line-spacing.svg` | Line spacing | "Line spacing" |
| `line-width.svg` | Line width | "Line width" |
| `theme.svg` | Theme and colors | "Theme" |
| `bionic.svg` | Bionic reading aid | "Bionic reading" |
| `ruler.svg` | Reading ruler aid | "Reading ruler" |
| `highlight.svg` | Read-aloud word highlight | "Read-aloud highlighting" |
| `upload.svg` | Add a document to read | "Add file" |
| `voice.svg` | Choose voice | "Voice" |
| `help.svg` | Help / shortcuts | "Help" |
