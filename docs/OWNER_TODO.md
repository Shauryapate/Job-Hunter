# Owner to-do list

Things only you can do. None of them blocks the build. The app works with mocks until you add them.
Everything here is free.

## Needed for real use

| # | What | Why | How | Status |
|---|---|---|---|---|
| 1 | Groq API key | Main AI for reading jobs and writing | Sign up at console.groq.com, create a key, put it in `.env` as `GROQ_API_KEY=...` | Done 2026-12-13. Key works. |
| 2 | Gemini API key | Backup AI when Groq is busy | Get a key at aistudio.google.com, put it in `.env` as `GEMINI_API_KEY=...` | Done 2026-12-13. Key works. |
| 3 | Gmail `credentials.json` | Lets the app read job alert emails and create drafts | Steps will be in the README in Phase 4 | Not needed until Phase 4 |
| 4 | Turn on job alerts on LinkedIn, Naukri, Indeed and others | These portals are read only from the emails they send you | Steps will be in the README in Phase 4 | Not needed until Phase 4 |
| 5 | Adzuna API key (optional) | A free job search API that allows personal job search | Register at developer.adzuna.com. Decision is made in Phase 1. | Not needed until Phase 1 |

## Please do soon

| # | What | Why |
|---|---|---|
| 6 | **Pause OneDrive sync for this folder**, or move the project out of OneDrive | The folder `Desktop\Job Hunter` is inside OneDrive. OneDrive tries to upload `.venv` and `node_modules` (many thousands of small files). This makes installs very slow and can lock files. It also uploads your `data/` folder (resume, database) to Microsoft's cloud. |
| 7 | Check the parsed resume on the Resume page and press Confirm | Everything else depends on these facts being right |
| 8 | After adding the Groq key, open console.groq.com, Settings, Limits | Our research could not confirm the exact free limits from the public docs. Tell us the numbers if they are lower than 1,000 requests per day. |
| 9 | In Overleaf open Menu, then Settings, then Compiler. Check that it says **pdfLaTeX** | Your PDF says it was made by pdfLaTeX, so the app uses pdfLaTeX. This is only a double check. Tell us if Overleaf shows something else. |
| 10 | Each time you change your resume on Overleaf: open Menu, then Download, then Source. You get a zip file. Take `main.tex` out of it. Use the Download PDF button for the PDF. Save them as `data/resume/template/main.tex` and `data/resume/master_resume.pdf`. Then press Parse on the Resume page and confirm. | The app needs the LaTeX file, the PDF and the parsed facts to be the same version. If they differ, tailoring stops and tells you which file is old. If you added a new LaTeX package on Overleaf, tell us: it must be added to the app too. |

## Things you should know

- **Gmail can never be "draft only" on Google's side.** Google has no permission that allows making drafts but blocks sending. So the app is built with no send function at all, and a test fails the build if anyone adds one. You are the only one who presses send.
- **Gmail will ask you to sign in again every 7 days.** This is Google's rule for free personal apps in "Testing" mode. It takes about 20 seconds.
- **Gemini's free tier may use what you send to improve Google's products**, and a human reviewer may read it. So by default the app sends resume text only to Groq, never to Gemini. Gemini is used only for public job descriptions. You can change this in Settings.
- Your resume was found at the `data/Resume/` folder. A copy was made at `data/resume/master_resume.pdf`, which is the path the app uses.
- Your LaTeX folder was renamed from `data/resume/Templates` to `data/resume/template`. That is the path you gave. Nothing inside was changed.
- **Tailored resumes use your own LaTeX file** (ADR-011). The app changes content only. It never changes the preamble (the top part of the file that sets fonts and margins), fonts, margins or spacing. Every PDF must be A4 and one page, or it is rejected.
- **How tailoring reads your request.** Your bullets are kept, word for word, and put in a new order: the most useful project and the most useful bullets go first. The items inside one skills line may be reordered. Sections, education, experience and the skills lines never move, and no project is removed. A bullet never moves to another project or job. A bullet that starts with a word like "This" or "Also" stays right after the bullet above it. Tell us if you want any of this different.
- **The only change to your words is a term swap.** The app may swap a term for its exact alias, for example "ML" for "machine learning". It does this only when the job ad uses the other form. The aliases come from a list that you control (`reword.synonyms` in `config/tailoring.yaml`). At most 3 bullets get a swap (you can change this number in the same file). The AI writes no text: it only decides the order. You see every swap on the review screen and can reject each one.
- **The review screen has no free-text editing.** There you can remove or restore a bullet, move a bullet inside its job or project, move a project, and accept or reject each swap. To add or change a fact, change the resume on Overleaf and put the new files in place (item 10).
- **The app checks its LaTeX engine and its safety on every tailoring run.** The engine is the program that turns your LaTeX file into a PDF. At the start of each run (about one second) the app turns your untouched file into a PDF and compares it with your Overleaf PDF. It also checks that the engine cannot read or write files outside its own work folder and cannot start other programs. If a check fails, it stops and tells you why.
- **The LaTeX engine (pdfLaTeX) is free and lives inside Docker.** Docker runs the app in a packed box with all its tools. Start the app with `docker compose up` to make tailored PDFs. If you run the app without Docker, install TeX Live (a free LaTeX bundle, the same family Overleaf uses). MiKTeX (another free LaTeX bundle for Windows) may also work, but only if you set its "install missing packages" option to "Never", and only if the safety check above passes. Without an engine the app still works, but it cannot make a tailored PDF and it will say so. When the engine is added (Phase 3), the Docker build takes about 8 minutes longer once and the app needs about 600 MB more disk space. The 8 minutes were measured with a fast download mirror (`DEBIAN_MIRROR` in `.env`, see the README). Without it, the first build can take about an hour on this network.
- A Word file (DOCX) is off by default. To turn it on later, open `config/tailoring.yaml`, change `enabled: false` to `enabled: true` under `docx`, and restart the app. It is made from the same choices as the PDF, and it will look plainer than the PDF.
- Never commit `.env` or anything in `data/`. Git already ignores both.
