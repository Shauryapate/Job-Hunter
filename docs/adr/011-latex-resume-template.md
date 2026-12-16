# ADR-011: The tailored resume is built from the owner's LaTeX template

Date: 2026-12-13
Status: Accepted, revision 3, 2026-12-13. Replaces ADR-002.
Source: change request from the owner for section 9.4 of the master prompt.
Revision 2 (2026-12-13): tightened after two independent reviews and a trial run of the engine.
Revision 3 (2026-12-13): closes the findings of the three reviews of revision 2. Light rewording is now a term swap only, the review screen has no free text, and the engine check runs fresh on every tailoring run. The record is at the end.

## Words used here

- **LaTeX**: a text file with commands that a program turns into a PDF.
- **Engine**: the program that turns the LaTeX file into a PDF. Here it is pdfLaTeX.
- **Compile**: one full run of the engine that makes the PDF.
- **Pass**: one run of pdfLaTeX over the file. A compile can need two passes.
- **TeX Live, MiKTeX**: free LaTeX installs. Both contain pdfLaTeX. Overleaf uses TeX Live.
- **Docker image**: a packed copy of the app and its tools. The app runs from it.
- **Test stage**: a second build of the same Docker image that also holds the test tools.
- **Memory-only folder (tmpfs)**: a folder that lives in memory. Its files never reach the disk, and they are gone when the container stops.
- **Preamble**: the top part of the LaTeX file, before `\begin{document}`. It sets fonts, margins and styles.
- **Body**: everything after `\begin{document}`. It holds the resume text.
- **Entry**: one job, one project or one degree in the resume.
- **Slot**: a place in the body that holds resume words the app may move. For example one bullet.
- **Skeleton**: the body without the slots. Layout commands, headings, entry titles, blank lines and line endings.
- **Plan**: the list of moves for one tailored resume: the order of the bullets and projects, the dropped bullets and the term swaps. It holds ids only.
- **Term swap**: the only change the app makes to the words of a bullet. One term is replaced by a term that means exactly the same, from a list in config. Example: "ML" becomes "machine learning".
- **Synonym group**: one line of that list. It holds terms that mean exactly the same thing, such as an abbreviation and its long form.
- **Facts bank**: the list of facts read from the resume in Phase 0. Every fact has an id.
- **Hash (SHA-256)**: a short fingerprint of a file. If one byte changes, the hash changes.
- **Point (pt)**: 1/72 of an inch. An A4 page is 595.28 x 841.89 points.
- **Baseline**: the invisible line the letters sit on. We measure where each line of text is by its baseline.
- **Escaping**: writing `\%` or `\&` so LaTeX prints the sign instead of reading it as a command.
- **Type 1 font**: a font stored as outlines, so it prints sharp at any size.
- **Text map**: a table inside the PDF that says which letter each shape is, so the text can be copied and read back.
- **Font encoding (OT1)**: the table that links keyboard characters to font shapes. The old default, OT1, prints some characters as other signs.
- **cm-super**: a free set of Computer Modern fonts in Type 1 form.
- **hyperref**: the LaTeX package that makes the links in the PDF.
- **Strict mode**: the PDF reader stops at the first error in the file instead of guessing.
- **Normaliser**: one function that makes two texts comparable before they are compared (point 4).
- **Ligature**: two letters printed as one shape, for example "fi".
- **Sandbox probe**: a tiny LaTeX file that tries to break out of its folder. It proves that the engine blocks this.
- **Process tree**: a program and every program it started.
- **Fixture**: a made-up file used only by tests.
- **Marker**: a label on a test, so one group of tests can be found and counted.
- **xfail**: a pytest label that says "this test is expected to fail". It hides a failure.
- **JUnit XML report**: a file pytest writes that lists every test and its result.
- **conftest**: the pytest file with shared test setup. Checks in it run for every test.
- **ATS**: the software companies use to read resumes automatically.
- **DOCX**: a Word file.

## Context

The owner writes the resume in LaTeX on Overleaf.
The source is `data/resume/template/main.tex`. The PDF from Overleaf is `data/resume/master_resume.pdf`. Both are git-ignored.

ADR-002 planned to draw a new PDF with ReportLab. That PDF would not look like the resume the owner designed. The owner does not want that.

What the owner asked for:

1. Use the LaTeX file as the only template. No HTML template.
2. Change content only. Never the preamble, fonts, margins, spacing or section styling.
3. Compile with the same engine as Overleaf. The request left the engine name open ("pdfLaTeX / XeLaTeX"). We read it from the PDF: it was made by pdfTeX. `docs/OWNER_TODO.md` item 9 asks the owner to confirm.
4. Output is A4 and exactly one page.
5. Tests fail if page size, page count or layout differs from the original PDF.
6. Keep the owner's own wording. Select and reorder first. Reword lightly at most. Block generic buzzwords.
7. If the content does not fit on one page, drop the least relevant bullet. Never shrink fonts or margins.
8. DOCX is optional and off by default.

### Facts we checked on 2026-12-13

Only structure and numbers were read. No resume text was copied anywhere.

- The original PDF says it was made by pdfTeX 1.40.27 with hyperref. So the Overleaf compiler is **pdfLaTeX** (TeX Live 2025).
- The original PDF has 1 page. The page is 595.28 x 841.89 points. That is A4. It is not rotated.
- Fonts in the PDF: Computer Modern regular, bold and italic, plus one bold font from the cm-super set. All five are Type 1 fonts, stored inside the PDF, with a text map.
- The template is one file. Class `article`, `a4paper`, `10pt`. Packages: geometry, enumitem, titlesec, hyperref, parskip. No font package, no images, no `\input`. Line ends are LF only.
- The body has a centred header and four sections: Education, Experience, Projects, Skills.
- Spacing and size commands (`\vspace`, `\small`, `\fontsize`, `\LARGE`) are also inside the body, not only in the preamble. So protecting the preamble alone is not enough.
- The spacing between the projects is tuned by hand and is not the same everywhere.
- **The page is full.** The last line of text already sits a little inside the bottom margin. So a few extra points of height do not make a second page. They push text lower instead. A page count check alone would miss that.
- No line of the original goes past the right text edge.
- The template uses the OT1 font encoding. In it some plain keyboard characters print as other signs. For example `<` prints as an upside-down exclamation mark and `|` prints as a long dash.
- The lines in the Skills section end in different ways (with `\\`, with a full stop, or with nothing). One skill group wraps onto two lines.
- No LaTeX engine is installed on the laptop of the owner.

## What this changes in master prompt 9.4

Section 9.4 says "choose the most relevant projects and bullets, reorder sections". This ADR narrows four parts:

- **Sections are not reordered.** They keep the order of the template.
- **No project is removed.** All projects stay. Only their order changes.
- **Light rewording means a term swap only** (point 8). The AI model writes no resume text at all.
- **DOCX is optional and off by default.** Section 9.4 asked for PDF and DOCX.

Reason: the spacing in the template is tuned by hand for this order and this content, and free rewording can change the meaning of a fact. Sections 4 and 5 of the master prompt are not touched.

## Decision

### 1. One template, and no fallback

