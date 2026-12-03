# Token changes against the design brief

Found by `node trk/ui/contrast-check.mjs` (124 pairs per run: every text token on bg, surface, surface-2 and selected at 4.5:1; glyph tokens at 3:1; status pills on their 12% tint at 4.5:1). These are the values the app uses.

| Token | Theme | Brief | App | Why |
|---|---|---|---|---|
| --text-3 | light | #6B7280 | #626977 | 4.2:1 on --surface-2 and 3.9:1 on --selected, below 4.5:1 |
| --text-3 | dark | #818996 | #8C94A1 | 4.05:1 on --selected |
| --muted | light | #8A909B | #7C8290 | glyph fill must stay at 3:1 on --selected |
| --ok | light | #1A7F4B | #166A3D | 4.18:1 on --selected, 4.04:1 in the status pill |
| --info | light | #2F6FB5 | #2A62A3 | 4.30:1 on --selected, 4.16:1 in the status pill |
| --bad | light | #C23232 | #B42B2B | 4.35:1 in the status pill over --bg |
| --warn-fill | light | #E5A52A | #B27300 | 2.0:1 on white as an amber glyph; needs 3:1 |

Dark --warn-fill is set equal to dark --warn. `--scrim`, `--shadow-1` and `--shadow-2` were added as tokens so no colour sits outside the token block.
