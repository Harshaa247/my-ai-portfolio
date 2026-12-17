# AI Coding Bug & Fix

## Bug Found
In `app.py`, `categorize_batch` threw `'str' object has no attribute 'get'` because `call_groq_json` sometimes returned a JSON-formatted string instead of a Python dictionary.

## How I Found It
Running the app with `headlines.csv` caused a runtime error when `data.get("items")` ran on string output.

## Fix Applied
Checked `if isinstance(data, str): data = json.loads(data)` before calling `.get("items")`, and verified the parsed result in Streamlit.