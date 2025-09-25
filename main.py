import io
import os
from datetime import datetime
from typing import Optional, Tuple

import streamlit as st
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseUpload

# ================================
# Page setup
# ================================
st.set_page_config(page_title="อัปโหลดไฟล์ขึ้น Google Drive", page_icon="📤", layout="centered")

st.markdown(
    """
    <style>
    .success-badge {background:#16a34a22;color:#065f46;border:1px solid #16a34a55;padding:.25rem .5rem;border-radius:.5rem;font-size:.8rem}
    .warn-badge {background:#ca8a0422;color:#92400e;border:1px solid #ca8a0455;padding:.25rem .5rem;border-radius:.5rem;font-size:.8rem}
    .err-badge {background:#dc262622;color:#7f1d1d;border:1px solid #dc262655;padding:.25rem .5rem;border-radius:.5rem;font-size:.8rem}
    .muted {color:#6b7280}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("📤 Upload PDF / JPEG / PNG ไปที่ Google Drive Folder")
st.caption("แอปรองรับ Service Account + Google Drive API — แชร์โฟลเดอร์ให้ service account ก่อนใช้งาน")

# ================================
# Secrets & Drive client
# ================================
if "gdrive_service_account" not in st.secrets or "gdrive_folder_id" not in st.secrets:
    st.error("ไม่ได้ตั้งค่า secrets ครบ กรุณาใส่ 'gdrive_service_account' และ 'gdrive_folder_id' ใน Streamlit secrets ก่อน")
    st.stop()

service_info = dict(st.secrets["gdrive_service_account"])  # service account JSON
ROOT_FOLDER_ID = st.secrets["gdrive_folder_id"]
SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive",
]

credentials = service_account.Credentials.from_service_account_info(service_info, scopes=SCOPES)
drive = build("drive", "v3", credentials=credentials)

# ================================
# Sidebar — Options
# ================================
with st.sidebar:
    st.header("⚙️ ตัวเลือกการอัปโหลด")
    make_date_subfolder = st.toggle("แยกโฟลเดอร์ตามวันที่ (YYYY-MM-DD)", value=True, help="สร้าง/ใช้โฟลเดอร์ย่อยชื่อวันที่ภายใต้โฟลเดอร์หลัก")
    name_prefix = st.text_input("เติมคำนำหน้าไฟล์ (optional)", value="", placeholder="เช่น INV_ หรือ ProjectA_")
    rename_if_exists = st.toggle("ถ้าชื่อซ้ำให้เติม timestamp อัตโนมัติ", value=True)
    max_mb = st.number_input("จำกัดขนาดไฟล์สูงสุด (MB)", min_value=1, max_value=2000, value=200, step=10)

    # show secrets summary
    sa_email = service_info.get("client_email", "")
    st.divider()
    st.markdown("**Service account**:")
    st.code(sa_email or "(ไม่พบ client_email ใน secrets)")
    st.markdown("**Root Folder ID**:")
    st.code(ROOT_FOLDER_ID)

# ================================
# Helper functions for Drive
# ================================

def guess_mime(name: str) -> str:
    lower = name.lower()
    if lower.endswith(".pdf"):
        return "application/pdf"
    if lower.endswith(".jpg") or lower.endswith(".jpeg"):
        return "image/jpeg"
    if lower.endswith(".png"):
        return "image/png"
    return "application/octet-stream"


def ensure_subfolder(parent_id: str, folder_name: str) -> str:
    """Return existing subfolder id with given name under parent, or create one."""
    q = (
        f"mimeType='application/vnd.google-apps.folder' and name='{folder_name.replace("'","\\'")}' "
        f"and '{parent_id}' in parents and trashed=false"
    )
    res = drive.files().list(q=q, fields="files(id,name)", pageSize=1).execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]
    # create
    meta = {"name": folder_name, "mimeType": "application/vnd.google-apps.folder", "parents": [parent_id]}
    created = drive.files().create(body=meta, fields="id").execute()
    return created["id"]


def find_same_name(parent_id: str, filename: str) -> Optional[str]:
    q = f"name='{filename.replace("'","\\'")}' and '{parent_id}' in parents and trashed=false"
    res = drive.files().list(q=q, fields="files(id,name)", pageSize=1).execute()
    files = res.get("files", [])
    return files[0]["id"] if files else None


def upload_file(parent_id: str, disp_name: str, buf: io.BytesIO, mime: str) -> Tuple[bool, Optional[dict], Optional[str]]:
    """Upload a single file. Return (ok, file_dict, error_message)."""
    try:
        media = MediaIoBaseUpload(buf, mimetype=mime, resumable=False)
        body = {"name": disp_name, "parents": [parent_id]}
        file = (
            drive.files()
            .create(body=body, media_body=media, fields="id,name,webViewLink,webContentLink")
            .execute()
        )
        return True, file, None
    except HttpError as he:
        return False, None, f"Drive API error: {he}"
    except Exception as e:
        return False, None, str(e)


# ================================
# Uploader UI
# ================================
uploaded = st.file_uploader("ลาก/วาง หรือ เลือกไฟล์ (PDF, JPG, JPEG, PNG)", type=["pdf", "jpg", "jpeg", "png"], accept_multiple_files=True)

if uploaded:
    st.write(f"📦 พบไฟล์จำนวน **{len(uploaded)}**")
    do_upload = st.button("⬆️ อัปโหลดไปยัง Google Drive")
else:
    do_upload = False

results = []

if do_upload:
    # Choose target folder
    target_folder_id = ROOT_FOLDER_ID
    if make_date_subfolder:
        today = datetime.now().strftime("%Y-%m-%d")
        target_folder_id = ensure_subfolder(ROOT_FOLDER_ID, today)

    prog = st.progress(0)
    ok_count = 0

    for idx, uf in enumerate(uploaded, start=1):
        # size check
        if uf.size > max_mb * 1024 * 1024:
            st.markdown(f"<span class='warn-badge'>ข้าม</span> {uf.name} — ไฟล์ใหญ่เกิน {max_mb} MB", unsafe_allow_html=True)
            prog.progress(int(idx / len(uploaded) * 100))
            continue

        # build display name
        disp_name = f"{name_prefix}{uf.name}" if name_prefix else uf.name
        # handle duplicates
        exist_id = find_same_name(target_folder_id, disp_name)
        if exist_id and not rename_if_exists:
            st.markdown(f"<span class='warn-badge'>ข้าม</span> {disp_name} — พบชื่อซ้ำในโฟลเดอร์", unsafe_allow_html=True)
            prog.progress(int(idx / len(uploaded) * 100))
            continue
        if exist_id and rename_if_exists:
            base, ext = os.path.splitext(disp_name)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            disp_name = f"{base}_{stamp}{ext}"

        # upload
        try:
            bio = io.BytesIO(uf.getbuffer())
            ok, file, err = upload_file(target_folder_id, disp_name, bio, guess_mime(uf.name))
            if ok:
                ok_count += 1
                results.append(file)
                st.markdown(
                    f"<span class='success-badge'>อัปโหลดสำเร็จ</span> <b>{file.get('name')}</b>",
                    unsafe_allow_html=True,
                )
                st.write(
                    f"• Drive ID: `{file.get('id')}`  |  "
                    + (f"🔗 [เปิดดู]({file.get('webViewLink')})  " if file.get("webViewLink") else "")
                    + (f"⬇️ [ดาวน์โหลด]({file.get('webContentLink')})" if file.get("webContentLink") else "")
                )
            else:
                st.markdown(f"<span class='err-badge'>ล้มเหลว</span> {disp_name} — {err}", unsafe_allow_html=True)
        except Exception as e:
            st.markdown(f"<span class='err-badge'>ล้มเหลว</span> {disp_name} — {e}", unsafe_allow_html=True)
        finally:
            prog.progress(int(idx / len(uploaded) * 100))

    if ok_count:
        st.success(f"อัปโหลดสำเร็จ {ok_count} ไฟล์")

# ================================
# Optional: Quick list files
# ================================
with st.expander("📁 ดูไฟล์ล่าสุดในโฟลเดอร์เป้าหมาย"):
    try:
        target_id = ROOT_FOLDER_ID
        if make_date_subfolder:
            today = datetime.now().strftime("%Y-%m-%d")
            target_id = ensure_subfolder(ROOT_FOLDER_ID, today)
        q = f"'{target_id}' in parents and trashed=false"
        res = (
            drive.files()
            .list(q=q, fields="files(id,name,modifiedTime,webViewLink)", orderBy="modifiedTime desc", pageSize=20)
            .execute()
        )
        files = res.get("files", [])
        if not files:
            st.info("(ยังไม่มีไฟล์ในโฟลเดอร์นี้)")
        else:
            for f in files:
                ts = f.get("modifiedTime", "")
                name = f.get("name", "")
                view = f.get("webViewLink")
                st.write(f"• **{name}**  —  {ts}  " + (f"| 🔗 [เปิดดู]({view})" if view else ""))
    except Exception as e:
        st.warning(f"ดึงรายการไฟล์ไม่สำเร็จ: {e}")

st.caption("Tip: หากชื่อซ้ำ สามารถเลือกให้ระบบเติม timestamp อัตโนมัติใน Sidebar ได้ • หากใช้โฟลเดอร์ย่อยตามวันที่ ให้แชร์โฟลเดอร์หลักเพียงครั้งเดียว")
