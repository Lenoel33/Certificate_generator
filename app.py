
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

import fitz  # PyMuPDF
import pandas as pd
import streamlit as st


st.set_page_config(
    page_title="Certificate Generator",
    page_icon="🏆",
    layout="wide",
)

st.title("Bulk Certificate Generator")
st.caption(
    "Upload one participant file and one certificate PDF. "
    "The app adds each name and changes only the organiser-line words "
    "'Bukit Batok' to 'Nanyang' when the selected Remark column contains 'Nanyang'."
)


# -------------------------------------------------------------------
# Data helpers
# -------------------------------------------------------------------
def read_participant_file(uploaded_file) -> pd.DataFrame:
    """Read an Excel or delimited participant file."""
    suffix = Path(uploaded_file.name).suffix.lower()
    raw = uploaded_file.getvalue()

    if suffix in {".xlsx", ".xlsm"}:
        return pd.read_excel(io.BytesIO(raw), engine="openpyxl")
    if suffix == ".xls":
        return pd.read_excel(io.BytesIO(raw), engine="xlrd")
    if suffix == ".csv":
        return pd.read_csv(io.BytesIO(raw))
    if suffix in {".tsv", ".tab"}:
        return pd.read_csv(io.BytesIO(raw), sep="\t")

    raise ValueError(
        "Unsupported participant file. Please upload XLSX, XLS, CSV, TSV, or TAB."
    )


def clean_name(value: object) -> str:
    """
    Clean the name without modifying legitimate punctuation such as commas,
    hyphens, apostrophes, or brackets.
    """
    if pd.isna(value):
        return ""

    text = str(value).strip()
    text = text.replace("�", "").replace("?", "")
    text = re.sub(r"\s+", " ", text).strip()

    # If a full participant record was accidentally placed in the Name column,
    # keep only the portion before a Singapore-style phone number.
    phone_match = re.search(
        r"(?:\+?65[\s-]*)?(?:[3689]\d{3}[\s-]?\d{4})",
        text,
    )
    if phone_match:
        text = text[: phone_match.start()].strip()

    return text


def safe_filename(name: str, row_number: int) -> str:
    safe = re.sub(r'[\\/:*?"<>|]+', "", name)
    safe = re.sub(r"\s+", "_", safe).strip("._")
    safe = safe or f"Participant_{row_number:04d}"
    return f"{row_number:04d}_Certificate_{safe}.pdf"


# -------------------------------------------------------------------
# PDF helpers
# -------------------------------------------------------------------
def get_template_font(doc: fitz.Document, page: fitz.Page, wanted_name: str):
    """
    Extract the embedded certificate font when available.
    Returns (font_bytes, original_font_name). Using the embedded font keeps
    the replacement text visually consistent with the original certificate.
    """
    for font_info in page.get_fonts(full=True):
        xref = font_info[0]
        base_name = str(font_info[3])
        if wanted_name.lower() in base_name.lower():
            extracted = doc.extract_font(xref)
            # extract_font returns: base_name, extension, type, font_bytes
            return extracted[3], base_name
    return None, wanted_name


def find_organiser_bukit_batok(page: fitz.Page) -> fitz.Rect | None:
    """
    Find only the words 'Bukit Batok' in this exact organiser line:

        organised by Tzu Chi SEEN @ Bukit Batok

    Other occurrences, including the venue line
    'Bukit Batok St 21 Basketball Court', are never returned or edited.
    """
    organiser_phrase = "organised by Tzu Chi SEEN @ Bukit Batok"

    organiser_lines = page.search_for(organiser_phrase, quads=False)
    if not organiser_lines:
        # Support minor PDF text-spacing differences without broadening the edit.
        text_words = page.get_text("words")
        for word in text_words:
            # This fallback is intentionally not used to edit arbitrary occurrences.
            # The exact organiser phrase must still be present in extracted page text.
            pass

        page_text = " ".join(page.get_text("text").split())
        if organiser_phrase.lower() not in page_text.lower():
            return None

    all_matches = page.search_for("Bukit Batok", quads=False)
    if not all_matches:
        return None

    # Prefer a match located on the organiser line and above the venue line.
    for organiser_rect in organiser_lines:
        for match in all_matches:
            same_line = abs(match.y0 - organiser_rect.y0) <= 2.0
            inside_phrase = (
                match.x0 >= organiser_rect.x0 - 2.0
                and match.x1 <= organiser_rect.x1 + 2.0
            )
            if same_line and inside_phrase:
                return match

    # Safe coordinate fallback for the supplied one-page SBR template:
    # organiser text sits above the venue line. We only accept a match whose
    # surrounding line contains both "organised by" and "Tzu Chi SEEN".
    page_dict = page.get_text("dict")
    organiser_y_ranges = []
    for block in page_dict.get("blocks", []):
        for line in block.get("lines", []):
            line_text = "".join(
                span.get("text", "") for span in line.get("spans", [])
            )
            normalized = " ".join(line_text.split()).lower()
            if (
                "organised by" in normalized
                and "tzu chi seen" in normalized
                and "bukit batok" in normalized
            ):
                bbox = fitz.Rect(line.get("bbox"))
                organiser_y_ranges.append((bbox.y0 - 2.0, bbox.y1 + 2.0))

    for match in all_matches:
        if any(y0 <= match.y0 and match.y1 <= y1 for y0, y1 in organiser_y_ranges):
            return match

    return None