- `data/resume/template/main.tex` is the only template for the tailored PDF.
- There is no HTML template and no ReportLab layout. No other renderer exists in the code.
- If the engine, the template or the original PDF is missing or cannot be read, tailoring stops with a clear message. The app never falls back to another way of making a PDF. The page gate never passes without the original PDF to compare with.
- The template must be one file. If it uses, anywhere in the file, a command that reads another file or runs a program (`\input`, `\@@input`, `\include`, `\InputIfFileExists`, `\import`, `\subfile`, `\includegraphics`, `\pdfximage`, `\lstinputlisting`, `\verbatiminput`, `\bibliography`, `\openin`, `\read`, `\write18`), tailoring stops with a clear message. This list is the second guard. The first guard is the file sandbox of point 3, which the sandbox probe proves on every run.

### 2. Content only

The app reads the template into three kinds of parts:

| Part | What the app may do |
|---|---|
| Preamble | Nothing. It is copied byte for byte. |
| Skeleton | Nothing. It is copied byte for byte. |
| Slots | Only the five moves listed below. |

**Where a slot starts and ends**

- **Bullet slot:** it runs from its `\item` to the end of that bullet's text, without the white space at the end. The **bullet text** is the part after `\item` and the space after it. The white space and blank lines between items belong to the skeleton and stay where they are. A bullet text is never empty.
- **Dropping a bullet** removes its `\item`, its text, and the white space from the end of the item before it (for the first item: from the end of the `\begin{itemize}` line) up to the end of this one. The skeleton check accepts exactly this removal, only for the bullets on the drop list of the plan, and nothing else.
- **Project block:** the lines from the header line of the project to its `\end{itemize}`, both included. Every line outside a block is skeleton and stays at its place. So the hand-tuned spacing lines between projects never move.
- **Skill line:** it is read as label, items, ending. The label is the bold group plus any colon or space right after it. The ending is a last full stop, if there is one, plus the line ending exactly as written. The items are split only at commas at brace depth 0 (a comma inside `{...}` never splits). Only the item texts are slots. The label, every comma with its spaces, and the ending stay at their place.
- **Not splittable:** if an item of a skill line then holds a LaTeX command (point 8 defines it) or a bracket or parenthesis that does not close inside the same item (for example `Cloud (AWS` and `GCP)`), the whole line is not splittable. It keeps its order and is never reordered.

**Shapes the reader refuses**

The reader stops tailoring with a clear error when the template has one of these shapes. The error names the line number, never the text.

- A list nested inside a slot.
- An item with an optional argument (`\item[...]`).
- A `%` comment inside a slot (`\%` is an escape, not a comment).
- An empty bullet.

**The only moves the app may make**

1. Reorder the bullets **inside their own entry**. A bullet whose first word is in `reorder.follow_words` (start list: also, this, these, it, then) stays directly after the bullet above it, so the pair moves together.
2. Reorder the project blocks.
3. Reorder the items inside one skill line that is splittable.
4. Drop a bullet. Only the owner (point 8, hand actions) or recovery step 3 (point 9) drops a bullet.
5. Swap a term (point 8).

**The plan**

- The plan lists every bullet id of every entry exactly once, as kept (with its place) or as dropped. An id that is left out or listed twice is an error, never a silent drop. The same holds for the project ids and for the items of every splittable skill line.
- The AI ranking never drops anything. It only orders ids (point 8).

**What never changes**

- The header (name, contact line).
- The order of the sections.
- The order of the education and experience entries.
- The order of the skill groups (the lines of the Skills section).
- The title, company and date lines of every entry, and the tools line of every project.
- A bullet never moves to another entry or another section. The work was done where the owner wrote it.
- No section, entry or line of a new kind is added. For example, no summary line is added.
- The app never removes a whole section or a whole entry. It removes only bullets, and only as point 9 says. The owner can remove or restore a bullet on the review screen (point 8).
- The output uses only commands that are already at that place in the template. No size, spacing, font, colour or page command is ever added.

**Rules for text that goes into a slot**

Kept bullets are copied from the template byte for byte. The only new text is a term from a synonym group (point 8).

- The AI model never writes LaTeX and never writes resume text. It returns ids only.
- Every term of every synonym group must pass these character rules. The config loader checks them, and our code escapes the term before it goes into the slot.
- Allowed characters: the letters A to Z and a to z, the digits, the space, and `. , ; : ( ) / + - ' % & #`. Any other character is **rejected**, not replaced. This covers the backslash, braces, square brackets, every character outside plain ASCII, and the characters that print wrongly in this template (`| < > " ~ ^ _` and the backtick).
- Two or more hyphens in a row and two apostrophes in a row are rejected. LaTeX would turn them into other signs.
- A term holds single spaces only.
- The output file is written as bytes with LF line ends, like the template. Windows line ends would break the preamble check.
- The tailored `.tex` file is saved next to the PDF in `data/`. The owner can open it in Overleaf.

**Two source checks run before every compile, as plain code**

- **Preamble check:** the preamble of the output is byte-for-byte equal to the template (compared by SHA-256).
- **Skeleton check:** the skeleton of the output equals the skeleton of the template. Every slot holds either its original bytes or its original bytes with exactly the swaps of the plan (point 8, `check_swapped`). Every bullet is still inside the entry it came from. A bullet is missing only if it is on the drop list, and it is removed exactly as described above. Only the five moves are accepted.

### 3. Engine

- Engine: **pdfLaTeX from TeX Live**, the same family and engine Overleaf used. It is free.
- The official place is the backend Docker image. It holds pdfLaTeX and the packages the template needs (geometry, enumitem, titlesec, hyperref, parskip, the Computer Modern fonts and cm-super).
- **The install, chosen by the trial run:** the TeX Live packages of Debian 13 ("trixie"). That is the same Debian the backend image is built on. Four packages, each pinned to one exact version: `texlive-latex-base`, `texlive-latex-recommended`, `texlive-latex-extra` (it holds enumitem and titlesec) and `cm-super` (it holds the bold font of one symbol in the template). The exact versions and the Dockerfile lines are in `docs/research/latex-toolchain.md`.
- The base image is pinned to `python:3.12-slim-trixie`. So a new Debian release cannot change the engine without us seeing it.
- This engine is pdfTeX 1.40.26. Overleaf used 1.40.27. In the trial run the rebuilt PDF still matched the original: 1 page, A4, the same five fonts, the same text, and every letter within 0.01 point. The engine check below is the guard, not the version number.
- If a later Overleaf PDF no longer matches, the fallback is a pinned TeX Live install of the same year as Overleaf (the research note says how). That change needs a new revision of this ADR.
- The app image and the test image share the same TeX build step, so tests and the app always use the same engine. In `docker-compose.yml` the build names the app stage as its target, so the test stage never changes what `docker compose up --build` builds.
- Outside Docker (`./jh.ps1 dev`): the app looks for `pdflatex` on the machine. TeX Live is the supported install. MiKTeX may work, but only with its "install missing packages" option set to "Never", and only if the engine check below passes, sandbox probe included. If no engine is found, the Resume and Job screens say "LaTeX engine not found" and no PDF is made. Everything else still works.
- Compile is local. Nothing is sent to a web service.

