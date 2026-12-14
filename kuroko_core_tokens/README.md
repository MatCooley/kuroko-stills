# Kuroko Core: style tokens (v0 draft)

Kept apart from the Stills code so other Kuroko apps can read the same files. Nothing here imports Stills or Unreal.

| File | What |
| --- | --- |
| `schema/style-tokens.v0.schema.json` | JSON Schema (2020-12): the structure, for other apps and editor autocomplete |
| `validate_tokens.py` | Validator, standard library only so it also runs in Unreal's Python. Checks structure plus the rules a JSON Schema can't express |
| `samples/harbour-city-hawks.tokens.json` | Made-up sample brand (not Fox's guide). Fonts are real open-licence families (Barlow Condensed, Inter, SIL OFL) |
| `tests/test_validate.py` | Negative cases, plus a cross-check that the JSON Schema agrees with the validator (skipped where `jsonschema` isn't installed) |

```powershell
python validate_tokens.py samples\harbour-city-hawks.tokens.json
python -m unittest discover -s tests -v
```

## Shape

Top level: `schemaVersion` (`0.1.0`), `styleGuide` (id, name, integer version, approval), `raster` (pinned 1920x1080), `sourceStills`, `fonts.licensed`, `tokens`.

Each token: `type`, `value`, optional `locked`, `source` (`designer` / `extracted` / `default`), `options`, `description`. Types: `color` (hex, `#RRGGBBAA` for opacity), `typography` (family, weight, sizePx, tracking, case), `dimension` (`unit: px@1080`), `choice` (named variant), `safeArea` (fractions), `motion` (preset + frames; `options` lists preset names).

Rules beyond the schema (in `validate_tokens.py`):

- A locked token can't have `options` (the AI never offers alternatives to a locked token).
- `value` must be one of `options` when options exist.
- Typography may use only fonts and weights listed in `fonts.licensed`.
- Title-safe must sit inside action-safe.

## Changes from the design doc sketch

- `type` is explicit on every token, so a reader doesn't infer it from the name.
- Typography fields moved under `value` so every token reads the same way.
- `styleGuide` is an object and `schemaVersion` (the file format) is separate from `styleGuide.version` (the brand's approved revision).

## Open questions for v1

- Team colour sets (primary / secondary / alternate per team) and asset tags: separate file keyed by team ID, or inside the style guide?
- Broadcast-safe colour and text contrast: validator check, or the guardrail step at render time? (Left out of v0.)
- A unitless `number` type (opacity, scale) instead of folding opacity into colour alpha.
- Per-template required tokens: should the lower-third template declare which tokens it needs, so a style guide can be checked against a template?
- Rasters other than 1080 (video walls).
