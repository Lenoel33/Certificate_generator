# Certificate Generator v11

A Streamlit app that generates one certificate per participant from one uploaded participant file and one certificate template.

## Automatic centre editing

The app reads the selected Remark / centre column from the same participant file:

- If the remark contains `Nanyang`, the certificate displays `Tzu Chi SEEN @ Nanyang`.
- Otherwise, the certificate displays `Tzu Chi GLOW @ Bukit Batok`.

Only one certificate template is required. The app covers the existing centre text on the template and writes the correct centre for each participant.

## Main features

- One participant Excel/CSV/PDF/Word/JSON upload
- One certificate template upload
- One certificate for every valid participant row
- Automatic centre text based on Remark
- Adjustable centre-text position, size, colour, cover width and cover colour
- Name, course, date and certificate-number mapping
- Programme Coordinator and Organisation Representative signature uploads
- PDF or PNG output
- ZIP download
- Question-mark removal and phone-number trimming

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Streamlit Cloud

Upload `app.py`, `requirements.txt`, and `README.md` to the root of the GitHub repository and set `app.py` as the main file.
