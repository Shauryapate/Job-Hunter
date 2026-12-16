# LaTeX toolchain for the tailored resume (ADR-011)

Date: 2026-12-13
Author: senior-engineer (spike, not product code)
Status: done. Result: **proven**.
Decisions taken by the Lead after this trial: ADR-011 revision 2, points 3, 6 and 11. The app uses a limit of 0.05 pt, not the 0.5 pt used during the trial. The work folder stays in `data/tmp` and is a memory-only mount in Docker.

## Words used here

- **pdfLaTeX**: the program that turns the `.tex` file into a PDF. Overleaf used it for the original resume.
- **TeX Live**: the big free bundle that holds pdfLaTeX, the LaTeX packages and the fonts.
- **Pass**: one run of pdfLaTeX over the file. Some documents need two runs.
- **pt**: a PostScript point, 1/72 inch. A4 is 595.28 x 841.89 pt.
- **Bind mount**: a folder of Windows shared into a Docker container.
- **SOURCE_DATE_EPOCH**: a setting that fixes the date written into the PDF, so two runs give the same bytes.

## Question

Can a free, local pdfLaTeX rebuild the owner's resume from `data/resume/template/main.tex` with the same layout as the PDF that Overleaf made (`data/resume/master_resume.pdf`)? Which TeX install goes into the backend Docker image?

## Short answer

Yes. Plain Debian packages inside the same base as `Dockerfile.backend` (Debian 13 "trixie") rebuild the PDF with:

- 1 page, A4 (595.28 x 841.89 pt), same as the original,
- the same five fonts and the same four font sizes,
- the same text,
- every one of 3612 characters and 63 lines within **0.0097 pt** of the original (limit: 0.5 pt).

Recommendation: **Option A, Debian packages.** The pinned TeX Live 2025 install (Option B) was not needed.

## What was tested

Everything ran in throwaway containers named `jh-latex-spike-*`, with `--cpus 2`, no ports, the template folder and the original PDF mounted read-only. All outputs (PDFs, logs, aux files) stayed in `data/tmp/latex-spike/`, which was deleted at the end. No resume text was printed or copied. All scripts printed only numbers, font names and True/False.

The tag `python:3.12-slim` was not on the machine. The container used the local `jobhunter-backend` image instead (started as root, entry point replaced). That image is built `FROM python:3.12-slim`, so the Debian layers are the same: Debian 13 (trixie), Python 3.12.16.

### Package sets tried (all with `--no-install-recommends`)

| Set | Packages | Works? | Size added | Install time |
|---|---|---|---|---|
| A0 | texlive-latex-base, texlive-latex-recommended, cm-super-minimal | No: `enumitem` and `titlesec` missing | 271 MB | 96 s |
| **A (recommended)** | texlive-latex-base, texlive-latex-recommended, texlive-latex-extra, cm-super | Yes | about 595 MB (539 MB measured with cm-super-minimal, plus 54 MB for full cm-super) | 451 s + 22 s |
| A-minimal-fonts | same as A but cm-super-minimal instead of cm-super | Yes, same PDF bytes | 539 MB | 451 s |
| A-slim | A0, plus only the `enumitem` and `titlesec` folders copied out of the `texlive-latex-extra` .deb | Yes, same PDF bytes | 271 MB | 277 s |

Notes on the sets:

- In Debian, `enumitem` and `titlesec` live only in `texlive-latex-extra`. So it cannot be avoided with normal packages.
- `texlive-latex-extra` drags in `texlive-pictures` (82 MB installed), `python3` (Python 3.13, about 30 MB), a few Java jar files (`libpdfbox-java`, about 6 MB) and `preview-latex-style`. The app does not use them.
- `geometry` and `hyperref` come from `texlive-latex-base`. `parskip` comes from `texlive-latex-recommended`.
- The bold arrow in the template needs the cm-super font `SFBX1000`. `cm-super-minimal` has it (it holds 41 font files, 29 of them at 10 pt). Full `cm-super` gives byte-identical output.
- Most of the install time is not the download. It is Debian building all TeX formats (pdfTeX, LuaTeX and others) after unpacking.
- Download speed: `deb.debian.org` gave about 42 kB/s here (the 135 MB set would take about 55 minutes). The Tsinghua mirror (`mirrors.tuna.tsinghua.edu.cn`, the same host the project already uses for PyPI) gave 2 to 5 MB/s (135 MB in 63 s). Packages from any official mirror are checked by apt against Debian's signed keys.

