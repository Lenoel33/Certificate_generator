# Bulk Certificate Generator

A Streamlit website that generates certificates from an Excel or CSV participant list.

## Features

- Upload Excel or CSV participant lists
- Upload PNG or JPG certificate templates
- Select the participant-name column
- Adjust name position, font, size, width, and colour
- Preview certificates before generation
- Automatically reduce font size for long names
- Remove duplicate names and skip blanks
- Export individual certificates as PDF or PNG in a ZIP file
- Export all certificates in one combined PDF
- No database required

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## Deploy on Streamlit Community Cloud

1. Create a GitHub repository.
2. Upload `app.py`, `requirements.txt`, and `README.md`.
3. Sign in to Streamlit Community Cloud.
4. Create a new app and select the repository.
5. Set the main file path to `app.py`.
6. Deploy.

## Recommended template

Use a high-resolution PNG or JPG certificate template with an empty area where the participant name should appear.
