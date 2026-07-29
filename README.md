# Bulk Certificate Generator v5

A Streamlit website that generates certificates from participant files and image/PDF templates.

## Supported participant files

- Excel: `.xlsx`, `.xls`, `.xlsm`, `.ods`
- Delimited text: `.csv`, `.tsv`, `.tab`, `.txt`
- JSON: `.json`
- Word tables: `.docx`
- PDF tables: `.pdf`

## Supported certificate templates

- Images: `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`, `.tiff`
- PDF: first page of a `.pdf`

PowerPoint, Word certificate layouts, scanned participant lists, and arbitrary unstructured files cannot be interpreted reliably without conversion. Export those templates as PNG or PDF first.

## New in v5

- Removes `?` and `�` from participant names automatically.
- Accepts a wider range of participant-list and template formats.
- Retains independent Programme Coordinator and Organisation Representative signature uploads.

## Run

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```
