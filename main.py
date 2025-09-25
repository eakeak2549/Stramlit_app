# Streamlit app: Upload and preview PDF / JPG / PNG files
# ------------------------------------------------------
# Quick start:
#   1) pip install streamlit pillow
#   2) streamlit run streamlit_file_uploader_app.py

from __future__ import annotations
import base64
from io import BytesIO
from pathlib import Path
from typing import List

import streamlit as st
from PIL import Image

st.set_page_config(page_title="Upload PDF/JPG", page_icon="📄", layout="centered")
st.title("📤 Upload & Preview: PDF / Images")
st.caption("Drag & drop files below. Supported: .pdf, .jpg, .jpeg, .png")

# ====== Sidebar options ======
st.sidebar.header("Options")
max_mb = st.sidebar.slider("Max file size (MB)", 1, 100, 25)
save_dir = Path(st.sidebar.text_input("Save to folder", value="uploads"))
auto_preview_pdf = st.sidebar.toggle("Auto-embed PDF preview", value=True)
auto_preview_img = st.sidebar.toggle("Auto-show image preview", value=True)

# ====== File uploader ======
uploaded_files = st.file_uploader(
    "Upload files",
    type=["pdf", "jpg", "jpeg", "png"],
    accept_multiple_files=True,
    help="You can upload multiple files at once",
)

if not uploaded_files:
    st.info("No files yet — add PDF or images to begin.")
    st.stop()

# ====== Helpers ======

def readable_size(num_bytes: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if num_bytes < 1024.0:
            return f"{num_bytes:3.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


def embed_pdf(bytes_data: bytes, height: int = 800):
    """Render a PDF in-place using a base64 iframe."""
    b64 = base64.b64encode(bytes_data).decode("utf-8")
    html = f'''
        <iframe
            src="data:application/pdf;base64,{b64}#toolbar=1&navpanes=0"
            width="100%" height="{height}"
            style="border:1px solid #e5e7eb; border-radius:0.75rem;"
        ></iframe>
    '''
    st.components.v1.html(html, height=height)


# ====== Validate, preview, and (optionally) save ======

too_big: List[str] = []
preview_count = 0

for up in uploaded_files:
    file_name = up.name
    file_bytes = up.getvalue()
    size_ok = len(file_bytes) <= max_mb * 1024 * 1024

    with st.container(border=True):
        st.write(f"**{file_name}**  ")
        cols = st.columns([2, 1, 1])
        with cols[0]:
            st.write(
                f"Type: `{up.type or 'unknown'}`  ·  Size: {readable_size(len(file_bytes))}"
            )
        with cols[1]:
            st.download_button(
                "Download", data=file_bytes, file_name=file_name, mime=up.type or "application/octet-stream",
                help="Download the raw uploaded file"
            )
        with cols[2]:
            if st.button("Save to folder", key=f"save-{file_name}"):
                save_dir.mkdir(parents=True, exist_ok=True)
                (save_dir / file_name).write_bytes(file_bytes)
                st.success(f"Saved to `{save_dir / file_name}`")

        if not size_ok:
            too_big.append(file_name)
            st.error(f"❌ File exceeds the configured size limit of {max_mb} MB.")
            continue

        # Preview logic
        suffix = Path(file_name).suffix.lower()
        if suffix in {".jpg", ".jpeg", ".png"}:
            if auto_preview_img:
                try:
                    img = Image.open(BytesIO(file_bytes))
                    st.image(img, caption=file_name, use_container_width=True)
                    preview_count += 1
                except Exception as e:
                    st.warning(f"Couldn't render image: {e}")
        elif suffix == ".pdf":
            if auto_preview_pdf:
                try:
                    embed_pdf(file_bytes)
                    preview_count += 1
                except Exception as e:
                    st.warning(f"Couldn't embed PDF: {e}")
            else:
                st.info("PDF preview disabled — enable it in the sidebar to embed here.")
        else:
            st.write("Unsupported file type for preview.")

# ====== Summary ======
with st.expander("Upload summary"):
    st.write(f"Previewed: **{preview_count}** file(s)")
    if too_big:
        st.warning("Skipped for size limit: " + ", ".join(too_big))

st.success("All done! Adjust options in the sidebar any time.")
