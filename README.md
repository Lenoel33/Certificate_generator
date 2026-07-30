# Certificate Generator v10

## How the mapping works

Upload **one participant Excel file** containing all names and a Remark column.

- If Remark contains `Nanyang` (case-insensitive), the participant receives the **Tzu Chi SEEN @ Nanyang** template.
- Every other participant receives the **Bukit Batok** template.

There is no separate participant upload for each centre.

## Template upload

Upload both certificate templates together in the single **Upload both templates together** control. The app suggests their roles from their filenames and lets you correct the assignment before generation.

Recommended filenames:

- `Bukit_Batok_Template.png`
- `Tzu_Chi_SEEN_Nanyang_Template.png`

## Run locally

```bash
python -m pip install -r requirements.txt
python -m streamlit run app.py
```