### Exact versions (Debian 13 trixie, 2026-12-13)

| Package | Version |
|---|---|
| texlive-base | 2024.20250309-1 |
| texlive-binaries | 2024.20240313.70630+ds-6 |
| texlive-latex-base | 2024.20250309-1 |
| texlive-latex-recommended | 2024.20250309-1 |
| texlive-latex-extra | 2024.20250309-2 |
| texlive-pictures | 2024.20250309-1 |
| cm-super, cm-super-minimal | 0.3.4-17 |
| tex-common | 6.19 |

`pdflatex --version` prints: `pdfTeX 3.141592653-2.6-1.40.26 (TeX Live 2025/dev/Debian)`, kpathsea 6.4.0/dev.

Overleaf made the original with pdfTeX 1.40.27 (TeX Live 2025). So the versions differ by one small step, and the layout still matches.

## Compile results

Command, in a fresh copy of the template:

```
pdflatex -no-shell-escape -interaction=nonstopmode -halt-on-error main.tex
```

- **Passes:** one pass already gives the final layout. Pass 1 and pass 2 give the same positions (0.0 pt difference) and, with SOURCE_DATE_EPOCH, the same bytes. Pass 1 prints one "Rerun to get outlines right" warning from hyperref's `rerunfilecheck` because the `.out` file is new. Pass 2 has no warning. So: run until the log has no "Rerun to get" line, at most 3 passes. In practice that is 2.
- **Time per pass:** about 0.2 s in a folder inside the container (5 runs: 205 to 365 ms). On the Windows bind mount (`data/`, which is inside OneDrive) it was 0.6 to 8 s. The very first pass in a fresh container took up to 21 s (cold caches).
- **Warnings:** 0 overfull boxes, 0 underfull boxes, 0 missing characters, 0 errors.
- **Same input twice:** identical positions (0.0 pt difference on all 551 words).
- **SOURCE_DATE_EPOCH:** without it, the bytes differ on every run (date and file id). With `SOURCE_DATE_EPOCH` set, the bytes are identical across runs, across containers and across the A, A-slim and full cm-super sets. `FORCE_SOURCE_DATE=1` is not needed for this template.

### Safety settings

All checked with a small dummy file, not the resume.

| Setting | Result |
|---|---|
| `-no-shell-escape` | `\write18` is reported as "disabled". No program ran. |
| `openout_any=p` | Writing to `/tmp/...` (outside the work folder) is refused and the compile stops. Debian's default is already `p`. |
| `openin_any=p` | Reading `/etc/passwd` is blocked. **Debian's default is `a`, which allows it.** So the app must set `openin_any=p` itself. |
| The resume with all three settings | Compiles fine, same PDF bytes. |
| Run as the non-root app user (uid 1000) | Works. |

## Comparison with the original PDF

Three independent readers were used. All print numbers only.

| Check | pypdf 7.3.1 (project venv) | poppler 25.03 `pdftotext -bbox-layout` (spike container only) | pdfminer.six 20260107 (throwaway venv in the spike container) |
|---|---|---|---|
| Pages | 1 and 1 | 1 and 1 (`pdfinfo`) | - |
| Page size | 595.28 x 841.89, equal | 595.276 x 841.89 (A4), equal | - |
| Fonts | CMBX10, CMBX12, CMR10, CMTI9, SFBX1000; equal | same 5, all Type 1, embedded (`pdffonts`) | same 5; equal |
| Font sizes | 8.966, 9.963, 14.346, 17.215; equal | - | same 4; equal |
| Text equal (spaces normalised) | True (54 lines, 4171 characters) | True (551 words) | - |
| Positions | line starts and baselines: 54 lines, 0.0 pt. Text pieces: 75 pieces, **19 off by up to 506 pt (false alarm, see below)** | 551 words, 63 lines, largest difference 0.0097 pt, 0 over 0.5 pt | 3612 characters, 63 lines, largest difference 0.0097 pt, 0 over 0.5 pt |
| Left / right text edge | left 25.2 and 25.2; right edge not available | left 25.2 / 25.2, right 570.0795 / 570.0797 | left 25.2 / 25.2, right 570.08 / 570.08 |
| Top of text | 804.734 baseline, equal | 25.2085 from top, equal | 818.61, equal |
| Line start x values (indents) | 25.2, 35.16, 105.98, 205.95, 238.13; equal | - | equal |
| Link boxes (3) | largest difference 0.0 pt | - | - |

