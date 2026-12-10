<p align="center">
  <img src="docs/icon.png" width="96" alt="Magic Room icon">
</p>

<h1 align="center">Magic Room</h1>

<p align="center">
  <b>A private digital grimoire for esoteric practitioners.</b><br>
  Spells and rituals, clients and sessions, tarot readings, the lunar calendar and a password‑protected secret room — in one Windows program that works offline.
</p>

<p align="center">
  <a href="../../releases/latest"><b>⬇ Download for Windows</b></a> ·
  <a href="README.ru.md">Русский</a> ·
  <a href="README.uk.md">Українська</a>
</p>

<p align="center">
  <img src="docs/screenshots/en_home.jpg" width="860" alt="Magic Room desktop">
</p>

## What's inside

- **Grimoire.** Spells, rituals, practices and amulets in folders you arrange yourself. Photos of ritual items, tags, and smart search that finds an entry by meaning, not just by exact words.
- **Dictation.** Press «Dictate» and speak — the text is recognised right on your computer (Russian, Ukrainian, English) and the program suggests the right folder.
- **Formatting.** Bold, italic, highlighter, subheadings, lists, decorative dividers and a special framed block for the words of a spell — so a long ritual is easy to read.
- **Import.** Load Word (.docx), PDF, text files, photos and scans. Printed text is recognised from photos offline.
- **Clients.** Client cards with photos, birth data (Sun and Moon signs, lunar day of birth, destiny number, Chinese year), sessions, debts and follow‑ups.
- **Client notes.** After‑session instructions from your own templates — copied for a messenger or saved as PDF/Word with your signature.
- **Tarot journal.** All 78 cards, ready spreads (three cards, Celtic Cross and more), photos of the layout, interpretation and «what came true».
- **Lunar calendar.** Lunar day, phase and Moon sign for your city; the program suggests the best dates for work «on the waxing Moon», «at the full Moon» and so on.
- **Plans & reminders, finances.** Today's and tomorrow's plans and clients on the desktop; income and expenses with totals.
- **Reference.** Candle colours, days of the week, Moon phases, herbs, stones, elements, zodiac — fully editable, add your own sections.
- **Secret room.** A separate place for your most private notes, encrypted with your password (AES‑256). Locks itself when you step away.
- **Three styles, three languages, adjustable text size.** Vintage grimoire, night sky, angelic light; English, Ukrainian, Russian.
- **Backups.** One file to a USB stick — and everything is back on a new computer.

<p align="center">
  <img src="docs/screenshots/en_themes.jpg" width="860" alt="Three styles">
</p>

<table>
<tr><td><img src="docs/screenshots/en_entry.jpg" alt="Entry"></td><td><img src="docs/screenshots/en_editor.jpg" alt="Editor"></td></tr>
<tr><td><img src="docs/screenshots/en_client.jpg" alt="Client"></td><td><img src="docs/screenshots/en_reading.jpg" alt="Tarot reading"></td></tr>
<tr><td><img src="docs/screenshots/en_calendar.jpg" alt="Lunar calendar"></td><td><img src="docs/screenshots/en_reference.jpg" alt="Reference"></td></tr>
</table>

## Install

1. Download **MagicRoom_Setup_x.y.z.exe** from [Releases](../../releases/latest).
2. Run it. Windows may show «Windows protected your PC» because the program is new and not signed — click **More info → Run anyway**.
3. Done: a desktop shortcut appears. Speech and search models are already inside — no extra downloads.

Requirements: Windows 10 or 11 (64‑bit), about 2 GB of free disk space, 8 GB RAM recommended. A microphone for dictation.

## Your data stays yours

- Everything is stored **only on your computer** (`%LOCALAPPDATA%\MagicRoom`). No accounts, no cloud, no tracking.
- Speech, search and text recognition run **offline**. The program goes online only to check whether a new version exists, and if you choose the optional «maximum accuracy» speech model.
- Uninstalling the program does **not** delete your records. Updating keeps them too.

## Updating

When a new version is out, Magic Room tells you at the bottom of the left panel. Download the new installer and run it over the old one.

## License

Free for personal use: you may use, share and modify Magic Room, but **not sell it or use it commercially** — see [LICENSE](LICENSE) (CC BY‑NC 4.0).
Using the program in your own paid practice (keeping records of your clients) is of course fine.

Built with: faster‑whisper (speech), fastembed + multilingual MiniLM (search), RapidOCR / PP‑OCRv5 (text recognition), ephem (astronomy), pywebview, FastAPI, SQLite.

© 2026 Aleksandr Ignatchenko (Iganic)
