import io
import os
import re
import glob
import json
import zipfile
from typing import Dict, Optional, Tuple

import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

st.set_page_config(page_title="Certificate Generator", page_icon="🎓", layout="wide")
st.title("🎓 Bulk Certificate Generator")
st.caption(
    "Generate one certificate for every valid participant row and automatically use the Nanyang template when the Remark column contains 'Nanyang'."
)


# ----------------------------
# File reading and cleaning
# ----------------------------
def safe_filename(value: str) -> str:
    text = re.sub(r'[\\/:*?"<>|]+', "_", str(value).strip())
    text = re.sub(r"\s+", "_", text)
    return text[:120] or "certificate"


def load_table(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    raw = uploaded_file.getvalue()
    buffer = io.BytesIO(raw)

    if name.endswith(".csv"):
        return pd.read_csv(buffer, sep=None, engine="python")
    if name.endswith((".tsv", ".tab")):
        return pd.read_csv(buffer, sep="\t")
    if name.endswith(".txt"):
        return pd.read_csv(buffer, sep=None, engine="python")
    if name.endswith((".xlsx", ".xls", ".xlsm", ".ods")):
        return pd.read_excel(buffer)
    if name.endswith(".json"):
        data = json.loads(raw.decode("utf-8-sig"))
        if isinstance(data, dict):
            for value in data.values():
                if isinstance(value, list):
                    data = value
                    break
        return pd.json_normalize(data)
    if name.endswith(".docx"):
        from docx import Document

        document = Document(buffer)
        if not document.tables:
            raise ValueError("The Word file does not contain a table.")
        rows = [[cell.text.strip() for cell in row.cells] for row in document.tables[0].rows]
        if len(rows) < 2:
            raise ValueError("The Word table does not contain participant rows.")
        return pd.DataFrame(rows[1:], columns=rows[0])
    if name.endswith(".pdf"):
        import pdfplumber

        frames = []
        canonical_header = None
        with pdfplumber.open(buffer) as pdf:
            for page in pdf.pages:
                for table in page.extract_tables() or []:
                    if not table or len(table) < 2:
                        continue
                    rows = [[str(cell or "").replace("\n", " ").strip() for cell in row] for row in table]
                    candidate_header = rows[0]
                    if canonical_header is None:
                        canonical_header = candidate_header
                    body = rows[1:] if candidate_header == canonical_header else rows
                    width = len(canonical_header)
                    normalised = []
                    for row in body:
                        row = (row + [""] * width)[:width]
                        if any(cell for cell in row):
                            normalised.append(row)
                    if normalised:
                        frames.append(pd.DataFrame(normalised, columns=canonical_header))
        if not frames:
            raise ValueError("No readable table was found in the PDF. Convert it to Excel for best results.")
        return pd.concat(frames, ignore_index=True)

    raise ValueError("Unsupported participant file format.")


def load_template(uploaded_file) -> Image.Image:
    name = uploaded_file.name.lower()
    raw = uploaded_file.getvalue()
    if name.endswith(".pdf"):
        import fitz

        document = fitz.open(stream=raw, filetype="pdf")
        if document.page_count == 0:
            raise ValueError("The PDF template has no pages.")
        page = document.load_page(0)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(1.6, 1.6), alpha=False)
        return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    try:
        return Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as exc:
        raise ValueError("Use PNG, JPG, WEBP, BMP, TIFF, or a one-page PDF template.") from exc


def clean_name(value, remove_question_marks=True, keep_before_phone=True) -> str:
    if value is None or pd.isna(value):
        return ""
    text = str(value).replace("\u00a0", " ").strip()
    if remove_question_marks:
        text = text.replace("?", "").replace("�", "")
    if keep_before_phone:
        phone_pattern = re.compile(
            r"(?:\s|^)(?:(?:\+?65)[\s.-]*)?[689]\d{3}[\s.-]*\d{4}(?:\s|$)",
            flags=re.IGNORECASE,
        )
        match = phone_pattern.search(text)
        if match:
            text = text[: match.start()].strip(" ,;|-/")
    return re.sub(r"\s+", " ", text).strip()


