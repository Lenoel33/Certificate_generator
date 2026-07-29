# Bulk Certificate Generator v7

This Streamlit app generates one certificate for every valid participant row.

## Key behaviour

- Duplicate removal is OFF by default.
- Repeated names still receive separate certificates.
- Every generated filename begins with a unique row number, preventing files with the same name from overwriting one another.
- Blank names can be skipped.
- Phone numbers, locations after phone numbers, question marks, and unreadable replacement characters can be removed from names.
- Supports individual PDF/PNG files in a ZIP and a combined PDF.
- Supports Programme Coordinator and Organisation Representative signature uploads.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```