**Engine check (the app proves the engine on every run)**

- At the start of **every tailoring run** the app compiles the **untouched** template and compares the result with the original PDF (`compare_exact`): 1 page, A4, same fonts, same text line by line, and every letter at the same place within the tolerance in config. This takes about 1 second in Docker. The very first compile after a container start can take up to 21 seconds.
- The warning baseline of the page gate (point 5) comes from this fresh compile.
- The same check compiles a tiny **sandbox probe** in an empty work folder. The probe tries to read a file outside its folder, to write a file outside its folder, and to run a program with `\write18`. All three must fail. If one of them works, tailoring is refused for this engine. This runs for every engine: TeX Live in Docker, and TeX Live or MiKTeX outside Docker. So the file limits below are proven for the engine in use, not assumed.
- `data/resume/engine_check.json` only shows the last result on the screen. It is never read to skip the check.
- Function: `ensure_engine(cfg, template, original_pdf, state_file, work_root) -> EngineStatus`. In the app, the state file is `data/resume/engine_check.json` and the work root is `data/tmp/latex/`. In `./jh.ps1 test-latex` both point into `/app/data/tmp` (point 7).
- Until the check passes, tailoring is refused. The screen says why, for example "your LaTeX install does not reproduce your Overleaf PDF", "your LaTeX install does not block file access" or "main.tex and master_resume.pdf are not the same version".

**Compile safety**

- Flags: `-no-shell-escape` (the file cannot run programs), `-interaction=nonstopmode` (never wait for typing), `-halt-on-error` (stop at the first error). The flags are one constant in the code. There is no second try with other flags.
- The engine may read and write files only inside its work folder (`openin_any=p`, `openout_any=p`). So even a mistake in escaping cannot read `.env` or other files. The compile code sets both values itself on every run. It does not rely on the install: the default of Debian lets TeX read any file. The sandbox probe proves the limits for each engine.
- The engine gets no variable from `.env` (so no API key) and none of `TEXINPUTS`, `TEXMFOUTPUT` and `TEXMFHOME` (they would widen what it may read). The code also sets `max_print_line=10000`, so log lines never wrap and warnings can be counted. The Phase 3 plan lists the exact variables that are passed.
- A time limit for each pass (start value: 60 seconds; the config loader accepts 5 to 120). The trial run measured about 0.2 seconds for a pass in a memory-only folder, up to 8 seconds on the OneDrive folder, and up to 21 seconds for the very first pass in a fresh container. On time-out the engine and its whole process tree are stopped.
- Passes: the engine runs again while its log says "Rerun to get". At most three passes (`latex.max_passes`; the loader rejects more). Every pass must end without error. If the last allowed pass still asks for another run, the compile fails. In the trial run the first pass already gave the final layout; the second only cleared a note about PDF bookmarks.
- The app sets the date that is written into the PDF (`SOURCE_DATE_EPOCH`): it passes the time the tailoring run started, and it stores that number with the tailored resume in the database. So compiling the same plan again gives the same PDF bytes.
- The work folder starts empty and holds only the generated `.tex`. Any PDF in it is deleted before each pass. So an old or half-made PDF can never be taken for the result.
- If a package or font file is missing, the message names the missing file and says: add it to the TeX package list in `Dockerfile.backend`.
- Tectonic, XeLaTeX and LuaLaTeX were rejected: they are different engines and can move text.

### 4. One version of the resume

The template, the original PDF and the facts bank must be the same version of the resume. The app checks this. It does not trust it.

**The one normaliser.** Version sync, the read-back of point 5 and the keyword report all use one function, `normalise_text`, so two texts are always made comparable the same way:

- Unicode NFKC form. This also expands ligatures, so "fi" as one shape becomes the two letters.
- Every dash (hyphen, en dash, em dash, minus sign) becomes `-`. Every single quote and apostrophe becomes `'`. Every double quote becomes `"`.
- All white space becomes single spaces, and the ends are trimmed.
- A hyphen at the end of a PDF line is accepted both ways: joined to the next word, and kept. So a hyphen that TeX added and a hyphen the owner typed both match.
- The slot side is the plain text the reader computes: escapes resolved (`\%` read as `%`, `\&` as `&`), `--` read as an en dash, `~` read as a space, `\textbf{x}` read as `x`, and `|` read as a long dash (OT1).

**The checks**

- The facts bank remembers the hash of the PDF it was parsed from (`resumes.source_sha256`). If `data/resume/master_resume.pdf` has another hash, tailoring stops. If the stored hash is the hash of `data/resume/uploaded_resume.pdf`, the message names that cause: "the master resume was parsed from an uploaded file; put the same PDF at data/resume/master_resume.pdf or parse again". Otherwise it says "parse the resume again".
- The engine check (point 3) proves that `main.tex` gives the same text as that PDF. So an old `main.tex` next to a new PDF is caught, and the other way round.
- Template bullets and facts-bank bullets must match one to one, in both directions, by their place inside each entry. After the normaliser both texts must be equal, character for character. There is no fuzzy match.
- The same rule holds for the skill items and the project names.
- Swaps and every other rule of point 8 work on the template text of the slot, never on the facts-bank text.
- If anything does not match, tailoring stops and tells the owner which file is out of date. The message also says that an edit of the facts on the Resume page can be the cause. The error holds codes and ids only, never text (point 11).

### 5. Page gate: A4 and exactly one page

After every compile the app checks the PDF, as plain code. This runs in the app on every tailored PDF, not only in tests.

- The PDF opens in strict mode. A broken or cut-off file is rejected.
- Exactly 1 page. Not rotated.
- The page is A4 (595.28 x 841.89 points, within `layout.page_size_tolerance_pt`, start value 0.1 point, the loader accepts at most 0.5) **and** equal to the original PDF. If the original is not A4, tailoring stops.
- All layout checks of point 6 pass, the bullet count and the whole skill items included.
- The engine reported no more warnings than for the untouched template in the fresh engine check of this run: lines too wide ("Overfull"), lines too loose ("Underfull"), missing characters, missing fonts.
- **Read-back is exact.** The page text is built from the lines of point 6: top to bottom by baseline, and left to right inside a line. Both sides go through the normaliser of point 4. Each kept bullet text appears exactly once, in the planned order. No dropped bullet text appears. Each skill line reads back as its planned text: label, items in the planned order, separators and ending. This catches a character that printed as a wrong sign.

A PDF that fails is rejected. It is never shown, saved as final or attached to a draft. There is no "best effort" PDF.

The hash of the PDF that passed is stored together with the hash of its `.tex` (and of the DOCX, when DOCX is on). Saving, showing and attaching check that hash again. So a different file can never take its place.

### 6. What "layout" means and how it is measured

Layout is measured from the PDF itself.

