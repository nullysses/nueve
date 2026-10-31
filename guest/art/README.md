Gerard mascot atlas

`gerard-mascot-atlas.png` was generated from the user's Gerard character design
sheet. `gerard-mascot-64.png` contains eight 64x64 cells in reading order: idle,
happy, three thinking poses, three laptop/typing poses. Each pose was cropped,
trimmed and fitted proportionally in a white 64px cell.

`../mascot.bgr` is the 256x128 atlas in packed 8-bit BGR order, matching native
libdraw RGB24 storage (98304 bytes). Regenerate the runtime bytes with:

    convert guest/art/gerard-mascot-64.png -depth 8 bgr:guest/mascot.bgr

The viewer loads it once through the existing read-only 9P asset export.
No guest PNG decoder or additional runtime dependency is required. Missing assets
fall back to a Gerard text label. Animation is a local activity illustration;
it does not identify actual backend tool use or prove execution outcomes.
