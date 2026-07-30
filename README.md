# Certificate Generator — Final Version

This Streamlit application generates one certificate for every valid participant row.

## Automatic template rule

- If the selected **Remark / centre** column contains `Nanyang` (case-insensitive), the app uses the **Tzu Chi SEEN @ Nanyang** template.
- Every other row, including blank remarks, uses the **Bukit Batok** template.

## Main features

- Two certificate templates with automatic selection
- Excel, CSV, TSV, TXT, JSON, Word-table, ODS and PDF-table participant input
- One certificate for every valid row, including repeated names
- Automatic removal of `?` and `�` from names
- Optional removal of phone numbers and location text from combined name cells
- Programme Coordinator and Organisation Representative signature uploads
- Live participant preview showing the selected template
- PDF or PNG output in a ZIP file
- Unique numbered filenames to prevent overwriting

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Deploy to Streamlit Cloud

Upload `app.py`, `requirements.txt`, and `README.md` to the repository root. Set `app.py` as the main application file.