def contains_nanyang(value) -> bool:
    if value is None or pd.isna(value):
        return False
    return "nanyang" in str(value).lower()


# ----------------------------
# Image rendering
# ----------------------------
def get_font(font_size: int, font_choice: str, bold: bool = False):
    if font_choice == "Times New Roman":
        filenames = [
            "DejaVuSerif-Bold.ttf" if bold else "DejaVuSerif.ttf",
            "LiberationSerif-Bold.ttf" if bold else "LiberationSerif-Regular.ttf",
        ]
    else:
        filenames = [
            "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
            "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
        ]

    for filename in filenames:
        try:
            return ImageFont.truetype(filename, font_size)
        except OSError:
            pass

    for root in ["/usr/share/fonts", "/usr/local/share/fonts", "C:/Windows/Fonts"]:
        for filename in filenames:
            matches = glob.glob(os.path.join(root, "**", filename), recursive=True)
            if matches:
                return ImageFont.truetype(matches[0], font_size)

    import reportlab

    fallback = "VeraBd.ttf" if bold else "Vera.ttf"
    return ImageFont.truetype(os.path.join(os.path.dirname(reportlab.__file__), "fonts", fallback), font_size)


def fit_font(draw, text, preferred_size, max_width, font_choice, bold=False, min_size=16):
    size = int(preferred_size)
    while size >= min_size:
        font = get_font(size, font_choice, bold)
        box = draw.textbbox((0, 0), text, font=font)
        if box[2] - box[0] <= max_width:
            return font
        size -= 2
    return get_font(min_size, font_choice, bold)