def fit_font_size(
    text: str,
    font: fitz.Font,
    requested_size: float,
    max_width: float,
    minimum_size: float = 12,
) -> float:
    size = float(requested_size)
    while size > minimum_size and font.text_length(text, fontsize=size) > max_width:
        size -= 1
    return size


def generate_certificate_pdf(
    template_bytes: bytes,
    participant_name: str,
    remark: str,
    name_rect: fitz.Rect,
    name_font_size: float,
    name_colour: tuple[float, float, float],
) -> bytes:
    """
    Generate one certificate.

    For Nanyang rows:
      - only the organiser-line suffix 'Bukit Batok' is redacted;
      - 'Nanyang' is inserted in the same place and embedded font.

    The venue line remains exactly unchanged.
    """
    doc = fitz.open(stream=template_bytes, filetype="pdf")
    if doc.page_count < 1:
        doc.close()
        raise ValueError("The certificate template PDF has no pages.")

    page = doc[0]

    # Use a complete built-in font for participant names.
    # Do not reuse the PDF's embedded subset font: subset fonts may not contain
    # all letters and can display missing characters as square boxes.
    certificate_font = fitz.Font("hebo")
    name_fontname = "hebo"

    # Draw the name directly on a centred baseline instead of using a textbox.
    # This prevents the first/last letters or descenders from being clipped.
    max_name_width = max(40, name_rect.width)
    fitted_size = fit_font_size(
        participant_name,
        certificate_font,
        name_font_size,
        max_name_width,
        minimum_size=12,
    )
    text_width = certificate_font.text_length(
        participant_name,
        fontsize=fitted_size,
    )
    name_x = name_rect.x0 + (name_rect.width - text_width) / 2
    # Use the lower edge as the baseline and leave a small safety margin.
    name_baseline_y = name_rect.y1 - 4

    page.insert_text(
        (name_x, name_baseline_y),
        participant_name,
        fontname=name_fontname,
        fontsize=fitted_size,
        color=name_colour,
        overlay=True,
    )

    is_nanyang = "nanyang" in str(remark).lower()

    if is_nanyang:
        target = find_organiser_bukit_batok(page)
        if target is None:
            doc.close()
            raise ValueError(
                "Could not find the organiser-line text "
                "'organised by Tzu Chi SEEN @ Bukit Batok' in the template. "
                "The venue line was intentionally not changed."
            )

        # Read the original organiser-line styling.
        organiser_size = 13.0
        organiser_colour_int = 0x232120
        organiser_font_name = "AvantGardeMdBT"

        text_dict = page.get_text("dict")
        for block in text_dict.get("blocks", []):
            for line in block.get("lines", []):
                line_text = "".join(span.get("text", "") for span in line.get("spans", []))
                if "organised by Tzu Chi SEEN @ Bukit Batok" in line_text:
                    if line.get("spans"):
                        span = line["spans"][0]
                        organiser_size = float(span.get("size", 13.0))
                        organiser_colour_int = int(span.get("color", organiser_colour_int))
                        organiser_font_name = str(span.get("font", organiser_font_name))
                    break

        # Convert PDF integer colour to PyMuPDF RGB floats.
        organiser_colour = (
            ((organiser_colour_int >> 16) & 255) / 255,
            ((organiser_colour_int >> 8) & 255) / 255,
            (organiser_colour_int & 255) / 255,
        )

        # Use a reliable complete built-in font for the replacement word.
        # The embedded PDF font is a subset and may not expose reusable font
        # bytes, which previously caused every Nanyang row to fail.
        replacement_font = fitz.Font("helv")
        replacement_fontname = "helv"

        # SAFETY RULE:
        # target was obtained only from the exact organiser line. Never search,
        # redact, or alter the venue-line occurrence of "Bukit Batok".
        # Redact only the exact two-word organiser suffix, with tiny padding.
        redact_rect = fitz.Rect(
            target.x0 - 0.6,
            target.y0 - 0.2,
            target.x1 + 0.6,
            target.y1 + 0.2,
        )
        page.add_redact_annot(redact_rect, fill=(1, 1, 1))
        page.apply_redactions()

        # Insert only "Nanyang", centred in the original suffix area.
        # It is shorter than "Bukit Batok", so centring preserves the line balance.
        replacement_text = "Nanyang"
        replacement_width = replacement_font.text_length(
            replacement_text,
            fontsize=organiser_size,
        )
        x = target.x0 + (target.width - replacement_width) / 2
        baseline_y = target.y1 - 3.05

        page.insert_text(
            (x, baseline_y),
            replacement_text,
            fontname=replacement_fontname,
            fontsize=organiser_size,
            color=organiser_colour,
            overlay=True,
        )

    output = doc.tobytes(
        garbage=4,
        deflate=True,
        clean=True,
    )
    doc.close()
    return output