- Two readers are used. **pdfminer.six** (a free library, MIT licence) gives the box, font and size of every letter. It is used for all positions, the right edge and the gaps. **pypdf** is used for the strict open, page count, page size, rotation and the kind of each font.
- pypdf alone is not enough. The trial run showed that it puts text at a wrong x position after a font change inside a line, and it cannot give the right edge.
- Two PDFs are never compared byte by byte, and the PDF version number inside the file is ignored. Overleaf and our engine write these differently for the same layout.
- A **line** is the text pieces that share one baseline (less than 1 point apart). Its place is the x position of its first letter and the y position of its baseline.
- Font names are compared without the random six-letter tag that the engine puts in front.
- Every font must be a Type 1 font, stored inside the PDF, with a text map.
- All positions use one tolerance from config (`layout.position_tolerance_pt`, start value 0.05 point; the loader rejects more than 0.2). The trial run measured at most 0.01 point between our engine and Overleaf, and 0 between two runs of our engine. The smallest change the tests must catch is 1 point. That is 20 times the start value.

Checks on every tailored PDF, each against the original PDF:

| Check | Rule |
|---|---|
| Page | Size and count as in point 5 |
| Fonts | Every font and font size is one the original has |
| Left edge | Text starts at the same x |
| Top | The header block lines sit at the same x and y |
| Right edge | No line ends past the right edge of the original. The end of a line is worked out from the letter widths. |
| Bottom | The last baseline is not lower than the last baseline of the original |
| Section headings | Same titles, same order, same x, same font and size |
| Bullets | The bullet mark, the bullet text and the wrapped lines of a bullet start at the same x as in the original |
| Bullet count | The number of bullet marks equals the number of kept bullets in the plan, and every bullet mark has text on its own line, to its right |
| Line distance | Inside one bullet, the baseline distance between two lines that follow each other equals the original (the distance inside the bullets of the same list) within the tolerance. From the last line of one bullet to the first line of the next, the distance equals the bullet-to-bullet distance of the same list in the original. |
| Gaps in the structure | Each of these equals the original within the tolerance: the gap after each section heading; the gap between the last line of an entry and the next entry or heading; the gap between a project header (its title and tools lines) and its first bullet, compared by project id; and the gaps between blocks, compared by place |
| Skills | The Skills section has the same number of lines, every skill label starts at the same x, and every skill item appears whole on one line. If a reordered line breaks an item over two lines, that reorder is taken back (point 9). |

A tailored PDF may have fewer lines than the original (after a dropped bullet). It may never have tighter or wider gaps.

### 7. Tests that fail when page size, page count or layout differ

**Real-file tests.** They carry the marker `latex` and are listed in `backend/tests/latex_required.txt`. They print only counts and check names, never text, and compare hashes, never text values.

- **Engine check test.** It calls `ensure_engine` on the real files, with the state file and work root in the memory-only folder. It asserts that the check passed and that at least one pass was really compiled, sandbox probe included.
- **Identity render.** `read_template`, then `render` with the identity plan (nothing changed), gives `main.tex` byte for byte.
- **Every reorder.** A plan that makes every allowed reorder (every bullet list reversed, the project blocks reversed, every splittable skill line reversed) is rendered, compiled and passes the full page gate against `master_resume.pdf`.
- **One drop per entry.** A plan that drops one bullet in each entry that has two or more bullets passes the page gate.
- **Version sync.** The slots of `main.tex` match the facts bank: the counts are equal and the normalised texts are equal.

**Fixture tests.** They use the made-up template of "How they run" below.

- **Layout tests.** The fixture is compiled with one thing changed at a time: margin +1 mm, one `\vspace` +1 pt, list spacing +1 pt, heading size, base font size. The layout compare must report a difference for each one. The tests use the tolerance loaded from `config/tailoring.yaml`.
- **Source tests.** A changed margin, font size, `\vspace` value or section style fails the preamble or skeleton check. A plan that moves a bullet into another entry is rejected. A plan that moves the last skill group to the top is rejected. A bullet removed without being on the drop list is rejected. A plan that leaves out or repeats a bullet id is rejected. A `follow_words` bullet moves together with the bullet above it.
- **Reader tests.** A nested list, an `\item[...]`, a `%` comment inside a slot and an empty bullet are each refused, and the error names the line number with no text. A comma inside `{...}` does not split a skill line. A skill line with a bracket that does not close inside one item is not splittable.
- **Gate tests.** Each starts from the committed reference PDF of the fixture and changes one thing with pypdf: a second page; Letter size; a rotation of 90 degrees; one font renamed; one font made TrueType with its font file removed but its name kept; one letter written 5 pt below the last baseline; one letter written 5 pt past the right edge; the file cut in half; a file with no page. Each test asserts that the gate reports exactly the expected check name. One more gate test compiles the fixture with one empty `\item`, and the gate rejects it (bullet count).
- **Character tests.** A synonym term with a forbidden character is rejected by the loader. A compiled fixture shows that the allowed characters read back as themselves after the normaliser.
- **Swap tests.** For each made-up pair of the revision 2 review, the change is impossible now: a removed qualifier ("assisted in", "helped", "part of a team"), two tools that trade places, a small word changed before a number ("by" to "to"), a changed tense, a removed "up to" or "some", one model name replaced by another. `find_swaps` can never produce any of them, and `check_swapped` refuses each one. Further tests: a swap happens only when the job text holds the new term and not the old one; a term matches only at word edges ("ML" is not found inside "HTML"); a term split over two source lines is not matched; a bullet with a LaTeX command gets no swap, while a bullet with only `\&` can; one swap more than `reword.max_swaps_per_bullet`, or one bullet more than `reword.max_bullets`, is refused; `check_swapped` refuses any change outside the listed spans.
- **Loader tests.** A synonym group with a claim word, a negation, a digit, a number word, a term over 4 words, a term that is in two groups, or a bad character is rejected. Each loader limit of point 8 and point 9 is tested at its edge.
- **Buzzword tests.** A final slot text with a blocked word that its original does not have is refused. An original bullet that already has the word is kept.
- **Recovery tests**, with a fake compiler that reports chosen gate results: (a) an overflow caused by swaps: the swaps are taken back one bullet at a time, least relevant bullet first, and no bullet is dropped; (b) a failure that stays after that: the skill reorders are taken back next; (c) only then, for an overflow, the least relevant bullet the owner did not touch is dropped, never the last bullet of an entry, and the drops stop at `overflow.max_drops`; (d) when nothing helps, the failing check is shown and the last PDF that passed is kept; (e) a failure that is not an overflow (for example a new font) runs steps 1 and 2 only; (f) recovery never takes back an owner action. One more recovery test carries the marker `latex`: a full-page fixture where one swap really adds a line, and recovery must take that swap back.
- **Hand action tests.** Each of the five hand actions goes through the source checks, the truth guard and the page gate. Removing the last bullet of an entry is refused. The API refuses any request that carries free text.
- **Version tests.** A new PDF with an old template, an old PDF with a new template, an extra bullet on one side, and a facts-bank text that differs by one digit: each stops tailoring. A facts bank parsed from an uploaded file gives the upload message. A hyphen the owner typed at a PDF line end passes.
- **Compile safety tests** (marker `latex`). The sandbox probe: reading outside the folder, writing outside it and `\write18` all fail, and a fake engine that lets a read through is refused. The time limit: a fixture with an endless loop is stopped at a short test limit, and no engine process is left. The rerun rule: a fixture that always asks for a rerun fails after `latex.max_passes`. A PDF placed in the work folder before a pass is gone.
- **Identity render on the fixture.** `render` with the identity plan gives the fixture bytes.
- **Cleanup tests.** The delete refuses `data/`, `data/resume`, `data/tmp/latex` itself, a folder whose name does not match the pattern, and a link.
- **Leak tests.** Every tailoring exception, raised while resume text is at hand, holds no text in its message.
- **No-fallback test.** With no engine, no template or no original PDF, the app gives a clear error and makes no PDF. A scan of all of `backend/jobhunter/` and of the run-time dependency list fails on any other renderer or converter (reportlab, weasyprint, xhtml2pdf, pdfkit, fpdf, docx2pdf, pypandoc) and on any other engine name (xelatex, lualatex, tectonic, latexmk). `docx` may be imported only in `tailor/render_docx.py`.
- **DOCX tests.** With DOCX off, no DOCX file is made and the DOCX library is not loaded. With DOCX on, the DOCX is built from the plan of the passed PDF, and an older DOCX is not offered next to a newer PDF.

