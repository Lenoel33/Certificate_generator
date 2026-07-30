# Certificate Generator v12

This version uses one participant file and one certificate template.

## Automatic centre rule
- Remark contains `Nanyang`: `Tzu Chi SEEN @ Nanyang`
- Otherwise: `Tzu Chi SEEN @ Bukit Batok`

The app replaces the centre in two places:
1. The large heading near the top.
2. The sentence inside the certificate: `organised by ...`

Both replacement areas have independent position, font, cover size, and cover colour controls.

Run with:
```bash
pip install -r requirements.txt
streamlit run app.py
```
