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
