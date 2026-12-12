# Bach Suite No. 2 — categorical music reading

An inspectable static page that develops a note-to-interval category, finds repeated paths in the Menuet score data, and explains a sheaf/topos extension.

## Open it

Open the live GitHub Pages site at `https://18540707m-hub.github.io/suite-n2-Bach-and-Topos-Theory-/` or serve this folder locally:

```bash
python -m http.server 8000
```

Then visit `http://localhost:8000`.

## Scope

- The suite-level overview follows the standard seven-movement-group listing and the documented return/variation relations across the work.
- Event-level note and interval computations use the 34-measure, 3/4, eight-part MusicXML section identified as the Menuet (movement VI).
- The data JSON contains 1,196 note events and 1,240 transition arrows. The musical interpretation and the higher-cell/topos construction are explicitly distinguished from these computed records.
- The score file itself is not bundled. The computed event data is stored as gzip-compressed, base64 text; the page decompresses it in the browser. Its source and the complete modelling rationale are linked in the page and recorded in [analysis.md](analysis.md).

## Rebuild score data

Download the MXL file from the linked ScoreBase entry, then run:

```bash
python tools/analyze_musicxml.py /path/to/score.mxl --out /tmp/menuet-note-network.json
gzip -c -9 /tmp/menuet-note-network.json | base64 -w0 > data/menuet-note-network.json.gz.b64
```

The score entry uses a generic work title; the Menuet identification is inferred from the 3/4 section, extent, and note content. Check that identification and the transcription against the score before citing the counts as an edition-level result.
