# Mentor deck (source)

The live deck is a Claude Slides artifact owned by Rishi (**public**: anyone with the link can open it):
https://claude.ai/artifact/K7sVjKksc23UGdqYnv6tDV

This folder is a copy of its source (`deck.json`, `deck.css`, one HTML file per slide, speaker notes in each
`<aside>`), so anyone on shift can read and diff it. Edit the artifact, then refresh this copy.
Every number comes from `eval/results/`; each slide's footer names the file.

**2026-12-06 (later):** cover dated 6 Dec 2026; `portal` says three apps can book (Shipments books its dock, D29);
`lesson` footer 1144 tests. These three changes are in this copy and the PowerPoint only: **the Slides artifact
still shows the old text** until someone updates it.

**No placeholders left.** 16 slides. 2026-12-06 (earlier): new `lesson` slide (the D27 live bug, after `cases`); `portal`
(Docks covers Jaipur and Gurugram, D28; 1135 tests), `decides`, `architecture`, `cases` (Hand back) and `demo` notes
touched. Earlier: 15 slides (updated 2026-11-29 with rounds 3–6: new `portal`, `lab` and `cases` slides; `demo`
rewritten for the portal; `handoff`, `cover` and the `asks` roadmap touched). Pictures are uploaded to the artifact
(`/_blob/…` resolves only there): slide 8 (`demo`) is `docs/ui/build-screens/round4/realclock-race-2-held-vs-refused-DRV013.png`;
slide 13 (`cases`) is `docs/ui/build-screens/round6/06-cases-ranked-for-1550.png` cropped to the ranked slots
(684×372 at x 728, y 1742).

**PowerPoint copy:** [setuhaul-mentor-deck.pptx](setuhaul-mentor-deck.pptx), 16 editable slides with the speaker notes,
rebuilt from these files by [export/build-pptx.js](export/build-pptx.js) (pptxgenjs 3.12; fonts Arial and Courier New,
so it opens the same anywhere; the two pictures are in `export/`). After changing the artifact, refresh this copy, then
run `SKILL=<pptx skill dir> DECK=docs/deck OUT=docs/deck/setuhaul-mentor-deck.pptx NODE_PATH=<node_modules with pptxgenjs> node docs/deck/export/build-pptx.js`.
The script holds its own copy of the slide text (only the speaker notes are read from `slides/*.html`), so edit both.
