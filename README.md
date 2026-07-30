# Precise Certificate Generator

This Streamlit app uses:

- one participant Excel/CSV file;
- one original certificate PDF template;
- one certificate for every valid participant row.

## Exact Nanyang rule

The app reads the selected `Remark` column.

- If the Remark contains `Nanyang`, only the organiser-line words `Bukit Batok`
  are replaced with `Nanyang`.
- Otherwise, the certificate remains `Bukit Batok`.
- The venue line `Bukit Batok St 21 Basketball Court` is never changed.
- The certificate is not redesigned and no extra heading is added.

The participant name is inserted into the blank name area.

## Deploy on Streamlit Cloud

Replace your repository files with:

- `app.py`
- `requirements.txt`
- `README.md`

Then commit to the `main` branch. Streamlit Cloud should redeploy automatically.

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Recommended Excel columns

| Name | Remark |
|---|---|
| Ye Shu Zhen | Nanyang |
| Koh Guek Ngoo | Bukit Batok |

Repeated names are allowed and receive separate numbered PDF files.


## Version 14 name-rendering fix

- Participant names use PyMuPDF's complete built-in bold Helvetica font.
- The app no longer reuses a subset font embedded in the PDF.
- Missing letters will no longer appear as square boxes.
- Names are centred using their measured width.
- Long names automatically reduce in font size.
- Direct baseline rendering prevents the first and last letters from being clipped.


## Version 15 fixes

- Fixes all Nanyang certificate failures caused by an unavailable embedded subset font.
- Uses a reliable built-in font only for the replacement word `Nanyang`.
- Automatically excludes obvious summary rows such as `participants from...` and `Total: ...`.
- Keeps the original venue line unchanged.


## Version 16 exact-edit rule

For a participant whose selected Remark column contains `Nanyang`, the app changes only:

`organised by Tzu Chi SEEN @ Bukit Batok`

to:

`organised by Tzu Chi SEEN @ Nanyang`

The following venue line is never edited:

`on 1 August 2026 at Bukit Batok St 21 Basketball Court`

No other text, image, logo, signature, border, spacing, or layout is changed.
