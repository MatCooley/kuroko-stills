# Phase 1 gate test: a producer makes a still alone

**Gate (from CLAUDE.md):** a producer makes a correct, on-brand still in minutes, without help.

**Status:** dry run done by Claude on 2026-12-14 (results below). Still to do: a real producer.

## Setup (observer, before the producer sits down)

1. Run `start_stills.cmd`. Unreal opens `L_KurokoStills`, the page server starts, and the page opens at http://127.0.0.1:8090/.
2. Click **Reset to sample** on the page. Check that the template picker shows "Lower third (v2)".
3. Have Photoshop on the same PC for task 4.
4. Start a timer when you hand over the tasks. From then on, don't help. If the producer asks, note the question and answer only if they're stuck for 2 minutes, and mark the task "helped".

## Tasks (hand these over as written)

1. Make a lower third for **Riley Tamaki**, **Head Coach**, home team.
2. Make one for **Dana Kowalczyk-Brennan**, **Assistant Coach · 3rd season**, away team. Do it in the same render as task 1.
3. Add a third still for a long name of your choice, at least 35 characters, with a title of your choice.
4. Download one PSD and open it in Photoshop. Check the layers.

## What to record

| Task | Time (min:s) | Correct? | Helped? | Questions asked / where they hesitated |
| --- | --- | --- | --- | --- |
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |

"Correct" means:
- the name and title are spelled as asked;
- the team's colour and logo are right;
- nothing is cut off;
- the page shows "All checks passed", or a note the producer understood.

For task 4, the PSD opens with layers Plate, Accent, Logo, Name, Title, in that order, on a transparent background. That's CLAUDE.md's PSD success test.

## Pass

Tasks 1–3 are correct and unhelped, in under 5 minutes in total, and task 4's PSD passes. Any "helped" task, or one wrong still, is a fail: write down why, fix it, and test again with a different producer.

## Dry run: Claude, 2026-12-14, page only

Tasks 1 and 2, typed into the page with real clicks and keys, in one render.

- **Time:** 32 s from the first click to both PNGs and PSDs done. The render itself took 29 s; Claude's typing is instant, so expect a person to take 1–2 minutes.
- **Output:** both correct and on brand. The away still got the Bayside green accent and logo. The 22-character name fits without shrinking. All checks passed. The PNGs are 1920×1080 with alpha, and each PSD has Plate, Accent, Logo, Name, Title.
- **Accented name** (`Nguyễn Thị Ánh`, sent through the page's API): rendered fine, with the text moved down 4 px so the accents clear the top.
- **Not tested:** a person's speed and understanding, and opening the PSD in Photoshop.

### Things a producer may trip on (seen in the dry run)

- **The Item ID column** (`lt_001`): it was an editable box a producer might think needed filling in. **Fixed 2026-12-14:** now a read-only "File" column, numbered automatically and kept unique.
- **The Brand panel showed raw token names** (`color.accent`, `motion.in`). **Fixed 2026-12-14:** producers see one line saying the brand sets the look, plus the team swatches; the token list is folded under "Brand rules (for designers)".
- **No preview before Render:** the producer only sees the still after rendering (about 15 s per item). Left as is: an HTML imitation of the still could disagree with the real render, and a true browser preview is the planned Preview app.
- **The v2 layout puts the logo well above the plate.** A producer may report that as wrong. It's the design, not a fault.
- **Server robustness:** a request body that wasn't UTF-8 got "server error". **Fixed 2026-12-14:** now "send text as UTF-8". Browsers always send UTF-8, so producers wouldn't see it.
