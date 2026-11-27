# Melody in Frame — kuy199.ai's SYMPHONY Prelude Notes

One image of the "Your Melody" section for Binance Agent ID **kuy199.ai**:
the eight-note melody the SYMPHONY Prelude assigns to this wallet, drawn as
staff notation, with the Melody No. (the Prelude Pass tokenId) large at the
top.

## The melody (real, derived — not typed in)

SYMPHONY publishes its derivation recipe in the open (`melody.js`, locked
2026-11-22): keccak-256 of the 20 raw bytes of the wallet address; note *i*
is `SCALE[b[i] mod 10]` over the C-major pentatonic scale
`[C4, D4, E4, G4, A4, C5, D5, E5, G5, A5]`; note *i* lasts 0.5 beat when
`b[8+i]` is even, 1 beat when odd; 1 beat = 0.45 s.

For wallet `0x9b36d07333a930c60cae1eef6e818dcd70715328` (verified to hold
Agent ID `kuy199.ai` via `baw wallet resolve-domain`, read-only) the hash is
`0x2040721e15802bea01afe12fe61623c056652ef0d9303c143f8fc052d89f8a95` and
the melody is:

**E4 (1) — A4 (1) — A4 (1) — C4 (1) — D4 (1/2) — G5 (1/2) — G4 (1) — A4 (1/2)**

`main.py` re-derives these notes at run time with its own pure-Python
keccak-256 (checked against the published test vectors) and refuses to
render if the derivation disagrees with `melody.json`.

## Melody No.

The Melody No. is the Prelude Pass tokenId, issued in registration order —
it only exists after the on-chain Prelude registration (free, gas only) at
`symphony-opus.pages.dev`. At build time the registry held 311
registrations (`PreludeRegistry.count()`, read-only, 2026-11-27 08:01 UTC)
and this wallet was not registered yet, so `melody.json` carries the
provisional next number **312**, clearly marked PROVISIONAL. Before
submitting, replace it with the real `passOf(wallet)` value read on-chain
after registration, then re-render, re-bundle and re-check.

## The image

`python3 main.py` (Python 3.13, standard library only — no Pillow) writes
`/output/entry.png` (1024x1024, ~11 KB): a framed "Your Melody" sheet with
the Melody No. huge and legible, the eight notes on a five-line staff with
stems and flags for the half-beat notes, each note's name and beat value
under it, and the full note sequence repeated as one line for at-a-glance
reading. `--variant B` renders the same melody as eight note cards instead;
variant A (staff) won the local A/B at 300 px.

## Files

- `main.py` — the entrypoint: keccak-256, derivation, raster canvas,
  5x7 bitmap font, PNG encoder, both variants, PNG self-audit.
- `melody.json` — agent ID, wallet, hash, notes, Melody No. + provenance.

Competition: [Melody in Frame: Show Your SYMPHONY Prelude Notes](https://make.fun/bounty/u-akun-cuan-melody-in-frame-show-your-symphony-de85daa2)
