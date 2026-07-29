import io
import os
import re
import glob
import zipfile
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

st.set_page_config(page_title="Certificate Generator", page_icon="🎓", layout="wide")
st.title("🎓 Bulk Certificate Generator v8")
st.caption("Upload participant data and a certificate image, map each field, preview it, then generate all certificates.")


def safe_filename(value: str) -> str:
    value = str(value).strip()
    value = re.sub(r'[\\/:*?"<>|]+', "_", value)
    value = re.sub(r"\s+", "_", value)
    return value[:120] or "certificate"


def load_table(uploaded_file) -> pd.DataFrame:
    """Read participant data from common structured file formats."""
    name = uploaded_file.name.lower()
    raw = uploaded_file.getvalue()
    buffer = io.BytesIO(raw)

    if name.endswith(".csv"):
        return pd.read_csv(buffer, sep=None, engine="python")
    if name.endswith((".tsv", ".tab")):
        return pd.read_csv(buffer, sep="\t")
    if name.endswith(".txt"):
        # Automatically detect comma, tab, semicolon, or pipe-delimited text.
        return pd.read_csv(buffer, sep=None, engine="python")
    if name.endswith((".xlsx", ".xls", ".xlsm", ".ods")):
        return pd.read_excel(buffer)
    if name.endswith(".json"):
        try:
            data = json.loads(raw.decode("utf-8-sig"))
            if isinstance(data, dict):
                # Common JSON structures: {"participants": [...]}, {"data": [...]}, etc.
                for value in data.values():
                    if isinstance(value, list):
                        data = value
                        break
            return pd.json_normalize(data)
        except Exception:
            buffer.seek(0)
            return pd.read_json(buffer)
    if name.endswith(".docx"):
        from docx import Document
        document = Document(buffer)
        if not document.tables:
            raise ValueError("The Word file does not contain a table.")
        table = document.tables[0]
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if len(rows) < 2:
            raise ValueError("The Word table does not contain participant rows.")
        return pd.DataFrame(rows[1:], columns=rows[0])
    if name.endswith(".pdf"):
        import pdfplumber

        frames = []
        canonical_header = None
        with pdfplumber.open(buffer) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                for table in page.extract_tables() or []:
                    if not table or len(table) < 2:
                        continue
                    rows = [[str(value or "").replace("\n", " ").strip() for value in row] for row in table]
                    candidate_header = rows[0]

                    # Repeated headers are common on multi-page participant lists.
                    if canonical_header is None:
                        canonical_header = candidate_header
                    body = rows[1:] if candidate_header == canonical_header else rows

                    width = len(canonical_header)
                    normalised = []
                    for row in body:
                        row = (row + [""] * width)[:width]
                        if any(cell.strip() for cell in row):
                            normalised.append(row)
                    if normalised:
                        frames.append(pd.DataFrame(normalised, columns=canonical_header))

        if not frames:
            raise ValueError(
                "No readable participant table was found in the PDF. Convert the list to Excel for the most reliable result."
            )
        return pd.concat(frames, ignore_index=True)

    raise ValueError(
        "Unsupported participant file. Use Excel, CSV, TSV, TXT, JSON, ODS, DOCX table, or PDF table."
    )


def load_template(uploaded_file) -> Image.Image:
    """Read an image template or render the first page of a PDF template."""
    name = uploaded_file.name.lower()
    raw = uploaded_file.getvalue()
    if name.endswith(".pdf"):
        import fitz
        document = fitz.open(stream=raw, filetype="pdf")
        if document.page_count == 0:
            raise ValueError("The PDF template has no pages.")
        page = document.load_page(0)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.6, 1.6), alpha=False)
        return Image.frombytes("RGB", [pixmap.width, pixmap.height], pixmap.samples)
    try:
        return Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as exc:
        raise ValueError(
            "Unsupported template. Use PNG, JPG, JPEG, WEBP, BMP, TIFF, or a one-page PDF."
        ) from exc