def hex_to_rgb(value: str) -> Tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def draw_field(image: Image.Image, text: str, settings: Dict) -> Image.Image:
    if not settings["enabled"] or not text:
        return image
    output = image.copy().convert("RGB")
    draw = ImageDraw.Draw(output)
    x = int(output.width * settings["x"] / 100)
    y = int(output.height * settings["y"] / 100)
    max_width = int(output.width * settings["max_width"] / 100)

    if settings["cover"]:
        cover_width = int(output.width * settings["cover_width"] / 100)
        cover_height = int(output.height * settings["cover_height"] / 100)
        draw.rectangle(
            (x - cover_width // 2, y - cover_height // 2, x + cover_width // 2, y + cover_height // 2),
            fill=settings["cover_color"],
        )

    font = fit_font(draw, text, settings["font_size"], max_width, settings["font"], settings["bold"])
    draw.text((x, y), text, font=font, fill=settings["color"], anchor="mm")
    return output


def add_signature(image: Image.Image, signature: Optional[Image.Image], settings: Dict) -> Image.Image:
    if signature is None or not settings.get("enabled", True):
        return image
    output = image.copy().convert("RGBA")
    sig = signature.copy().convert("RGBA")
    target_width = max(20, int(output.width * settings["width"] / 100))
    target_height = max(10, int(sig.height * target_width / sig.width))
    sig = sig.resize((target_width, target_height), Image.Resampling.LANCZOS)
    center_x = int(output.width * settings["x"] / 100)
    center_y = int(output.height * settings["y"] / 100)
    output.alpha_composite(sig, (center_x - target_width // 2, center_y - target_height // 2))
    return output.convert("RGB")


def render_certificate(template, row, mappings, settings, coordinator_signature, representative_signature, signature_settings):
    result = template.copy().convert("RGB")
    for key in ["name", "course", "date", "certificate_number"]:
        column = mappings.get(key)
        if column and column != "Do not use":
            value = row.get(column, "")
            value = "" if pd.isna(value) else str(value).strip()
            result = draw_field(result, value, settings[key])
    result = add_signature(result, coordinator_signature, signature_settings["coordinator"])
    result = add_signature(result, representative_signature, signature_settings["representative"])
    return result


def image_to_pdf_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    width, height = image.size
    pdf = canvas.Canvas(buffer, pagesize=(width, height), pageCompression=1)
    jpeg = io.BytesIO()
    image.convert("RGB").save(jpeg, "JPEG", quality=88, optimize=True)
    jpeg.seek(0)
    pdf.drawImage(ImageReader(jpeg), 0, 0, width=width, height=height)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def image_to_png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def field_controls(label, key, defaults):
    with st.expander(label, expanded=(key == "name")):
        enabled = st.checkbox("Show this field", defaults["enabled"], key=f"{key}_enabled")
        c1, c2 = st.columns(2)
        with c1:
            x = st.slider("Horizontal position (%)", 0.0, 100.0, defaults["x"], 0.5, key=f"{key}_x")
            size = st.slider("Font size", 16, 180, defaults["font_size"], key=f"{key}_size")
            font = st.selectbox("Font", ["Times New Roman", "Arial"], key=f"{key}_font")
        with c2:
            y = st.slider("Vertical position (%)", 0.0, 100.0, defaults["y"], 0.5, key=f"{key}_y")
            max_width = st.slider("Maximum width (%)", 10.0, 95.0, defaults["max_width"], 1.0, key=f"{key}_width")
            bold = st.checkbox("Bold", defaults["bold"], key=f"{key}_bold")
        color = st.color_picker("Text colour", defaults["color"], key=f"{key}_colour")
        cover = st.checkbox("Cover placeholder text", defaults["cover"], key=f"{key}_cover")
        cover_color = st.color_picker("Placeholder cover colour", defaults["cover_color"], key=f"{key}_cover_colour")
        c3, c4 = st.columns(2)
        with c3:
            cover_width = st.slider("Cover width (%)", 5.0, 95.0, defaults["cover_width"], 0.5, key=f"{key}_cover_width")
        with c4:
            cover_height = st.slider("Cover height (%)", 1.0, 15.0, defaults["cover_height"], 0.25, key=f"{key}_cover_height")
    return {
        "enabled": enabled,
        "x": x,
        "y": y,
        "font_size": size,
        "max_width": max_width,
        "font": font,
        "bold": bold,
        "color": hex_to_rgb(color),
        "cover": cover,
        "cover_color": hex_to_rgb(cover_color),
        "cover_width": cover_width,
        "cover_height": cover_height,
    }


def signature_controls(label, key, defaults):
    with st.expander(label):
        enabled = st.checkbox("Show signature", True, key=f"{key}_sig_enabled")
        c1, c2 = st.columns(2)
        with c1:
            x = st.slider("Horizontal position (%)", 0.0, 100.0, defaults["x"], 0.5, key=f"{key}_sig_x")
            width = st.slider("Signature width (%)", 3.0, 40.0, defaults["width"], 0.5, key=f"{key}_sig_width")
        with c2:
            y = st.slider("Vertical position (%)", 0.0, 100.0, defaults["y"], 0.5, key=f"{key}_sig_y")
    return {"enabled": enabled, "x": x, "y": y, "width": width}


# ----------------------------
# Sidebar uploads
# ----------------------------
with st.sidebar:
    st.header("1. Participant data")
    data_file = st.file_uploader("Participant list", type=["xlsx", "xls", "xlsm", "ods", "csv", "tsv", "tab", "txt", "json", "docx", "pdf"])

    st.header("2. Certificate templates")
    template_files = st.file_uploader(
        "Upload both templates together",
        type=["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "pdf"],
        accept_multiple_files=True,
        key="certificate_templates",
        help="Upload the Bukit Batok and Tzu Chi SEEN @ Nanyang templates in this single uploader.",
    )
    st.caption("Use filenames containing 'Nanyang' for the Nanyang template and 'Bukit' or 'Batok' for the default template. You can correct the assignment below when needed.")
    st.info("One participant file is used for everyone: Remark contains 'Nanyang' → Nanyang template; every other row → Bukit Batok template.")

    st.header("3. Signatures")
    coordinator_file = st.file_uploader("Programme Coordinator signature", type=["png", "jpg", "jpeg"])
    representative_file = st.file_uploader("Organisation Representative signature", type=["png", "jpg", "jpeg"])

    st.header("4. Output")
    output_format = st.radio("Certificate format", ["PDF", "PNG"], horizontal=True)
    remove_question_marks = st.checkbox("Remove question marks from names", value=True)
    keep_before_phone = st.checkbox("Keep only name before phone number", value=True)
    skip_blank_names = st.checkbox("Skip blank names", value=True)

if not data_file or not template_files:
    st.info("Upload one participant file and both certificate templates to begin.")
    st.stop()

if len(template_files) != 2:
    st.error(f"Upload exactly two certificate templates in the single template uploader. Currently uploaded: {len(template_files)}.")
    st.stop()

# Automatically suggest template roles from filenames, while allowing correction.
template_names = [f.name for f in template_files]
def find_suggested_index(words, default):
    for i, filename in enumerate(template_names):
        lowered = filename.lower()
        if any(word in lowered for word in words):
            return i
    return default

nanyang_default = find_suggested_index(["nanyang", "seen"], 1)
bukit_default = find_suggested_index(["bukit", "batok", "glow"], 0)
if bukit_default == nanyang_default:
    bukit_default = 1 - nanyang_default

st.subheader("Template assignment")
tc1, tc2 = st.columns(2)
with tc1:
    bukit_name = st.selectbox("Bukit Batok template", template_names, index=bukit_default)
with tc2:
    nanyang_choices = [name for name in template_names if name != bukit_name]
    nanyang_name = st.selectbox("Tzu Chi SEEN @ Nanyang template", nanyang_choices, index=0)

file_by_name = {f.name: f for f in template_files}
bukit_template_file = file_by_name[bukit_name]
nanyang_template_file = file_by_name[nanyang_name]

try:
    df = load_table(data_file)
    bukit_template = load_template(bukit_template_file)
    nanyang_template = load_template(nanyang_template_file)
    coordinator_signature = Image.open(coordinator_file).convert("RGBA") if coordinator_file else None
    representative_signature = Image.open(representative_file).convert("RGBA") if representative_file else None
except Exception as exc:
    st.error(f"Could not read the uploaded files: {exc}")
    st.exception(exc)
    st.stop()

if df.empty:
    st.error("The participant file is empty.")
    st.stop()

# ----------------------------
# Column mapping
# ----------------------------
st.subheader("1. Map columns")
columns = ["Do not use"] + [str(column) for column in df.columns]

def default_index(candidate_names, fallback=0):
    lowered = {str(c).strip().lower(): i for i, c in enumerate(columns)}
    for candidate in candidate_names:
        if candidate.lower() in lowered:
            return lowered[candidate.lower()]
    return fallback

c1, c2, c3 = st.columns(3)
with c1:
    name_column = st.selectbox("Name column", columns, index=default_index(["Name", "Participant Name"], 1))
with c2:
    remark_column = st.selectbox("Remark / centre column", columns, index=default_index(["Remark", "Centre", "Center", "Location"], 0))
with c3:
    course_column = st.selectbox("Course column", columns, index=default_index(["Course", "Programme", "Program"], 0))

c4, c5 = st.columns(2)
with c4:
    date_column = st.selectbox("Date column", columns, index=default_index(["Date"], 0))
with c5:
    cert_column = st.selectbox("Certificate number column", columns, index=default_index(["Certificate Number", "Certificate No", "Cert No"], 0))

if name_column == "Do not use":
    st.error("Select the name column.")
    st.stop()
if remark_column == "Do not use":
    st.error("Select the Remark column so the app can choose the correct template.")
    st.stop()

working_df = df.copy()
working_df[name_column] = working_df[name_column].apply(
    lambda value: clean_name(value, remove_question_marks, keep_before_phone)
)
if skip_blank_names:
    working_df = working_df[~working_df[name_column].astype(str).str.strip().isin(["", "nan", "None", "NaT"])]
working_df = working_df.reset_index(drop=True)
working_df["Template Used"] = working_df[remark_column].apply(
    lambda value: "Tzu Chi SEEN @ Nanyang" if contains_nanyang(value) else "Bukit Batok"
)

nanyang_count = int((working_df["Template Used"] == "Tzu Chi SEEN @ Nanyang").sum())
bukit_count = len(working_df) - nanyang_count
m1, m2, m3 = st.columns(3)
m1.metric("Total certificates", len(working_df))
m2.metric("Nanyang template", nanyang_count)
m3.metric("Bukit Batok template", bukit_count)
st.dataframe(working_df.head(20), width="stretch", hide_index=True)

# ----------------------------
# Layout controls
# ----------------------------
st.subheader("2. Position certificate fields")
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

st.subheader("3. Position signatures")
signature_settings = {
    "coordinator": signature_controls("Programme Coordinator", "coordinator", {"x": 25.0, "y": 83.0, "width": 16.0}),
    "representative": signature_controls("Organisation Representative", "representative", {"x": 75.0, "y": 83.0, "width": 16.0}),
}

mappings = {
    "name": name_column,
    "course": course_column,
    "date": date_column,
    "certificate_number": cert_column,
}

# ----------------------------
# Preview
# ----------------------------
st.subheader("4. Preview")
preview_options = [f"{i + 1}. {row[name_column]} — {row['Template Used']}" for i, row in working_df.iterrows()]
preview_choice = st.selectbox("Preview participant", preview_options)
preview_index = preview_options.index(preview_choice)
preview_row = working_df.iloc[preview_index]
selected_template = nanyang_template if contains_nanyang(preview_row[remark_column]) else bukit_template
preview_image = render_certificate(
    selected_template,
    preview_row,
    mappings,
    settings,
    coordinator_signature,
    representative_signature,
    signature_settings,
)
st.image(preview_image, width="stretch")
st.caption(f"Template selected automatically: {preview_row['Template Used']}")

# ----------------------------
# Generate
# ----------------------------
if st.button("Generate all certificates", type="primary", width="stretch"):
    progress = st.progress(0)
    status = st.empty()
    zip_buffer = io.BytesIO()
    failures = []

    try:
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for index, (_, row) in enumerate(working_df.iterrows(), start=1):
                person_name = str(row[name_column]).strip()
                is_nanyang = contains_nanyang(row[remark_column])
                template = nanyang_template if is_nanyang else bukit_template
                centre_tag = "Nanyang" if is_nanyang else "Bukit_Batok"
                status.text(f"Generating {index} of {len(working_df)}: {person_name}")

                try:
                    certificate = render_certificate(
                        template,
                        row,
                        mappings,
                        settings,
                        coordinator_signature,
                        representative_signature,
                        signature_settings,
                    )
                    cert_number = ""
                    if cert_column != "Do not use":
                        value = row.get(cert_column, "")
                        if not pd.isna(value):
                            cert_number = safe_filename(value)
                    filename = f"{index:04d}_Certificate_{safe_filename(person_name)}_{centre_tag}"
                    if cert_number:
                        filename += f"_{cert_number}"
                    if output_format == "PDF":
                        archive.writestr(filename + ".pdf", image_to_pdf_bytes(certificate))
                    else:
                        archive.writestr(filename + ".png", image_to_png_bytes(certificate))
                    certificate.close()
                except Exception as row_exc:
                    failures.append(f"Row {index}: {person_name} — {row_exc}")

                progress.progress(index / len(working_df))

        st.session_state["generated_zip"] = zip_buffer.getvalue()
        st.session_state["generation_failures"] = failures
        status.success(f"Completed: {len(working_df) - len(failures)} certificate(s) generated.")
    except Exception as exc:
        st.error(f"Generation failed: {exc}")
        st.exception(exc)

if st.session_state.get("generated_zip"):
    st.download_button(
        "Download all certificates as ZIP",
        data=st.session_state["generated_zip"],
        file_name="generated_certificates.zip",
        mime="application/zip",
        width="stretch",
    )
    failures = st.session_state.get("generation_failures", [])
    if failures:
        st.warning(f"{len(failures)} row(s) could not be generated.")
        st.code("\n".join(failures))