def render_preview(pdf_bytes: bytes, zoom: float = 1.35) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page = doc[0]
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    png = pix.tobytes("png")
    doc.close()
    return png


# -------------------------------------------------------------------
# Interface
# -------------------------------------------------------------------
with st.sidebar:
    st.header("1. Upload files")

    participant_file = st.file_uploader(
        "Participant list",
        type=["xlsx", "xls", "xlsm", "csv", "tsv", "tab"],
        help="One file containing both the participant name and Remark columns.",
    )

    template_file = st.file_uploader(
        "Certificate template",
        type=["pdf"],
        help=(
            "Upload the original certificate PDF. "
            "The app will not redesign the template."
        ),
    )

    st.header("2. Name placement")
    st.caption(
        "Defaults are set for the supplied Singapore Book of Records template."
    )

    name_x0 = st.number_input("Name area left (PDF points)", value=145.0, step=1.0)
    name_y0 = st.number_input("Name area top (PDF points)", value=490.0, step=1.0)
    name_x1 = st.number_input("Name area right (PDF points)", value=578.0, step=1.0)
    name_y1 = st.number_input("Name area bottom (PDF points)", value=552.0, step=1.0)
    name_font_size = st.slider("Name font size", 16, 44, 30)
    name_colour_hex = st.color_picker("Name colour", "#232120")

    st.divider()
    st.caption(
        "Privacy: uploaded files are processed in the active Streamlit session. "
        "No participant database is used."
    )


if participant_file is None or template_file is None:
    st.info("Upload one participant file and the original certificate PDF to begin.")
    st.stop()


try:
    data = read_participant_file(participant_file)
except Exception as exc:
    st.error(f"Unable to read the participant file: {exc}")
    st.stop()

if data.empty:
    st.error("The participant file contains no rows.")
    st.stop()

columns = [str(column) for column in data.columns]
data.columns = columns

left, right = st.columns(2)

with left:
    name_default = next(
        (column for column in columns if column.strip().lower() == "name"),
        columns[0],
    )
    name_column = st.selectbox(
        "Name column",
        columns,
        index=columns.index(name_default),
    )

with right:
    remark_default = next(
        (
            column
            for column in columns
            if column.strip().lower() in {"remark", "remarks"}
        ),
        columns[0],
    )
    remark_column = st.selectbox(
        "Remark column",
        columns,
        index=columns.index(remark_default),
    )


working = data.copy()
working["_Certificate Name"] = working[name_column].map(clean_name)
working["_Remark Value"] = working[remark_column].fillna("").astype(str)

# Remove blank rows and obvious report-summary lines accidentally extracted
# from the source PDF/Excel. Legitimate participant names are preserved.
summary_pattern = (
    r"(?i)^\s*(participants? from|total\s*:|final number of participants|"
    r"singapore book of records)"
)
working = working[
    (working["_Certificate Name"].str.len() > 0)
    & (~working["_Certificate Name"].str.contains(summary_pattern, regex=True, na=False))
].reset_index(drop=True)

if working.empty:
    st.error("No valid participant names were found in the selected Name column.")
    st.stop()

working["_Centre Rule"] = working["_Remark Value"].map(
    lambda value: "Nanyang" if "nanyang" in value.lower() else "Bukit Batok"
)