def clean_text_value(
    value: str,
    remove_question_marks: bool = True,
    extract_name_only: bool = False,
) -> str:
    """Clean uploaded text and optionally retain only the name before a phone number."""
    text = "" if value is None else str(value)
    text = text.replace("\u00a0", " ").strip()

    if remove_question_marks:
        text = text.replace("?", "").replace("�", "")

    if extract_name_only:
        # Singapore numbers may appear as 96933439, +65 9693 3439,
        # 65-9693-3439, or with spaces/hyphens. Everything from the first
        # detected phone number onward is removed, including a location suffix.
        phone_pattern = re.compile(
            r"(?:\s|^)(?:(?:\+?65)[\s.-]*)?[689]\d{3}[\s.-]*\d{4}(?:\s|$)",
            flags=re.IGNORECASE,
        )
        match = phone_pattern.search(text)
        if match:
            text = text[: match.start()].strip(" ,;|-/")

    text = re.sub(r"\s+", " ", text).strip()
    return text


def get_font(font_size: int, font_choice: str, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Load a scalable font reliably on local computers and Streamlit Cloud."""
    if font_choice == "Times New Roman":
        filenames = [
            "DejaVuSerif-Bold.ttf" if bold else "DejaVuSerif.ttf",
            "LiberationSerif-Bold.ttf" if bold else "LiberationSerif-Regular.ttf",
            "timesbd.ttf" if bold else "times.ttf",
        ]
    elif font_choice == "Arial":
        filenames = [
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
            "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
            "arialbd.ttf" if bold else "arial.ttf",
        ]
    else:
        filenames = [
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
            "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
        ]

    # Pillow commonly bundles DejaVu fonts and can resolve them by filename.
    for filename in filenames:
        try:
            return ImageFont.truetype(filename, font_size)
        except OSError:
            pass

    # Search common Linux and Windows font locations.
    roots = [
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.fonts"),
        "C:/Windows/Fonts",
    ]
    for root in roots:
        for filename in filenames:
            matches = glob.glob(os.path.join(root, "**", filename), recursive=True)
            if matches:
                try:
                    return ImageFont.truetype(matches[0], font_size)
                except OSError:
                    continue

    # Last scalable fallback shipped with ReportLab on many deployments.
    try:
        import reportlab
        reportlab_fonts = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
        fallback = "VeraBd.ttf" if bold else "Vera.ttf"
        return ImageFont.truetype(os.path.join(reportlab_fonts, fallback), font_size)
    except Exception as exc:
        raise RuntimeError(
            "No scalable font could be loaded. Install DejaVu Sans or Liberation fonts."
        ) from exc


def fit_font(draw, text, preferred_size, max_width, font_choice, bold=False, min_size=18):
    size = preferred_size
    while size >= min_size:
        font = get_font(size, font_choice, bold)
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_width:
            return font
        size -= 2
    return get_font(min_size, font_choice, bold)


def hex_to_rgb(value: str) -> Tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def draw_field(image: Image.Image, text: str, settings: Dict) -> Image.Image:
    if not text or not settings["enabled"]:
        return image

    output = image.copy().convert("RGB")
    draw = ImageDraw.Draw(output)
    x = int(output.width * settings["x"] / 100)
    y = int(output.height * settings["y"] / 100)
    max_width = int(output.width * settings["max_width"] / 100)

    font = fit_font(
        draw,
        text,
        settings["font_size"],
        max_width,
        settings["font"],
        settings["bold"],
    )
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    if settings["cover"]:
        # Cover a fixed band around the placeholder. This does not depend on
        # the generated text size and therefore fully removes {{NAME}}, etc.
        cover_width = int(output.width * settings["cover_width"] / 100)
        cover_height = int(output.height * settings["cover_height"] / 100)
        draw.rectangle(
            (
                x - cover_width // 2,
                y - cover_height // 2,
                x + cover_width // 2,
                y + cover_height // 2,
            ),
            fill=settings["cover_color"],
        )

    draw.text(
        (x, y),
        text,
        font=font,
        fill=settings["color"],
        anchor="mm",
    )
    return output


def render_certificate(
    template: Image.Image,
    row: pd.Series,
    mappings: Dict,
    settings: Dict,
    coordinator_signature: Optional[Image.Image] = None,
    representative_signature: Optional[Image.Image] = None,
    signature_settings: Optional[Dict] = None,
) -> Image.Image:
    result = template.copy().convert("RGB")
    for field_key in ["name", "course", "date", "certificate_number"]:
        column = mappings.get(field_key)
        if column and column != "Do not use":
            value = row.get(column, "")
            if pd.isna(value):
                value = ""
            result = draw_field(result, str(value).strip(), settings[field_key])

    signature_settings = signature_settings or {}
    result = add_signature(
        result, coordinator_signature, signature_settings.get("coordinator", {"enabled": False})
    )
    result = add_signature(
        result, representative_signature, signature_settings.get("representative", {"enabled": False})
    )
    return result


def add_signature(image: Image.Image, signature: Optional[Image.Image], settings: Dict) -> Image.Image:
    """Place a transparent signature image on the certificate."""
    if signature is None or not settings.get("enabled", True):
        return image

    output = image.copy().convert("RGBA")
    sig = signature.copy().convert("RGBA")

    target_width = max(20, int(output.width * settings["width"] / 100))
    ratio = target_width / sig.width
    target_height = max(10, int(sig.height * ratio))
    sig = sig.resize((target_width, target_height), Image.Resampling.LANCZOS)

    if settings.get("opacity", 100) < 100:
        alpha = sig.getchannel("A").point(lambda value: int(value * settings["opacity"] / 100))
        sig.putalpha(alpha)

    center_x = int(output.width * settings["x"] / 100)
    center_y = int(output.height * settings["y"] / 100)
    left = center_x - target_width // 2
    top = center_y - target_height // 2
    output.alpha_composite(sig, (left, top))
    return output.convert("RGB")


def signature_controls(label: str, key: str, defaults: Dict) -> Dict:
    with st.expander(label, expanded=False):
        enabled = st.checkbox("Show signature", value=True, key=f"v4_{key}_enabled")
        c1, c2 = st.columns(2)
        with c1:
            x = st.slider("Horizontal position (%)", 0.0, 100.0, defaults["x"], 0.5, key=f"v4_{key}_x")
            width = st.slider("Signature width (%)", 3.0, 40.0, defaults["width"], 0.5, key=f"v4_{key}_width")
        with c2:
            y = st.slider("Vertical position (%)", 0.0, 100.0, defaults["y"], 0.5, key=f"v4_{key}_y")
            opacity = st.slider("Opacity (%)", 10, 100, defaults.get("opacity", 100), 5, key=f"v4_{key}_opacity")
    return {"enabled": enabled, "x": x, "y": y, "width": width, "opacity": opacity}


def image_to_png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def image_to_jpeg_buffer(image: Image.Image, quality: int = 88) -> io.BytesIO:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=quality, optimize=True)
    buffer.seek(0)
    return buffer


def image_to_pdf_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    width, height = image.size
    pdf = canvas.Canvas(buffer, pagesize=(width, height), pageCompression=1)
    jpeg_buffer = image_to_jpeg_buffer(image)
    pdf.drawImage(ImageReader(jpeg_buffer), 0, 0, width=width, height=height)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def field_controls(label: str, key: str, defaults: Dict) -> Dict:
    with st.expander(label, expanded=(key == "name")):
        enabled = st.checkbox("Show this field", value=defaults["enabled"], key=f"v4_{key}_enabled")
        c1, c2 = st.columns(2)
        with c1:
            x = st.slider("Horizontal position (%)", 0.0, 100.0, defaults["x"], 0.5, key=f"v4_{key}_x")
            font_size = st.slider("Font size", 16, 180, defaults["font_size"], key=f"v4_{key}_size")
            font = st.selectbox("Font", ["Times New Roman", "Arial", "DejaVu Sans"], key=f"v4_{key}_font")
        with c2:
            y = st.slider("Vertical position (%)", 0.0, 100.0, defaults["y"], 0.5, key=f"v4_{key}_y")
            max_width = st.slider("Maximum width (%)", 10.0, 95.0, defaults["max_width"], 1.0, key=f"v4_{key}_width")
            bold = st.checkbox("Bold", value=defaults["bold"], key=f"v4_{key}_bold")

        color_hex = st.color_picker("Text colour", defaults["color"], key=f"v4_{key}_color")
        cover = st.checkbox("Cover placeholder text on template", value=defaults["cover"], key=f"v4_{key}_cover")
        cover_color_hex = st.color_picker("Placeholder cover colour", defaults["cover_color"], key=f"v4_{key}_cover_color")
        p1, p2 = st.columns(2)
        with p1:
            cover_width = st.slider("Placeholder cover width (%)", 5.0, 95.0, defaults["cover_width"], 0.5, key=f"v4_{key}_cover_width")
        with p2:
            cover_height = st.slider("Placeholder cover height (%)", 1.0, 15.0, defaults["cover_height"], 0.25, key=f"v4_{key}_cover_height")

    return {
        "enabled": enabled,
        "x": x,
        "y": y,
        "font_size": font_size,
        "max_width": max_width,
        "font": font,
        "bold": bold,
        "color": hex_to_rgb(color_hex),
        "cover": cover,
        "cover_color": hex_to_rgb(cover_color_hex),
        "cover_width": cover_width,
        "cover_height": cover_height,
    }


with st.sidebar:
    st.header("1. Upload files")
    data_file = st.file_uploader(
        "Participant list",
        help="Supported: XLSX, XLS, XLSM, ODS, CSV, TSV, TXT, JSON, DOCX tables, and PDF tables.",
    )
    template_file = st.file_uploader(
        "Certificate template",
        help="Supported: PNG, JPG, JPEG, WEBP, BMP, TIFF, and the first page of a PDF.",
    )

    st.header("2. Upload signatures")
    st.caption("PNG files with transparent backgrounds work best.")
    coordinator_file = st.file_uploader(
        "Programme Coordinator signature", type=["png", "jpg", "jpeg"], key="coordinator_signature"
    )
    representative_file = st.file_uploader(
        "Organisation Representative signature", type=["png", "jpg", "jpeg"], key="representative_signature"
    )

    st.header("3. Output")
    output_format = st.radio("Certificate format", ["PDF", "PNG"], horizontal=True)
    create_combined_pdf = st.checkbox(
        "Also create one combined PDF",
        value=False,
        help="Turn this on only when needed. A combined PDF uses more memory for large batches.",
    )
    remove_duplicates = st.checkbox("Remove duplicate names", value=False, help="Leave this off to generate one certificate for every valid row, including repeated names.")
    skip_blank_names = st.checkbox("Skip blank names", value=True)
    remove_question_marks = st.checkbox(
        "Remove question marks from names",
        value=True,
        help="Removes both ? and the replacement character � from participant names.",
    )
    extract_name_only = st.checkbox(
        "Keep only the name before a phone number",
        value=True,
        help=(
            "Example: 'Koh Guek Ngoo 96933439 Bukit Batok' becomes "
            "'Koh Guek Ngoo'. Text after the detected phone number is removed."
        ),
    )

if not data_file or not template_file:
    st.info("Upload a participant data file and a certificate image/PDF template to begin.")
    st.stop()

try:
    df = load_table(data_file)
    template = load_template(template_file)
    coordinator_signature = Image.open(coordinator_file).convert("RGBA") if coordinator_file else None
    representative_signature = Image.open(representative_file).convert("RGBA") if representative_file else None
except Exception as exc:
    st.error(f"Could not read the uploaded files: {exc}")
    st.stop()

if df.empty or len(df.columns) == 0:
    st.error("The uploaded participant file is empty.")
    st.stop()

st.subheader("1. Map Excel columns")
columns = ["Do not use"] + list(df.columns)
map_cols = st.columns(4)
with map_cols[0]:
    name_column = st.selectbox("Name column", columns, index=columns.index("Name") if "Name" in columns else 1)
with map_cols[1]:
    course_column = st.selectbox("Course column", columns, index=columns.index("Course") if "Course" in columns else 0)
with map_cols[2]:
    date_column = st.selectbox("Date column", columns, index=columns.index("Date") if "Date" in columns else 0)
with map_cols[3]:
    cert_column = st.selectbox("Certificate number column", columns, index=columns.index("Certificate Number") if "Certificate Number" in columns else 0)

if name_column == "Do not use":
    st.error("Please select a name column.")
    st.stop()

working_df = df.copy()
working_df[name_column] = working_df[name_column].apply(
    lambda value: clean_text_value(
        value,
        remove_question_marks=remove_question_marks,
        extract_name_only=extract_name_only,
    )
)
if skip_blank_names:
    working_df = working_df[~working_df[name_column].isin(["", "nan", "None", "NaT"])]
if remove_duplicates:
    working_df = working_df.drop_duplicates(subset=[name_column])
working_df = working_df.reset_index(drop=True)

if working_df.empty:
    st.warning("No valid participant rows were found.")
    st.stop()

st.dataframe(working_df.head(10), width="stretch", hide_index=True)

cleaning_notes = []
if remove_question_marks:
    cleaning_notes.append("question marks and unreadable replacement characters")
if extract_name_only:
    cleaning_notes.append("phone numbers and all text after them")
if cleaning_notes:
    st.caption("Name cleaning removes " + " and ".join(cleaning_notes) + ".")

st.subheader("2. Position and format each field")
st.caption("The supplied PNG has visible {{NAME}}, {{COURSE}}, and other placeholders. Keep 'Cover placeholder text' enabled to hide them before adding the real values.")

defaults = {
    "name": {"enabled": True, "x": 50.0, "y": 50.5, "font_size": 100, "max_width": 62.0, "bold": True, "color": "#173B57", "cover": True, "cover_color": "#F8F2E7", "cover_width": 62.0, "cover_height": 8.0},
    "course": {"enabled": True, "x": 50.0, "y": 67.5, "font_size": 65, "max_width": 65.0, "bold": True, "color": "#173B57", "cover": True, "cover_color": "#F8F2E7", "cover_width": 65.0, "cover_height": 6.5},
    "date": {"enabled": True, "x": 50.0, "y": 74.2, "font_size": 48, "max_width": 50.0, "bold": False, "color": "#5F6470", "cover": True, "cover_color": "#F8F2E7", "cover_width": 55.0, "cover_height": 5.0},
    "certificate_number": {"enabled": True, "x": 50.0, "y": 93.0, "font_size": 34, "max_width": 45.0, "bold": False, "color": "#5F6470", "cover": True, "cover_color": "#F8F2E7", "cover_width": 50.0, "cover_height": 4.0},
}

settings = {
    "name": field_controls("Participant name", "name", defaults["name"]),
    "course": field_controls("Course", "course", defaults["course"]),
    "date": field_controls("Date", "date", defaults["date"]),
    "certificate_number": field_controls("Certificate number", "certificate_number", defaults["certificate_number"]),
}

st.subheader("3. Position and size signatures")
st.caption("Upload either or both signatures in the sidebar. Transparent PNG signatures provide the cleanest result.")
signature_defaults = {
    "coordinator": {"x": 25.0, "y": 83.0, "width": 16.0, "opacity": 100},
    "representative": {"x": 75.0, "y": 83.0, "width": 16.0, "opacity": 100},
}
signature_settings = {
    "coordinator": signature_controls(
        "Programme Coordinator signature", "coordinator", signature_defaults["coordinator"]
    ),
    "representative": signature_controls(
        "Organisation Representative signature", "representative", signature_defaults["representative"]
    ),
}

mappings = {
    "name": name_column,
    "course": course_column,
    "date": date_column,
    "certificate_number": cert_column,
}

st.subheader("4. Certificate preview")
preview_labels = [f"{i + 1}. {row[name_column]}" for i, row in working_df.iterrows()]
preview_choice = st.selectbox("Preview participant", preview_labels)
preview_index = preview_labels.index(preview_choice)
preview_row = working_df.iloc[preview_index]
preview_image = render_certificate(
    template,
    preview_row,
    mappings,
    settings,
    coordinator_signature,
    representative_signature,
    signature_settings,
)
st.image(preview_image, width="stretch")
st.caption(f"Preview font loaded at approximately {settings['name']['font_size']} px. If the old preview remains, refresh the page once.")

st.caption(f"{len(working_df)} certificate(s) ready — one for every valid row shown in the participant list. Long text will automatically use a smaller font.")

if st.button("Generate certificates", type="primary", width="stretch"):
    progress = st.progress(0)
    status = st.empty()
    zip_buffer = io.BytesIO()
    combined_buffer = io.BytesIO() if create_combined_pdf else None
    combined_canvas = None

    try:
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, (_, row) in enumerate(working_df.iterrows(), start=1):
                person_name = clean_text_value(
                    row[name_column],
                    remove_question_marks=remove_question_marks,
                    extract_name_only=extract_name_only,
                )
                status.text(f"Generating {index} of {len(working_df)}: {person_name}")

                cert = render_certificate(
                    template,
                    row,
                    mappings,
                    settings,
                    coordinator_signature,
                    representative_signature,
                    signature_settings,
                )

                cert_number_value = ""
                if cert_column and cert_column != "Do not use":
                    raw_cert_number = row.get(cert_column, "")
                    if not pd.isna(raw_cert_number):
                        cert_number_value = safe_filename(str(raw_cert_number).strip())

                unique_prefix = f"{index:04d}"
                if cert_number_value:
                    filename = f"{unique_prefix}_Certificate_{safe_filename(person_name)}_{cert_number_value}"
                else:
                    filename = f"{unique_prefix}_Certificate_{safe_filename(person_name)}"

                if output_format == "PNG":
                    archive.writestr(f"{filename}.png", image_to_png_bytes(cert))
                else:
                    archive.writestr(f"{filename}.pdf", image_to_pdf_bytes(cert))

                if create_combined_pdf:
                    width, height = cert.size
                    if combined_canvas is None:
                        combined_canvas = canvas.Canvas(
                            combined_buffer, pagesize=(width, height), pageCompression=1
                        )
                    combined_canvas.setPageSize((width, height))
                    jpeg_buffer = image_to_jpeg_buffer(cert)
                    combined_canvas.drawImage(
                        ImageReader(jpeg_buffer), 0, 0, width=width, height=height
                    )
                    combined_canvas.showPage()

                cert.close()
                progress.progress(index / len(working_df))

        if combined_canvas is not None:
            combined_canvas.save()

        st.session_state["generated_zip"] = zip_buffer.getvalue()
        st.session_state["generated_combined_pdf"] = (
            combined_buffer.getvalue() if combined_buffer is not None else None
        )
        st.session_state["generated_count"] = len(working_df)
        status.empty()
        st.success(f"Generated {len(working_df)} certificate(s).")
    except Exception as exc:
        status.empty()
        st.exception(exc)

if st.session_state.get("generated_zip"):
    st.success(f"{st.session_state.get('generated_count', 0)} certificate(s) are ready to download.")
    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            "Download all certificates as ZIP",
            st.session_state["generated_zip"],
            "generated_certificates.zip",
            "application/zip",
            width="stretch",
        )
    with c2:
        combined_data = st.session_state.get("generated_combined_pdf")
        if combined_data:
            st.download_button(
                "Download combined PDF",
                combined_data,
                "all_certificates.pdf",
                "application/pdf",
                width="stretch",
            )
        else:
            st.caption("Combined PDF was not selected for this batch.")

st.divider()
st.caption("Privacy: files are processed only during the active session. No database is required.")
