import io
import os
import re
import zipfile
from typing import List, Tuple

import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


st.set_page_config(page_title="Certificate Generator", page_icon="🎓", layout="wide")

st.title("🎓 Bulk Certificate Generator")
st.caption("Upload a participant list and a certificate template, preview the layout, then generate all certificates.")


def safe_filename(value: str) -> str:
    value = str(value).strip()
    value = re.sub(r"[\\/:*?\"<>|]+", "_", value)
    value = re.sub(r"\s+", "_", value)
    return value[:120] or "certificate"


def load_table(uploaded_file) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    if name.endswith(".csv"):
        return pd.read_csv(uploaded_file)
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(uploaded_file)
    raise ValueError("Please upload a CSV or Excel file.")


def get_font(font_size: int, font_choice: str) -> ImageFont.FreeTypeFont:
    candidates = []
    if font_choice == "Times New Roman":
        candidates = [
            "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/times.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf",
        ]
    elif font_choice == "Arial":
        candidates = [
            "/usr/share/fonts/truetype/msttcorefonts/Arial.ttf",
            "/usr/share/fonts/truetype/msttcorefonts/arial.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ]

    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, font_size)
    return ImageFont.load_default()


def fit_font(draw: ImageDraw.ImageDraw, text: str, preferred_size: int, max_width: int, font_choice: str, min_size: int = 18):
    size = preferred_size
    while size >= min_size:
        font = get_font(size, font_choice)
        bbox = draw.textbbox((0, 0), text, font=font)
        width = bbox[2] - bbox[0]
        if width <= max_width:
            return font, size
        size -= 2
    return get_font(min_size, font_choice), min_size


def draw_centered_text(
    image: Image.Image,
    text: str,
    x_pct: float,
    y_pct: float,
    font_size: int,
    max_width_pct: float,
    font_choice: str,
    color: Tuple[int, int, int],
) -> Image.Image:
    output = image.copy().convert("RGB")
    draw = ImageDraw.Draw(output)
    x = int(output.width * x_pct / 100)
    y = int(output.height * y_pct / 100)
    max_width = int(output.width * max_width_pct / 100)

    font, _ = fit_font(draw, text, font_size, max_width, font_choice)
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    draw.text((x - text_width / 2, y - text_height / 2), text, font=font, fill=color)
    return output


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
    first_w, first_h = images[0].size
    pdf = canvas.Canvas(buffer, pagesize=(first_w, first_h))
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


with st.sidebar:
    st.header("1. Upload files")
    data_file = st.file_uploader("Participant list", type=["xlsx", "xls", "csv"])
    template_file = st.file_uploader("Certificate template", type=["png", "jpg", "jpeg"])

    st.header("2. Text settings")
    font_choice = st.selectbox("Font", ["Times New Roman", "Arial", "DejaVu Sans"])
    font_size = st.slider("Preferred font size", 18, 160, 72)
    x_pct = st.slider("Horizontal position (%)", 0.0, 100.0, 50.0, 0.5)
    y_pct = st.slider("Vertical position (%)", 0.0, 100.0, 52.0, 0.5)
    max_width_pct = st.slider("Maximum name width (%)", 20.0, 95.0, 70.0, 1.0)
    text_color = st.color_picker("Text colour", "#1F1F1F")

    st.header("3. Output")
    output_format = st.radio("Certificate format", ["PDF", "PNG"], horizontal=True)
    remove_duplicates = st.checkbox("Remove duplicate names", value=True)
    skip_blank_names = st.checkbox("Skip blank names", value=True)

if not data_file or not template_file:
    st.info("Upload both a participant Excel/CSV file and a PNG/JPG certificate template to begin.")
    st.stop()

try:
    df = load_table(data_file)
except Exception as exc:
    st.error(f"Could not read the participant file: {exc}")
    st.stop()

try:
    template = Image.open(template_file).convert("RGB")
except Exception as exc:
    st.error(f"Could not read the certificate template: {exc}")
    st.stop()

if df.empty or len(df.columns) == 0:
    st.error("The uploaded participant file is empty.")
    st.stop()

st.subheader("Participant data")
col_a, col_b = st.columns([1, 2])
with col_a:
    name_column = st.selectbox("Select the column containing participant names", list(df.columns))
with col_b:
    st.dataframe(df.head(10), use_container_width=True, hide_index=True)

names = df[name_column].astype(str).str.strip()
if skip_blank_names:
    names = names[~names.isin(["", "nan", "None", "NaT"])]
if remove_duplicates:
    names = names.drop_duplicates()

names = names.tolist()
if not names:
    st.warning("No valid participant names were found in the selected column.")
    st.stop()

hex_color = text_color.lstrip("#")
rgb_color = tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))

st.subheader("Certificate preview")
preview_name = st.selectbox("Preview participant", names, index=0)
preview_image = draw_centered_text(
    template,
    preview_name,
    x_pct,
    y_pct,
    font_size,
    max_width_pct,
    font_choice,
    rgb_color,
)
st.image(preview_image, use_container_width=True)

st.caption(f"{len(names)} certificate(s) ready to generate. Long names will automatically use a smaller font size.")

if st.button("Generate certificates", type="primary", use_container_width=True):
    progress = st.progress(0)
    records = []
    images = []

    for index, person_name in enumerate(names, start=1):
        cert = draw_centered_text(
            template,
            person_name,
            x_pct,
            y_pct,
            font_size,
            max_width_pct,
            font_choice,
            rgb_color,
        )
        filename = f"Certificate_{safe_filename(person_name)}"
        records.append((filename, cert))
        images.append(cert)
        progress.progress(index / len(names))

    zip_bytes = build_zip(records, output_format)
    combined_pdf = build_combined_pdf(images)

    st.success(f"Generated {len(records)} certificate(s).")
    download_col1, download_col2 = st.columns(2)
    with download_col1:
        st.download_button(
            "Download all certificates as ZIP",
            data=zip_bytes,
            file_name="generated_certificates.zip",
            mime="application/zip",
            use_container_width=True,
        )
    with download_col2:
        st.download_button(
            "Download one combined PDF",
            data=combined_pdf,
            file_name="all_certificates.pdf",
            mime="application/pdf",
            use_container_width=True,
        )

st.divider()
st.caption("Privacy: uploaded files are processed in the active session only. This app does not require a database.")