**How they run**

- General tests use a template of a made-up person in `backend/tests/fixtures/`, with a reference PDF made by the pinned engine. The fixture is **written from scratch**. The real template is never copied or adapted. The fixture has these shapes, which a real resume has: a link in a heading; mixed line endings in the skills; a colon outside the bold label; a wrapped skill line; a comma with no space after it; a full stop, a space, then `\\`; `\&` inside a skill label; a last skill line with a trailing space and no `\\`; a project header line ending in `\\%`; lines with only white space inside an itemize; characters outside ASCII (an en dash, curly quotes, an arrow). A second fixture fills its page, so that one swap adds a line.
- Tests that need only PDFs run everywhere, with no engine.
- Every test that needs the engine or the real files carries the marker `latex`. The helper that skips a test when the engine or the real files are missing fails the test if it does not carry the `latex` marker. `xfail` is not allowed on `latex` tests: a check in conftest fails such a test.
- On a normal run (`./jh.ps1 test`), `latex` tests show as **skipped with a reason** when the engine or the real files are missing.
- `./jh.ps1 test-latex` creates `data/tmp` on the host if it is missing. It builds the **test stage** of `Dockerfile.backend` (the same TeX build as the app, plus the test tools). It runs the test image with `./data` read-only at `/app/data` and a memory-only folder at `/app/data/tmp` (`--tmpfs /app/data/tmp:uid=1000,gid=1000,mode=0700,size=64m`). Tests never write to the read-only part. The state file and the work root of `ensure_engine` point into `/app/data/tmp`.
- Inside that container it runs the **whole** test suite (not only `-m latex`) with `JH_REQUIRE_LATEX=1`. With it, a test that would be skipped **fails** instead. pytest writes a JUnit XML report into `/app/data/tmp`. A small check in the same container reads the report and prints one line of counts.
- **The Phase 3 gate passes only if** pytest exits with code 0; the report shows 0 failed, 0 errors, 0 skipped, 0 xfailed, 0 xpassed and 0 deselected; the number of passed `latex` tests equals the number that `pytest --collect-only -m latex` lists, and is at least the number in `backend/tests/latex_expected_count.txt`; and every test named in `backend/tests/latex_required.txt` passed. The QC report quotes the line.

### 8. Wording

Order of work for each job:

1. **Select and reorder.** The AI model ranks the bullets and the project blocks for the job. It returns ids only: one list of every bullet id and one list of every project id, most relevant first. A Pydantic schema checks the reply, and every id must appear exactly once. If the reply fails twice, the template order is used. Plain code then builds the plan: the bullet order inside each entry and the project order follow the ranking (point 2 move 1 keeps `follow_words` pairs together). In each splittable skill line, plain code moves the items that the job text names to the front, in their original order; the other items follow in their original order. Kept bullets are copied from the template source byte for byte. So the owner's wording, bold parts and symbols stay exactly as written.
2. **Term swap: the only light rewording.** The only change to the text of a bullet is a term swap: one term in the bullet is replaced by another term of the **same synonym group** in `reword.synonyms` (config, the owner can edit it).
   - A synonym group lists terms that mean exactly the same thing: an abbreviation and its long form, or two spellings of one product name. The start list: ML / machine learning; NLP / natural language processing; LLM / large language model; GenAI / generative AI; Postgres / PostgreSQL; JS / JavaScript; k8s / Kubernetes; sklearn / scikit-learn; GCP / Google Cloud; AWS / Amazon Web Services. A group never pairs a broader and a narrower term (never "Python" / "programming"). The builder may add plain aliases only.
   - The config loader rejects a group that holds a claim word (`reword.claim_words`, every form, for example lead, leads, leading, led), a negation (`reword.negations`), a digit, a number word (`reword.number_words`), a term of more than 4 words, a term that is in two groups, a term that fails the character rules of point 2, or fewer than two terms. Claim words, negations and number words are used only for this loader check.
   - A swap happens only when the job text holds the new term and does not hold the old one. Matching ignores upper and lower case. Plain code finds and applies the swaps. The AI model writes no text at all.
   - At most `reword.max_bullets` bullets get swaps (start value 3; the loader rejects more than 5). The most relevant bullets get them first. At most `reword.max_swaps_per_bullet` swaps per bullet (start value 2; the loader rejects more than 2).
   - Everything else in the bullet stays byte for byte. A term is matched only at word edges (the character before and after it is not a letter or a digit), outside any LaTeX command, and on one source line with single spaces. The new term is written exactly as it is listed in config, escaped by our code.
   - **LaTeX command** here means a backslash followed by letters. The escapes `\&`, `\%`, `\$`, `\#` and `\_` are not commands for this rule. A bullet whose text holds a LaTeX command is never swapped.
   - `check_swapped` proves that the new text equals the original with exactly the listed spans replaced, each by a term of the same group. Any other difference is refused.
   - The review screen shows every swap. The owner can reject each one.
3. **Buzzword guard.** A list of generic words (for example "passionate", "results-driven", "synergy", "cutting-edge") lives in `config/tailoring.yaml`. Matching ignores upper and lower case, treats a hyphen and a space as equal, and also matches the -s, -ed and -ing forms. The check runs on the final text of every slot: a listed word may appear only if it is already in the original text of that same slot. A swap cannot add such a word, but the check stays as a guard.
4. **Truth guard, unchanged.** Every output bullet names its fact id. No new skill, tool, number, employer, date, degree or certificate. The terms of one synonym group count as one term. A bullet that fails the truth guard is used without its swaps.

By default every bullet is kept, because the page is designed to be full. The main change is the order: the most relevant project and the most relevant bullets come first.

**Hand actions on the review screen**

- The owner can: remove or restore a bullet, move a bullet inside its entry, move a project block, and accept or reject each swap. Nothing else. There is no free-text box. To add or change a fact, the owner edits the resume on Overleaf and brings the new `main.tex` and PDF in again (`docs/OWNER_TODO.md` item 10).
- Every hand action is one of the five moves of point 2. It goes through the same source checks, truth guard and page gate. The owner cannot remove the last bullet of an entry (`overflow.min_bullets_per_entry`).
- A bullet the owner removed, restored or moved, and a swap the owner accepted or rejected, count as owner actions. Recovery never takes back an owner action (point 9).
- Function: `apply_hand_edits(tailored_id, edits, session, cfg)`. It runs the same path as a tailoring run after the ranking, the fresh engine check included.

