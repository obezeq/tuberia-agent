# Assets

| File | Use |
| --- | --- |
| `cover-light.svg`, `cover-dark.svg` | Animated cover for the main README, one per GitHub theme. CSS animation only: a 14 s scene that plays twice, then stays on the finished picture. With reduced motion it shows that picture at once. |
| `social-preview.png` | 1280x640 image for link previews. Upload it in the repository settings, under Social preview. |
| `social-preview.svg` | Source of the PNG. Render it again at 1280x640 after a change. |

Embed the cover from the README in the repository root:

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cover-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/cover-light.svg">
  <img src="docs/assets/cover-light.svg" width="100%" alt="TuberIA Research. Ask for a brief. Get claims you can check, second by second. A question goes to three video timelines, exact seconds support each claim in a brief, and the brief waits for approval.">
</picture>
```

The question and the timecodes in the pictures are illustrative, not output from a real run. The letters are outlines of Schibsted Grotesk and Newsreader, both under the SIL Open Font License, so they look the same on every system.

`app-working.png` and `app-brief.png` are screenshots of a real run on 14 December 2026, with `openai/gpt-6-luna` and the bundled library.

`app-confirm.png` is the scripted replay of 14 December 2026. No model ran and nothing was sent: the two channels are invented, and the bar at the top of the picture says that it is a replay. Take it again with `TUBERIA_UI_SCRIPTED=1` and the request "Follow @gridtalksexample and @solarlabexample".
