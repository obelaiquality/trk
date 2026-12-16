# Review a change with screenshots and clips

[Back to TRK](../README.md)

For a layout bug, capture the same viewport before and after the fix. For a game, match the camera, lighting and player position. Use a short clip when timing, movement or sound matters.

![The Overview shows captioned frames together with the next decision](screenshots/review.png)

## Put evidence on a ticket

Run `trk doctor` to check the active board. Replace 12 with your workstream ID.

```sh
trk event 12 "North ridge, checkpoint 3. Three players jumped short in fog."
trk attach 12 ./before.png "041 · 1440p · Before"
trk attach 12 ./after.png "042 · 1440p · After"
trk attach 12 ./jump.mp4 "042 · Approach, jump and landing with sound"
trk set 12 status=waiting waiting_on="Playtest" next_step="Try the same jump without coaching."
trk ui --open
```

Open the workstream’s **Overview**. **Pictures and videos** collects media from notes, decisions and descriptive fields. The latest note appears first. Select a thumbnail to enlarge it. Use the arrows to compare frames and Escape to close. Videos open muted and have playback controls. Playback depends on browser codec support.

Record the result with `trk event 12 "…"` and update the next step with `trk set 12 next_step="…"`. Include the build ID and the test result. A prettier frame alone cannot tell you whether players understood the jump.

## Storage and sharing

- `trk attach` copies each file into `media/<id>/` beside the database, adds a content hash to the filename and writes a captioned note. The source can then move.
- PNG, JPG, JPEG, WebP, GIF, MP4, WebM and MOV are supported up to 500 MiB per file.
- Back up the media directory with the database. A database copy alone only preserves the references. Check for names, tokens and private footage before sharing any capture.
- To reference an existing folder without copying, add a named directory to `trk.config.json` beside the database. Merge the following key into any existing configuration. Choose a dedicated folder whose contents you are comfortable serving to board viewers.

```json
{"media_dirs": {"captures": "~/Playtests/Captures"}}
```

Put `![Build 042](captures/042/landing.png)` on its own line in a note. Use simple filenames without spaces. This link needs the original file to stay available. Web URLs and arbitrary absolute paths do not work as embedded media.
