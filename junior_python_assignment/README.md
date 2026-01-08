# Junior Python Assignment

This project extracts forum posts from two different forum platforms and converts them into a clean, structured JSON Lines format.

---

# Notes on phpBB live scraping

I first attempted to access the phpBB thread using a standard GET request, but consistently received HTTP 403 responses. I then tried fetching the page using headless Selenium, which resulted in a Cloudflare challenge page (“Just a moment…”) instead of the forum content.

That’s why phpBB parsing is demonstrated using a locally saved HTML file, while keeping the same regex-only parsing logic.

The vBulletin thread does not use this kind of protection and is fetched and parsed live.

## Supported Forums

- **phpBB** – parsed from a locally saved HTML file  
- **vBulletin** – fetched directly from a live forum URL  

---

## Extracted Post Fields

Each extracted post includes:

- **title**
- **text**
- **published** (`YYYY/MM/DD HH:MM`)
- **author**

---

## Output Format

Each output file uses JSON Lines format (.txt), where each line represents a single forum post:

{"title": "...", "text": "...", "published": "YYYY/MM/DD HH:MM", "author": "..."}
