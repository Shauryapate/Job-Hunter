# Owner to-do list

Things only you can do. None of them blocks the build. The app works with mocks until you add them.
Everything here is free.

## Needed for real use

| # | What | Why | How | Status |
|---|---|---|---|---|
| 1 | Groq API key | Main AI for reading jobs and writing | Sign up at console.groq.com, create a key, put it in `.env` as `GROQ_API_KEY=...` | Not done |
| 2 | Gemini API key | Backup AI when Groq is busy | Get a key at aistudio.google.com, put it in `.env` as `GEMINI_API_KEY=...` | Not done |
| 3 | Gmail `credentials.json` | Lets the app read job alert emails and create drafts | Steps will be in the README in Phase 4 | Not needed until Phase 4 |
| 4 | Turn on job alerts on LinkedIn, Naukri, Indeed and others | These portals are read only from the emails they send you | Steps will be in the README in Phase 4 | Not needed until Phase 4 |
| 5 | Adzuna API key (optional) | A free job search API that allows personal job search | Register at developer.adzuna.com. Decision is made in Phase 1. | Not needed until Phase 1 |

## Please do soon

| # | What | Why |
|---|---|---|
| 6 | **Pause OneDrive sync for this folder**, or move the project out of OneDrive | The folder `Desktop\Job Hunter` is inside OneDrive. OneDrive tries to upload `.venv` and `node_modules` (many thousands of small files). This makes installs very slow and can lock files. It also uploads your `data/` folder (resume, database) to Microsoft's cloud. |
| 7 | Check the parsed resume on the Resume page and press Confirm | Everything else depends on these facts being right |
| 8 | After adding the Groq key, open console.groq.com, Settings, Limits | Our research could not confirm the exact free limits from the public docs. Tell us the numbers if they are lower than 1,000 requests per day. |

## Things you should know

- **Gmail can never be "draft only" on Google's side.** Google has no permission that allows making drafts but blocks sending. So the app is built with no send function at all, and a test fails the build if anyone adds one. You are the only one who presses send.
- **Gmail will ask you to sign in again every 7 days.** This is Google's rule for free personal apps in "Testing" mode. It takes about 20 seconds.
- **Gemini's free tier may use what you send to improve Google's products**, and a human reviewer may read it. So by default the app sends resume text only to Groq, never to Gemini. Gemini is used only for public job descriptions. You can change this in Settings.
- Your resume was found at the `data/Resume/` folder. A copy was made at `data/resume/master_resume.pdf`, which is the path the app uses.
- Never commit `.env` or anything in `data/`. Git already ignores both.
