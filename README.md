# PVS-Open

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

To ask your own questions inside **Claude**, **Antigravity**, or **Cursor** and keep a personal library of everything you explore:

1. **Download** the latest version from [Releases](https://github.com/seldas/PVS-Open/releases/latest) and unzip the folder.
2. **Open `PVS-Open.exe`** — a welcome page will open in your browser.
   > *Windows tip*: Because this is a new independent project, Windows may show a blue prompt the first time you open it. Click **More info → Run anyway**.
3. **Connect your AI** — click **Claude**, **Antigravity**, or **Cursor** on the welcome page, then restart that app.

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
- **Looking for professional safety review tools?** See [**PVS**](https://github.com/seldas/PVS).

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