The 0.0097 pt differences sit on 15 lines, right after a font change (bold or italic inside a line). They come from rounding in the newer pdfTeX. They are 50 times smaller than the 0.5 pt limit.

One more difference that does not matter for layout: the original says PDF version 1.5, ours says 1.7. Never compare PDF bytes or the version header with the Overleaf PDF.

### Is pypdf alone good enough for the layout check of ADR-011 point 5?

**No, not for all of it.**

What pypdf does well (public API): page count, page size, font names, font sizes, baselines (y) of lines, and the x of the first piece of each line. That covers: one page, A4, fonts and sizes as a subset, left edge, top edge, header position, heading position from the left, bullet indents, and the distance between lines.

What pypdf cannot do reliably:

- **Text after a font change inside a line.** Overleaf's pdfTeX 1.40.27 writes fewer move commands than Debian's 1.40.26 (57 versus 76 `Td` operators in the page). pypdf's text visitor does not add up glyph widths, so on the Overleaf PDF it puts 19 of 75 pieces at the start of the line. A pypdf check would report a 506 pt difference between two PDFs that poppler and pdfminer measure as 0.0097 pt apart.
- **Right text edge.** The public API gives no glyph widths. pypdf's private "layout mode" code (`pypdf._text_extraction`) does compute end positions, but it disagreed by 128 pt on one line and is not a stable API.

The smallest free library that does the full check: **pdfminer.six** (MIT licence, pure Python). It gives every character's box, font name and size, and it matched poppler to the same 0.0097 pt. Its two dependencies, `charset-normalizer` and `cryptography`, are already in `uv.lock`. Adding it is a decision for the Lead (only the Lead changes `pyproject.toml`). It was not installed into the project venv.

A fallback without a new Python package: install `poppler-utils` in the image and call `pdftotext -bbox-layout`. It works, but it is GPL, adds a second program, and parses HTML-like output. pdfminer.six is simpler.

## Recommendation for Phase 3

