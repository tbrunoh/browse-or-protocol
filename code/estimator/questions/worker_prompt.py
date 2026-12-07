"""Prompt text and format handling copied unchanged from The Reading Bill's Layer C worker, plus a line for visible text."""
import re
SYSTEM = ("You are an assistant reading a single web page on a user's behalf. Use only the page content provided. "
          "Do not guess. Reply with a JSON object only.")
DESC = {"served_html": "the HTML the server sent", "rendered_html": "the HTML after scripts ran in a browser",
        "aria": "the browser accessibility tree (ARIA snapshot)", "md_markitdown": "a Markdown conversion (MarkItDown)",
        "md_trafilatura": "a main-content Markdown extraction (Trafilatura)",
        "visible_text": "the visible text of the page"}
Q = {"price": "What is the price of the main product or service offered on this page? Give the amount and currency as shown.",
     "phone": "What telephone number does this business or organisation list on this page? Give the number as shown.",
     "date": "On what date was this article published? Give the date in YYYY-MM-DD format."}
LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>.*?</script>", re.I | re.S)
META_IP = re.compile(r"<meta[^>]*\bitemprop=[^>]*>", re.I)

def strip(fmt, text):
    text = text or ""
    if fmt.endswith("html"):
        text = META_IP.sub("", LD.sub("", text))
    return text