### 9. Overflow and recovery

The page "overflows" when the PDF has more than one page or the bottom check of point 6 fails.

When a PDF fails the page gate, recovery runs. It never takes back an owner action. Its order:

1. Take back the app's swaps, one bullet at a time, least relevant bullet first. Compile again after each.
2. Take back the app's skill-line reorders. Compile again.
3. Only for an overflow: drop the least relevant bullet that the owner did not touch, and compile again. Repeat at most `overflow.max_drops` times (start value 4; the loader rejects more than 6). Every entry keeps at least `overflow.min_bullets_per_entry` bullets (start value 1; the loader rejects less than 1).
4. If it still fails: the screen shows the failing check (its name, never text) and keeps the last PDF that passed for this job. If no PDF has passed yet, it offers the original PDF.

- **Relevance** is the order of the AI ranking. It is a strict order, so there are no ties. When the template order is used (the ranking failed), a bullet lower in the template counts as less relevant.
- The app never changes fonts, margins, spacing or the preamble.
- Every dropped bullet is shown to the owner on the review screen. The owner can restore it, and that is then an owner action.
- **Why step 3 is only a safety net.** Reordering keeps the page height: the space between items is skeleton, and the trial measured equal gaps for every bullet pair and every project pair. Only a swap can make a bullet longer. So after steps 1 and 2 the page holds the original content in a new order, which always fits. Step 3 is reached only when owner actions keep it from fitting, for example swaps the owner accepted.

The recovery tests are in point 7. They use a fake compiler, plus one `latex` test where a swap really adds a line on a full page.

### 10. DOCX

- DOCX is optional. `config/tailoring.yaml` has `docx: { enabled: false }`. Off is the default.
- When the owner turns it on, a plain one-column A4 DOCX is built from the same plan as the PDF that passed the page gate, and only after it passed. Its hash is stored with the hashes of that PDF and `.tex`. Showing and attaching check that the DOCX belongs to the current passed PDF of that job. The screen says that its look differs from the PDF.
- The DOCX is never turned into a PDF. It is never attached to a draft without its own click by the owner.
- With DOCX off, no DOCX file is made and the DOCX library is not loaded. `python-docx` stays a normal dependency, so turning DOCX on needs no rebuild. Only `tailor/render_docx.py` imports it.

### 11. Privacy of the compile and of the tests

The engine prints resume text in its messages. So:

- What the engine prints and its log file stay in the work folder. They never go into the app log, an error message or an API answer.
- The compile result holds only numbers: exit code, number of passes, and counts of warnings.
- Layout messages hold only check names, line numbers, positions and font names. Never the text of a line.
- Tailoring errors in the API are fixed short codes with a fixed sentence.
- `TextRejected`, `StaleResume` and every other tailoring exception carry codes and ids only, never text. Every Pydantic model that holds resume text sets `hide_input_in_errors=True`, so its errors do not print the text.
- The work folder is `data/tmp/latex/jh-<32 random hex characters>/`. It is deleted after every run, also after an error. If a file is locked, the delete is tried once more.
- **Cleanup guard.** The delete removes only the folder this run created. It checks that the name matches the random pattern, that the resolved path is inside `data/tmp/latex/`, and that the folder is not a link. Anything else is refused.
- In Docker, `data/tmp` is a memory-only folder: a `tmpfs` mount at `/app/data/tmp` in `docker-compose.yml`, with `uid=1000,gid=1000,mode=0700`. `./jh.ps1 up` creates `data/tmp` on the host first. So the work files never reach the disk or OneDrive, and a pass takes about 0.2 seconds instead of up to 8.
- Real-file tests compare hashes and print counts and check names only. They never compare text values in an assert. They are never run once per bullet with the bullet text in the test name.
- Research notes and QC reports may hold numbers, counts and font names measured on the real files. They never hold text from them.
- A local-only leak test checks that no **word group** of the real template is in any tracked file. A word group is any 8 words in a row from a slot text of the real template. Skeleton text is not counted. The test prints only a count.
- The tailored files on disk are named by the job id plus a short hash (for example `1234-9f3a2c1d.pdf`), never by the job title or company. Logs name files the same way. The name of the attachment in a Gmail draft (Phase 4) follows the pattern of point 12; its Role and Company parts are cut down to letters, digits and hyphens, at most 40 characters each.
- `data/` is inside OneDrive today, so OneDrive uploads tailored resumes too. See `docs/OWNER_TODO.md` item 6.

### 12. What stays the same

- Truth guard, keyword report with gaps (it uses the normaliser and counts one synonym group as one term), side-by-side difference view (it shows every swap) and the attachment name pattern `Firstname_Lastname_Role_Company`.
- ATS check: the text is read back out of the PDF and checked for name, contact, headings, dates and bullets in the right order. If the check finds a problem that only a preamble change could fix, the app reports it to the owner as advice and changes nothing.

## Cost

- The backend Docker image grows by about 595 MB because of TeX Live (from about 0.7 GB to about 1.3 GB). The first build of that step takes about 8 minutes. That was measured with a fast Debian mirror (`DEBIAN_MIRROR` in `.env`); with the default mirror on this network the download alone can take about an hour. Docker keeps the result, so later builds skip it.
- One new free library, pdfminer.six, for measuring the layout. The Lead adds it at the start of Phase 3.
- Without Docker, PDF tailoring needs a free LaTeX install on the laptop.
- When the resume changes on Overleaf, the owner puts the new `main.tex` and the new PDF in place and parses again. If the new template needs a new LaTeX package, that package must be added to the image.
- After dropped bullets there is some white space at the bottom of the page.
- Every tailoring run spends about 1 second on the fresh engine check and the sandbox probe.
- `reportlab` is no longer used by the app. Tests may still use it to build small test PDFs, so it moves to the dev group at the start of Phase 3. `python-docx` stays a normal dependency, and DOCX stays off in config.
- Phase 3 gets extra work: a template reader, the source checks, the swap code, the compile step, the engine check with its sandbox probe, the layout checks, the Docker test stage and the check of the test-latex report.

## Rejected options

