import io
import os
import re
import zipfile
from typing import Dict, List, Optional, Tuple

import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

st.set_page_config(page_title="Certificate Generator", page_icon="🎓", layout="wide")
st.title("🎓 Bulk Certificate Generator")
st.caption("Upload participant data and a certificate image, map each field, preview it, then generate all certificates.")


def safe_filename(value: str) -> str:
    value = str(value).strip()
    value = re.sub(r'[\\/:*?"<>|]+', "_", value)
    value = re.sub(r"\s+", "_", value)
    return value[:120] or "certificate"


def load_table(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(uploaded_file)
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(uploaded_file)
    raise ValueError("Please upload a CSV or Excel file.")


def get_font(font_size: int, font_choice: str, bold: bool = False) -> ImageFont.FreeTypeFont:
    if font_choice == "Times New Roman":
        candidates = [
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Bold.ttf" if bold else "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf",
        ]
    elif font_choice == "Arial":
        candidates = [
            "/usr/share/fonts/truetype/msttcorefonts/Arial_Bold.ttf" if bold else "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]

    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, font_size)
    return ImageFont.load_default()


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
        padding_x = int(output.width * settings["cover_pad_x"] / 100)
        padding_y = int(output.height * settings["cover_pad_y"] / 100)
        draw.rectangle(
            (
                x - max(text_width // 2 + padding_x, max_width // 2),
                y - text_height // 2 - padding_y,
                x + max(text_width // 2 + padding_x, max_width // 2),
                y + text_height // 2 + padding_y,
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


def render_certificate(template: Image.Image, row: pd.Series, mappings: Dict, settings: Dict) -> Image.Image:
    result = template.copy().convert("RGB")
    for field_key in ["name", "course", "date", "certificate_number"]:
        column = mappings.get(field_key)
        if column and column != "Do not use":
            value = row.get(column, "")
            if pd.isna(value):
                value = ""
            result = draw_field(result, str(value).strip(), settings[field_key])
    return result


def image_to_png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def image_to_pdf_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    width, height = image.size
    pdf = canvas.Canvas(buffer, pagesize=(width, height))
    img_buffer = io.BytesIO()
    image.save(img_buffer, format="PNG")
    img_buffer.seek(0)
    pdf.drawImage(ImageReader(img_buffer), 0, 0, width=width, height=height)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def build_combined_pdf(images: List[Image.Image]) -> bytes:
    buffer = io.BytesIO()
    if not images:
        return b""
    pdf = canvas.Canvas(buffer, pagesize=images[0].size)
    for image in images:
        width, height = image.size
        pdf.setPageSize((width, height))
        img_buffer = io.BytesIO()
        image.save(img_buffer, format="PNG")
        img_buffer.seek(0)
        pdf.drawImage(ImageReader(img_buffer), 0, 0, width=width, height=height)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def build_zip(records, output_format: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, image in records:
            if output_format == "PNG":
                archive.writestr(f"{filename}.png", image_to_png_bytes(image))
            else:
                archive.writestr(f"{filename}.pdf", image_to_pdf_bytes(image))
    return buffer.getvalue()


def field_controls(label: str, key: str, defaults: Dict) -> Dict:
    with st.expander(label, expanded=(key == "name")):
        enabled = st.checkbox("Show this field", value=defaults["enabled"], key=f"{key}_enabled")
        c1, c2 = st.columns(2)
        with c1:
            x = st.slider("Horizontal position (%)", 0.0, 100.0, defaults["x"], 0.5, key=f"{key}_x")
            font_size = st.slider("Font size", 16, 180, defaults["font_size"], key=f"{key}_size")
            font = st.selectbox("Font", ["Times New Roman", "Arial", "DejaVu Sans"], key=f"{key}_font")
        with c2:
            y = st.slider("Vertical position (%)", 0.0, 100.0, defaults["y"], 0.5, key=f"{key}_y")
            max_width = st.slider("Maximum width (%)", 10.0, 95.0, defaults["max_width"], 1.0, key=f"{key}_width")
            bold = st.checkbox("Bold", value=defaults["bold"], key=f"{key}_bold")

        color_hex = st.color_picker("Text colour", defaults["color"], key=f"{key}_color")
        cover = st.checkbox("Cover placeholder text on template", value=defaults["cover"], key=f"{key}_cover")
        cover_color_hex = st.color_picker("Placeholder cover colour", defaults["cover_color"], key=f"{key}_cover_color")
        p1, p2 = st.columns(2)
        with p1:
            cover_pad_x = st.slider("Cover horizontal padding (%)", 0.0, 5.0, defaults["cover_pad_x"], 0.1, key=f"{key}_padx")
        with p2:
            cover_pad_y = st.slider("Cover vertical padding (%)", 0.0, 5.0, defaults["cover_pad_y"], 0.1, key=f"{key}_pady")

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
        "cover_pad_x": cover_pad_x,
        "cover_pad_y": cover_pad_y,
    }


with st.sidebar:
    st.header("1. Upload files")
    data_file = st.file_uploader("Participant list", type=["xlsx", "xls", "csv"])
    template_file = st.file_uploader("Certificate template", type=["png", "jpg", "jpeg"])

    st.header("2. Output")
    output_format = st.radio("Certificate format", ["PDF", "PNG"], horizontal=True)
    remove_duplicates = st.checkbox("Remove duplicate names", value=True)
    skip_blank_names = st.checkbox("Skip blank names", value=True)

if not data_file or not template_file:
    st.info("Upload both a participant Excel/CSV file and a PNG/JPG certificate template to begin.")
    st.stop()

try:
    df = load_table(data_file)
    template = Image.open(template_file).convert("RGB")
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
working_df[name_column] = working_df[name_column].fillna("").astype(str).str.strip()
if skip_blank_names:
    working_df = working_df[~working_df[name_column].isin(["", "nan", "None", "NaT"])]
if remove_duplicates:
    working_df = working_df.drop_duplicates(subset=[name_column])
working_df = working_df.reset_index(drop=True)

if working_df.empty:
    st.warning("No valid participant rows were found.")
    st.stop()

st.dataframe(working_df.head(10), use_container_width=True, hide_index=True)

st.subheader("2. Position and format each field")
st.caption("The supplied PNG has visible {{NAME}}, {{COURSE}}, and other placeholders. Keep 'Cover placeholder text' enabled to hide them before adding the real values.")

defaults = {
    "name": {"enabled": True, "x": 50.0, "y": 50.5, "font_size": 100, "max_width": 62.0, "bold": True, "color": "#173B57", "cover": True, "cover_color": "#F8F2E7", "cover_pad_x": 1.0, "cover_pad_y": 1.0},
    "course": {"enabled": True, "x": 50.0, "y": 67.5, "font_size": 65, "max_width": 65.0, "bold": True, "color": "#173B57", "cover": True, "cover_color": "#F8F2E7", "cover_pad_x": 1.0, "cover_pad_y": 0.8},
    "date": {"enabled": True, "x": 50.0, "y": 74.2, "font_size": 48, "max_width": 50.0, "bold": False, "color": "#5F6470", "cover": True, "cover_color": "#F8F2E7", "cover_pad_x": 1.0, "cover_pad_y": 0.7},
    "certificate_number": {"enabled": True, "x": 50.0, "y": 93.0, "font_size": 34, "max_width": 45.0, "bold": False, "color": "#5F6470", "cover": True, "cover_color": "#F8F2E7", "cover_pad_x": 1.0, "cover_pad_y": 0.6},
}

settings = {
    "name": field_controls("Participant name", "name", defaults["name"]),
    "course": field_controls("Course", "course", defaults["course"]),
    "date": field_controls("Date", "date", defaults["date"]),
    "certificate_number": field_controls("Certificate number", "certificate_number", defaults["certificate_number"]),
}

mappings = {
    "name": name_column,
    "course": course_column,
    "date": date_column,
    "certificate_number": cert_column,
}

st.subheader("3. Certificate preview")
preview_labels = [f"{i + 1}. {row[name_column]}" for i, row in working_df.iterrows()]
preview_choice = st.selectbox("Preview participant", preview_labels)
preview_index = preview_labels.index(preview_choice)
preview_row = working_df.iloc[preview_index]
preview_image = render_certificate(template, preview_row, mappings, settings)
st.image(preview_image, use_container_width=True)

st.caption(f"{len(working_df)} certificate(s) ready. Long text will automatically use a smaller font.")

if st.button("Generate certificates", type="primary", use_container_width=True):
    progress = st.progress(0)
    records = []
    images = []

    for index, (_, row) in enumerate(working_df.iterrows(), start=1):
        cert = render_certificate(template, row, mappings, settings)
        person_name = str(row[name_column]).strip()
        filename = f"Certificate_{safe_filename(person_name)}"
        records.append((filename, cert))
        images.append(cert)
        progress.progress(index / len(working_df))

    zip_bytes = build_zip(records, output_format)
    combined_pdf = build_combined_pdf(images)

    st.success(f"Generated {len(records)} certificate(s).")
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("Download all as ZIP", zip_bytes, "generated_certificates.zip", "application/zip", use_container_width=True)
    with c2:
        st.download_button("Download combined PDF", combined_pdf, "all_certificates.pdf", "application/pdf", use_container_width=True)

st.divider()
st.caption("Privacy: files are processed only during the active session. No database is required.")
