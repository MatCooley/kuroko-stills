# Text width: Unreal Text3D vs the browser (2026-12-14)

**Question:** could the producer page draw a live preview in the browser, given that Unreal measures text with Text3D?

**Method:**
- **Unreal:** 30 strings measured with a temporary Text3D actor, the same `_text_box` the renderer uses. 18 upper-case names in Barlow Condensed 700 at 64, and 12 titles in Barlow Condensed 500 at 34.
- **Browser:** the same strings measured with canvas `measureText` in the built-in browser (Chromium), using the same font files (`C:\Windows\Fonts\BarlowCondensed-*.ttf`) at size × 4/3 px. That is Text3D's em size; see `TEXT3D_EM_PER_SIZE`.
- **What's compared:** ink width (`actualBoundingBoxLeft + Right`), measured with kerning on and off.

**Data:** `text_width_unreal_vs_browser.json`, with rows `[kind, text, unreal, browser kerning on, browser kerning off]`.

## Results

| Browser setting | Difference from Unreal | Within 1% |
| --- | --- | --- |
| Kerning on | −19.5 to +6.9 px (−7.6% to +2.8%) | 16 / 30 |
| Kerning off | **+0.8 to +7.5 px (+0.1% to +2.8%)** | 18 / 30 |

- **Text3D applies no kerning.** Pairs like AV, WA and TA show it most: "WAVE TAYLOR" is 19.5 px narrower in the browser with kerning on, but only 3.5 px wider with it off.
- **With kerning off, the browser is always slightly wider, never narrower.** The gap is about 1–5 px on names; the largest percentage is on very short strings ("AL" +2.1 px).
- **So a browser preview with kerning off errs on the safe side.** Where Unreal fits a name, the browser either fits it too, or shrinks it by at most about 0.6% more on long names. That's about 5 px on an 870 px name, too small to see. A plate that grows with its text would come out a few px wider.

## Side finding: renders have no kerning

Because Text3D ignores the font's kerning, names like "WAVE TAYLOR" and "AVA VAUGHAN" render with looser letter pairs than the type designer intended. That's a typographic quality point for broadcast work. It's unverified whether Text3D has a setting for pair kerning; its "Kerning" property is uniform tracking, not pair kerning.