- **ReportLab layout (ADR-002).** The resume would not look like the owner's design.
- **HTML to PDF.** Same problem, and the owner said no.
- **Compile on Overleaf or another web service.** The resume would leave the machine without a click from the owner.
- **Shrink fonts or margins to fit.** The owner said no.
- **Let the AI model write LaTeX.** Too easy to break the layout, and it is a security risk.
- **Let the AI model reword bullets within closeness limits (revision 2).** Two reviews showed that a removed qualifier, two words that trade places, a changed small word or a changed tense still pass any closeness limit. A term swap from a fixed list cannot change the meaning.
- **Free-text edits on the review screen.** They could drop bold text or leave an empty bullet, and each would need its own rules. The owner changes facts on Overleaf.
- **Keep the engine check result and reuse it.** A package update can change the layout without changing the version line of the engine. The check takes about a second, so it runs fresh every time.
- **Reorder sections, remove projects, reorder skill groups.** The hand-tuned spacing and the mixed line endings make these risky. Order of projects, bullets and skill items gives most of the benefit.
- **Check the engine only in a test.** A test can be skipped. The app must prove its own engine.
- **pypdf alone for the layout checks.** Wrong x positions after a font change, and no right edge (trial run).
- **The `pdftotext` program (poppler) for positions.** It measures well, but it is a second program with a GPL licence and its output must be parsed. pdfminer.six is simpler.
- **A hand-picked small TeX install** (only the two missing package folders copied in). About 270 MB smaller, but a new package from Overleaf would be missing and the system would not know the copied files.
- **A work folder outside `data/`.** Rule 6 says personal data stays in `data/`. The memory-only mount gives the same speed inside `data/`.

## Review record

### Revision 2

On 2026-12-13 two independent reviewers read revision 1. Separately, a trial run compiled the real template in a throwaway Docker container and compared the result with the original PDF. Only numbers, counts and font names were written down (`docs/research/latex-toolchain.md`).

The two reviews listed 40 points. 13 were marked blocking, and some of those were the same gap seen from two sides. The table lists the gaps that revision 2 closed:

| Gap | Closed in |
|---|---|
| The gate could pass with every engine test skipped | Point 7, `JH_REQUIRE_LATEX` and "0 skipped" |
| The Docker image could not run the tests | Point 7, test stage with the same TeX build |
| The engine was proven only by a test | Point 3, engine check in the app |
| Vertical spacing, bottom and right edge were not measured | Points 5 and 6 |
| A bullet could move to another entry | Point 2 |
| "Light rewording" had no exact measure and could change meaning | Point 8 (narrowed again to a term swap in revision 3) |
| Slot edges, mainly in the skill lines, were not defined | Point 2 |
| Old template with a new PDF (or the other way) was not caught | Point 4 |
| Plain characters could print as wrong signs | Points 2 and 5 |
| Reordering skill groups could break lines | Point 2: groups keep their order |
| Resume text could leak through test output and error messages | Point 11 |
| A stale or half-made PDF could pass | Points 3 and 5 |

What the trial run measured, and what the Lead decided from it:

| Question | Answer | Where |
|---|---|---|
| Which TeX install? | Debian 13 packages, pinned versions | Point 3 |
| Does it rebuild the Overleaf PDF? | Yes. 1 page, A4, same five fonts, same text, every letter within 0.01 point | Point 3 |
| How many passes? | Run again while the log asks for it, at most 3. In practice 2 | Point 3 |
| Is the default install safe? | No. Debian lets TeX read any file, so the compile code sets the limits itself | Point 3 |
| Which PDF reader for positions? | pdfminer.six. pypdf alone gives wrong positions | Point 6 |
| How small can the tolerance be? | 0.05 point (Lead decision, from a measured 0.0097 point) | Point 6 |
| Where does the work folder live? | `data/tmp`, as a memory-only mount in Docker (Lead decision; the trial suggested a memory-only folder) | Point 11 |
| How much bigger is the image? | About 595 MB | Cost |

### Revision 3

On 2026-12-13 three reviewers read revision 2: one checked that the old findings were really closed, one checked that the documents agree and can be built, and one hunted for new loopholes. They found 52 points:

| Reviewer | Blocking | Non-blocking | Notes |
|---|---|---|---|
| Closure of the old findings (K) | 1 | 6 | 6 |
| Consistency and buildability (B) | 2 | 14 | 5 |
| Fresh loophole hunt (L) | 5 | 10 | 3 |
| **Total** | **8** | **30** | **14** |

The Lead decided how to close them (decisions D1 to D8). Every finding has a row. "Deferred" means the Phase 3 plan decides it, for the reason given.

