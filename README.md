# PVS-Open

<details>
<summary><strong>Changelog — Latest: v0.2.0 (Guided Querying &amp; Full Downloads)</strong></summary>

### v0.2.0
- **Check before you pull**: When your question has several filters or everyday wording, your AI now runs a quick pre-check first — showing how many FDA reports match, catching terms that don't match FDA wording, and suggesting exact terms or brand-vs-generic options before pulling full results.
- **No walls of text**: Chat and page previews stay concise (at most 5 sample items), so you confirm the exact question first instead of getting flooded with huge tables.
- **Friendly pause on huge queries**: If a question is very broad (thousands of raw reports), PVS-Open pauses, explains why, and lets you narrow it down, view a grouped summary, or confirm if you still want to proceed.
- **True full downloads (CSV & JSON)**: Download every matching FDA report without silent cutoffs — with a helpful prompt to add a free FDA API key for faster large downloads, or automatic gentle pacing if you prefer to skip the key.
- **Clean custom query view**: A simple, focused page showing your confirmed question in plain English, the exact FDA link used, a 5-row preview, and one-click CSV / JSON download buttons.

### v0.1.0
- First public release: explore public FDA medication safety reports in plain English, view calm scroll-through visual stories, connect to Antigravity or ChatGPT / Codex in one click, and type `#PVS-Open --help` for guided starter ideas.

</details>

**Ask your AI assistant about FDA medication safety reports — and explore the answer as a calm, visual story.**

Instead of digging through complicated government tables, simply ask a question in plain English and scroll through the answer one clear screen at a time.

<p align="center">
  <img src="docs/demo.gif" alt="PVS-Open visual story demo comparing Lisinopril and Losartan" width="640" />
</p>

<p align="center">
  <strong><a href="https://pvs-open.onrender.com">✦ Try the Live Demo</a></strong>
</p>

---

## Try It Right Now

Want to see how it feels first? Open the **[Live Demo](https://pvs-open.onrender.com)** in your browser and tap any example to scroll through a real FDA report. *(First visit may take ~30 seconds to wake up.)*

---

## Use It With Your Own AI Assistant

To ask your own questions inside **Antigravity** or **ChatGPT / Codex** and keep a personal library of everything you explore:

1. **Download** the latest version from [Releases](https://github.com/seldas/PVS-Open/releases/latest) and unzip the folder.
2. **Open `PVS-Open.exe`** — a welcome page will open in your browser.
   > *Windows tip*: Because this is a new independent project, Windows may show a blue prompt the first time you open it. Click **More info → Run anyway**.
3. **Connect your AI** — click **Antigravity** or **ChatGPT / Codex** on the welcome page, then restart that app.

*(Optional)* If you plan to ask lots of questions every day, click **`⚙ Settings & Library`** in the top-right corner to add a free key from [open.fda.gov](https://open.fda.gov/apis/authentication/).

---

## Questions You Can Ask

Once connected, just ask naturally in chat:

- *"Show me the most reported side effects for **Semaglutide** in 2025."*
- *"Compare **Lisinopril** and **Losartan** for **Angioedema**."*
- *"Compare **Semaglutide** and **Tirzepatide** for **Impaired gastric emptying**."*
- *"Is **Pancreatitis** mentioned on the FDA label for **Semaglutide**?"*
- *"How many days after starting **Semaglutide** is **Pancreatitis** usually reported?"*
- *"Which countries reported the most **Abacavir** events in 2026?"*
- *"Check my saved study again and show what changed."*
- *"`#PVS-Open --help` — see everything PVS-Open can do and get guided suggestions."*

Every answer comes with a link that opens straight to its visual story.

---

## What Makes It Nice to Use

- **One screen, one idea**: No overwhelming spreadsheets — just one clear visual per screen as you scroll.
- **Side-by-side comparisons**: Put two medications next to each other to see how their reports and FDA labels compare.
- **Easy to share**: Click **`Save Snapshot (.html)`** on any report to download a single webpage anyone can open.
- **Revisit anytime**: Your explorations are saved automatically so you can look back or check what changed later.

---

## A Quick Note on Public FDA Reports

PVS-Open looks up publicly available reports that patients, doctors, and pharmacists have sent to the FDA:

- **Not medical advice**: Public reports only show what people chose to report — they **cannot prove** that a medicine caused a side effect, and they **do not tell you** how common a side effect is. Always talk to a healthcare professional about your medications.
- **Public summaries only**: To protect patient privacy, public FDA reports do not include personal doctor notes or full case stories.

---

<details>
<summary><strong>For Developers</strong></summary>

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"

cd frontend
npm install
npm run build
cd ..

.\.venv\Scripts\python.exe scripts\register_mcp.py --client antigravity
.\.venv\Scripts\python.exe -m pvs_open.cli serve
```

Build the Windows package:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1
```

</details>