nanyang_count = int((working["_Centre Rule"] == "Nanyang").sum())
bukit_batok_count = int((working["_Centre Rule"] == "Bukit Batok").sum())

metric1, metric2, metric3 = st.columns(3)
metric1.metric("Certificates", len(working))
metric2.metric("Nanyang", nanyang_count)
metric3.metric("Bukit Batok", bukit_batok_count)

st.subheader("Participant preview")
st.dataframe(
    working[["_Certificate Name", remark_column, "_Centre Rule"]].rename(
        columns={
            "_Certificate Name": "Certificate Name",
            "_Centre Rule": "Template Result",
        }
    ),
    width="stretch",
    hide_index=True,
    height=280,
)

preview_index = st.selectbox(
    "Preview participant",
    range(len(working)),
    format_func=lambda index: (
        f"{index + 1}. {working.iloc[index]['_Certificate Name']} "
        f"— {working.iloc[index]['_Centre Rule']}"
    ),
)

hex_colour = name_colour_hex.lstrip("#")
name_colour = tuple(
    int(hex_colour[index : index + 2], 16) / 255
    for index in (0, 2, 4)
)

name_rect = fitz.Rect(name_x0, name_y0, name_x1, name_y1)
if name_rect.is_empty or name_rect.width <= 0 or name_rect.height <= 0:
    st.error("The name placement rectangle is invalid.")
    st.stop()

template_bytes = template_file.getvalue()
preview_row = working.iloc[int(preview_index)]

try:
    preview_pdf = generate_certificate_pdf(
        template_bytes=template_bytes,
        participant_name=preview_row["_Certificate Name"],
        remark=preview_row["_Remark Value"],
        name_rect=name_rect,
        name_font_size=name_font_size,
        name_colour=name_colour,
    )
    st.image(
        render_preview(preview_pdf),
        caption=(
            f"Preview: {preview_row['_Certificate Name']} — "
            f"{preview_row['_Centre Rule']}"
        ),
        width="stretch",
    )
except Exception as exc:
    st.error(f"Unable to create the preview: {exc}")
    st.stop()


st.caption("Names use a complete bold font and automatically shrink to fit without clipping. Summary rows are excluded automatically.")

st.caption(
    "For Nanyang participants, only the organiser-line words 'Bukit Batok' "
    "are replaced. The venue line 'Bukit Batok St 21 Basketball Court' remains unchanged."
)

if st.button(
    f"Generate {len(working)} certificates",
    type="primary",
    width="stretch",
):
    progress = st.progress(0)
    status = st.empty()
    output_buffer = io.BytesIO()
    failures: list[str] = []

    with zipfile.ZipFile(
        output_buffer,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=6,
    ) as archive:
        total = len(working)

        for index, row in working.iterrows():
            row_number = index + 1
            participant_name = row["_Certificate Name"]
            centre_result = row["_Centre Rule"]

            status.write(
                f"Generating {row_number} of {total}: "
                f"{participant_name} ({centre_result})"
            )

            try:
                certificate_pdf = generate_certificate_pdf(
                    template_bytes=template_bytes,
                    participant_name=participant_name,
                    remark=row["_Remark Value"],
                    name_rect=name_rect,
                    name_font_size=name_font_size,
                    name_colour=name_colour,
                )

                archive.writestr(
                    safe_filename(participant_name, row_number),
                    certificate_pdf,
                )
            except Exception as exc:
                failures.append(
                    f"Row {row_number}: {participant_name} — {exc}"
                )

            progress.progress(row_number / total)

        if failures:
            archive.writestr(
                "generation_errors.txt",
                "\n".join(failures),
            )

    st.session_state["certificate_zip"] = output_buffer.getvalue()
    st.session_state["certificate_count"] = len(working) - len(failures)
    st.session_state["certificate_failures"] = failures
    status.empty()
    progress.empty()


if "certificate_zip" in st.session_state:
    generated_count = st.session_state.get("certificate_count", 0)
    failures = st.session_state.get("certificate_failures", [])

    if failures:
        st.warning(
            f"{generated_count} certificates were generated. "
            f"{len(failures)} row(s) could not be generated. "
            "See generation_errors.txt inside the ZIP."
        )
    else:
        st.success(f"All {generated_count} certificates were generated successfully.")

    st.download_button(
        "Download generated certificates ZIP",
        data=st.session_state["certificate_zip"],
        file_name="generated_certificates.zip",
        mime="application/zip",
        width="stretch",
    )