| # | Finding (severity) | How revision 3 closes it | Where |
|---|---|---|---|
| K1 | Rewording can drop limiting words such as "assisted in" (blocking) | Closed. Rewording is a term swap from a fixed list; the code cannot remove a word (D1) | Point 8 step 2, point 7 swap tests |
| K2 | The gate passes when no `latex` test runs (non-blocking) | Closed. Whole suite, exit code 0, all six counts 0, collected count, minimum count file, required list (D3) | Point 7 "How they run" |
| K3 | test-latex mounts `./data` read-only, but the engine check writes (non-blocking) | Closed. Memory-only folder at `/app/data/tmp`; state file and work root are arguments (D7, D4) | Points 3 and 7 |
| K4 | File limits proven only for TeX Live, MiKTeX allowed (non-blocking) | Closed. Sandbox probe for every engine on every run (D4) | Point 3 |
| K5 | The saved engine check misses package updates (non-blocking) | Closed. The check runs fresh on every run; the file is never read to skip it (D4) | Point 3 |
| K6 | Overflow tests point to rules, not tests (non-blocking) | Closed. Recovery tests (a) to (f) with a fake compiler, plus one `latex` swap test (D2) | Point 7 recovery tests, point 9 |
| K7 | ARCHITECTURE 6.1 drops ADR rules (non-blocking) | Closed. 6.1 lists every rule or names the ADR point (D8) | ARCHITECTURE 6.1 "Rules" |
| K8 | Read-back has no rule for plain text (note) | Closed. One normaliser for version sync, read-back and keyword report (D8) | Points 4 and 5 |
| K9 | "Cannot be split cleanly" is not defined (note) | Closed. Split only at commas at brace depth 0; any other shape is not splittable (D8) | Point 2 |
| K10 | No module counts the lines of a reworded bullet (note) | Closed. The line rule is gone with free rewording; a swap that adds a line fails the gate and recovery takes it back (D1, D2) | Points 8 and 9, point 7 recovery `latex` test |
| K11 | Pass time "under 10 seconds" does not match the trial (note) | Closed. Trial numbers: about 0.2 s in memory, up to 8 s on OneDrive, up to 21 s first pass (D8) | Point 3, ARCHITECTURE 6.1 config |
| K12 | The record credits the trial with two Lead decisions (note) | Closed. Table renamed; both rows say "Lead decision" (D8) | Review record, revision 2 |
| K13 | "Word group" in the leak test is not defined (note) | Closed. Any 8 words in a row of a slot text; skeleton not counted (D8) | Point 11 |
| B1 | test-latex read-only mount makes the engine check test fail (blocking) | Closed. `data/tmp` created first, tmpfs with uid, gid and mode, `ensure_engine` with state file and work root (D7, D4) | Points 3 and 7, ARCHITECTURE 6.1, PROGRESS |
| B2 | Hand edits have no recovery or limits (blocking) | Closed. Five hand actions, no free text; recovery never takes back an owner action; `apply_hand_edits` (D2) | Points 8 and 9, ARCHITECTURE 6.1 |
| B3 | Read-back: source and PDF text not comparable; apostrophe reads back curly (non-blocking) | Closed. The normaliser unifies quotes and dashes and accepts a line-end hyphen both ways (D8) | Points 4 and 5 |
| B4 | The engine is not fully pinned; cache misses package updates (non-blocking) | Cache part closed by the fresh check (D4). Pinning `texlive-binaries`, `texlive-base` and `tex-common` and a `-recorder` file hash are **deferred to the Phase 3 plan**: the fresh check already catches any layout change, so extra pins only make failures rarer, and they need a real `docker build` | Point 3 |
| B5 | `openin_any` and `openout_any` may do nothing on MiKTeX (non-blocking) | Closed. Sandbox probe for every engine (D4) | Point 3 |
| B6 | Function contracts in 6.1 miss inputs and homes (non-blocking) | Closed. Shared types, `check_pdf` with plan, template, fingerprint, baseline and config, work folder owner, normaliser module, ranking and plan, section 2 and section 9 lists, loader limits (D8) | ARCHITECTURE sections 2, 6.1 and 9 |
| B7 | The compose tmpfs needs owner and mode (non-blocking) | Closed. `uid=1000,gid=1000,mode=0700`, and `./jh.ps1 up` creates `data/tmp` first (D7) | Point 11, PROGRESS |
| B8 | Gate tests cannot be built from small ReportLab PDFs (non-blocking) | Closed. Gate tests change one thing in the fixture reference PDF with pypdf and assert the exact check name | Point 7 gate tests |
| B9 | Moving `python-docx` to an optional extra would break turning DOCX on (non-blocking) | Closed. `python-docx` stays a normal dependency; DOCX stays off (D8) | Point 10, Cost, PROGRESS |
| B10 | A test stage changes what `docker compose up --build` builds (non-blocking) | Closed. The compose build names the app stage as target (D7) | Point 3, PROGRESS |
| B11 | `DEBIAN_MIRROR` is not wired into compose or `.env.example` (non-blocking) | Closed. Build argument from `.env` with an empty default, in `.env.example` and the README; "8 minutes" says it used a fast mirror (D7) | Cost, PROGRESS, OWNER_TODO |
| B12 | A resume parsed from an upload can never pass the version check (non-blocking) | Closed. The message names the upload cause (D8) | Point 4 |
| B13 | Line distance and the gap inside a project block are not defined (non-blocking) | Closed. Both defined; header to first bullet compared by project id (D8) | Point 6 table |
| B14 | No tests for compile safety and the identity render (non-blocking) | Closed. Compile safety tests and identity render tests (D8) | Point 7 |
| B15 | Real-file tests not tied to a marker; "word group" would match the skeleton (non-blocking) | Closed. Marker rule and required list (D3, D6); skeleton not counted (D8). How the leak test sees the tracked files inside test-latex (the image has no `docs/` and no `.git`) is **deferred to the Phase 3 plan**, because it depends on how the test stage is built; it must never skip | Points 7 and 11 |
| B16 | The hand-compile recipe works outside `data/` and uses another name (non-blocking) | Closed. The recipe works in `data/tmp` and says "engine check" (D8) | `docs/research/latex-toolchain.md` |
| B17 | One warning takes back every rewording; log lines wrap at 79 (note) | Closed. Swaps are taken back one bullet at a time (D2); `max_print_line=10000` | Points 3 and 9 |
| B18 | Same bytes on a recompile need the stored epoch (note) | Closed. `SOURCE_DATE_EPOCH` is stored with the tailored row (D8) | Point 3 |
| B19 | Technical words not explained (note) | Closed. New entries in "Words used here"; OWNER_TODO explains its words (D8) | Words used here, OWNER_TODO |
| B20 | The 9.4 change list leaves out DOCX (note) | Closed. DOCX optional and off is listed (D8) | "What this changes in master prompt 9.4" |
| B21 | "Any LaTeX command" is unclear for escapes (note) | Closed. A command is a backslash followed by letters; the five escapes are not commands (D1) | Point 8 |
| L1 | Rewording can change meaning in seven ways (blocking) | Closed. Term swap only; one test per made-up pair (D1) | Point 8, point 7 swap tests |
| L2 | "0 failed and 0 skipped" can be met with nothing run, errors, xfail or a missing marker (blocking) | Closed (D3) | Point 7 "How they run" |
| L3 | The saved engine check lets the test pass without compiling (blocking) | Closed. Fresh check; the test asserts at least one pass; the baseline comes from the fresh run (D4) | Points 3, 5 and 7 |
| L4 | "Drop a bullet" contradicts the skeleton rule; an empty `\item` passes (blocking) | Closed. The slot includes its `\item`; drops are explicit; bullet count check; empty `\item` gate test (D5) | Points 2, 6 and 7 |
| L5 | No test tailors the real template (blocking) | Closed. Four real-file tests and the new fixture shapes (D6) | Point 7 |
| L6 | A plan that leaves out bullet ids becomes a silent drop (non-blocking) | Closed. Every id exactly once; the ranking never drops (D5) | Point 2 "The plan" |
| L7 | Version sync removes a typed hyphen; the match is not said to be exact (non-blocking) | Closed. The line-end hyphen is accepted both ways; exact match after the normaliser; rules work on the template text (D8) | Point 4 |
| L8 | Read-back is a loose search; cleaning and text order not defined (non-blocking) | Closed. Exact read-back with the normaliser; page text order from the lines of point 6 (D8) | Point 5 |
| L9 | Hand edits can drop bold text or leave an empty bullet (non-blocking) | Closed. No free text on the review screen (D2) | Point 8 |
| L10 | The config loader does not limit the safety values (non-blocking) | Closed. Loader limits; layout tests read the tolerance from config (D8) | Points 3, 5, 6, 8 and 9, ARCHITECTURE 6.1 |
| L11 | The sandbox is assumed; the environment and the preamble are open (non-blocking) | Closed: the sandbox probe (D4), no `.env` variables and no `TEXINPUTS`, `TEXMFOUTPUT` or `TEXMFHOME` for the engine, and the refusal list covers the whole file. The exact variable list and an `.fls` file check are **deferred to the Phase 3 plan**: the probe already proves the sandbox on every run, and the list differs between Linux and Windows | Points 1 and 3 |
| L12 | test-latex mounts `data/` read-only, but the code writes there (non-blocking) | Closed (D7) | Point 7 |
| L13 | Text can leak through exceptions, Pydantic errors, pytest output and the file name (non-blocking) | Closed. Codes and ids only, `hide_input_in_errors`, hash compares, file name is job id plus a short hash (D8) | Point 11 |
| L14 | The cleanup delete has no guard (non-blocking) | Closed. Only this run's folder, name pattern, resolved path, no link (D8) | Point 11, point 7 cleanup tests |
| L15 | Slot edges undefined for nested lists, `\item[...]`, comments and commas in brackets (non-blocking) | Closed. The reader refuses these shapes with a line number; split rule (D8) | Point 2 |
| L16 | A skill reorder can split a skill name over two lines (note) | Closed. Every skill item must appear whole on one line, else the reorder is taken back (D8) | Point 6 Skills row, point 9 |
| L17 | Moving a bullet can break one that refers to the bullet above (note) | Closed. `follow_words` pairs move together (D5) | Point 2 move 1 |
| L18 | The DOCX is not tied to the PDF that passed (note) | Closed. Built from the same plan; its hash is stored with the pair (D8) | Point 10 |