1. Use Option A: Debian packages in the backend image, pinned to the versions above.
2. Use full `cm-super` (54 MB more than `cm-super-minimal`). Then the owner can add a symbol in another size or style later and the fonts will still be real Type 1 fonts.
3. Pin the base image to `python:3.12-slim-trixie` (or a digest). Today `python:3.12-slim` means trixie. When Debian 14 comes out, the plain tag will move and the pinned TeX versions will no longer exist there.
4. Add a `DEBIAN_MIRROR` build argument, like the existing `PYPI_INDEX`, because `deb.debian.org` is very slow from here.
5. In the compile code: set `openin_any=p`, `openout_any=p` and `SOURCE_DATE_EPOCH` in the environment of the pdflatex call; use `-no-shell-escape -interaction=nonstopmode -halt-on-error`; stop when the log has no "Rerun to get" line; at most 3 passes; a time limit (60 s per pass; a warm pass takes 0.2 to 8 s, the first pass in a fresh container took up to 21 s).
6. Use pdfminer.six for the layout checks (needs the Lead's approval), pypdf for the simple checks.

A-slim (only the two folders copied out of the `.deb`) saves about 270 MB and gives the same bytes. It is not recommended: those files are not tracked by apt, and any new package the owner adds on Overleaf would be missing. Keep it in mind only if image size becomes a problem.

## Proposed lines for Dockerfile.backend

Not applied. Put them right after `FROM`, while the user is still root, before the Python dependency step (so a code change does not rebuild TeX).

```dockerfile
FROM python:3.12-slim-trixie

ARG PYPI_INDEX=https://pypi.org/simple
# Debian mirror for apt. Empty keeps deb.debian.org.
# Example: --build-arg DEBIAN_MIRROR=https://mirrors.tuna.tsinghua.edu.cn
ARG DEBIAN_MIRROR=

# pdfLaTeX and the packages the resume template needs (ADR-011).
# Versions are pinned. The engine check (ADR-011 point 3) is the proof.
RUN if [ -n "$DEBIAN_MIRROR" ]; then \
        sed -i "s#http://deb.debian.org#${DEBIAN_MIRROR}#g" /etc/apt/sources.list.d/debian.sources; \
    fi \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        texlive-latex-base=2024.20250309-1 \
        texlive-latex-recommended=2024.20250309-1 \
        texlive-latex-extra=2024.20250309-2 \
        cm-super=0.3.4-17 \
    && rm -rf /var/lib/apt/lists/* \
    && pdflatex --version | head -n 1

# Safe defaults for any TeX run in this image. The compile code sets them again.
ENV openin_any=p \
    openout_any=p
```

The rest of `Dockerfile.backend` stays as it is.

## How to run the same compile by hand

Inside the backend container (or any machine with the packages above), from a copy of the template in `data/tmp`, never inside `data/resume/template/` itself. In Docker, `/app/data/tmp` is the memory-only folder of ADR-011 point 11, so the files never reach the disk or OneDrive. The flags and settings are the same as the compile code of ADR-011 point 3.

```sh
mkdir -p /app/data/tmp/latex/hand-build
cp /app/data/resume/template/main.tex /app/data/tmp/latex/hand-build/
cd /app/data/tmp/latex/hand-build
export openin_any=p openout_any=p max_print_line=10000 SOURCE_DATE_EPOCH=1765584000
pdflatex -no-shell-escape -interaction=nonstopmode -halt-on-error main.tex
pdflatex -no-shell-escape -interaction=nonstopmode -halt-on-error main.tex
grep -c "Rerun to get" main.log    # 0 means done; at most 3 passes in all
```

The PDF is `main.pdf`. The `.log`, `.aux` and `.out` files hold resume text. The cleanup guard of the app deletes only its own `jh-<32 hex>` work folders, so delete this one yourself when done: `rm -rf /app/data/tmp/latex/hand-build`. Outside Docker, `data/tmp` is on the disk (inside OneDrive today), so delete it at once.

On Windows outside Docker, TeX Live or MiKTeX may work too, but they are other builds and were not tested here. Only the Docker image is the reference. The engine check of the app (ADR-011 point 3), with its sandbox probe, decides on every tailoring run.

## Caveats

- **TeX Live year differs from Overleaf.** Debian trixie ships TeX Live 2024 packages (dated 2025-03-09) with pdfTeX 1.40.26. Overleaf used pdfTeX 1.40.27 (TeX Live 2025). For this template the layout matches within 0.01 pt. A different template could use a package whose behaviour changed between the two years. The engine check (ADR-011 point 3) is what catches that.
- **If Overleaf moves to a newer TeX Live** (it usually does once a year), the owner's next PDF may come from TeX Live 2026. Our image stays on 2024. Most changes do not move text. If the engine check (ADR-011 point 3) then fails, the options are: re-check the template, or move to Option B (a pinned TeX Live install of the same year, from `https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/`). That host gave about 0.5 MB/s here.
- **Pinned Debian versions can disappear.** If Debian publishes a fix for one of these packages, the old version may leave the mirrors and the build fails with "version not found". That is on purpose: bump the pin and run `./jh.ps1 test-latex` (it runs the engine check). For full rebuilds of old versions, `snapshot.debian.org` keeps every version.
- **cm-super is needed.** The bold arrow uses the cm-super font SFBX1000. Without cm-super, pdfTeX would make a bitmap font or fail, and the font check would reject the PDF.
- **Debian's default `openin_any` is `a`.** It lets a `.tex` file read any file the process can read. Always set `openin_any=p`.
- **Two passes in practice.** The second pass only clears a hyperref warning. It does not move text. Keep the "rerun until no warning, at most 3" rule.
- **Speed on the bind mount.** A pass is 0.2 s in a folder inside the container but 0.6 to 8 s on `data/` (Windows, OneDrive). Still fast enough, but a container-local temp folder (for example a `tmpfs` mount, which lives only in memory and is gone when the container stops) would be much faster. ADR-011 point 11 uses this: `data/tmp` is a `tmpfs` mount in Docker.
- **PDF version.** Ours is 1.7, Overleaf's is 1.5. Never compare bytes or the header with the original. Compare layout only.
- **pypdf positions.** pypdf gives wrong x values for text after a font change on Overleaf PDFs. Do not use pypdf piece positions for layout checks. See the section above.
- **Install time.** About 7.5 minutes for one fresh build here, mostly Debian building all TeX formats with 2 CPUs. Docker caches the layer, so it is paid only when the TeX lines change.
- **Not tested:** a real `docker build` of the proposed lines (the base tag was not on the machine and nothing was pulled). The same commands were run by hand in a container of the same Debian release.
