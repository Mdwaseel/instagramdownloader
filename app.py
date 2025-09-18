import os
import io
import json
import shutil
import tempfile
from pathlib import Path
from datetime import datetime
import streamlit as st
import yt_dlp

# ---------- Page setup ----------
st.set_page_config(
    page_title="Instagram Downloader",
    page_icon="🎬", 
    layout="centered",
    initial_sidebar_state="collapsed"
)

# Custom CSS for styling
st.markdown("""
<style>
    .main-header {
        font-size: 3rem;
        color: #8a3ab9;
        text-align: center;
        margin-bottom: 0.5rem;
    }
    .sub-header {
        color: #4c68d7;
        font-weight: 600;
    }
    .success-box {
        background-color: #e6f7ee;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #00c853;
        margin: 1rem 0;
    }
    .info-box {
        background-color: #e8f4fd;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #2196f3;
        margin: 1rem 0;
    }
    .warning-box {
        background-color: #fff8e1;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #ffc107;
        margin: 1rem 0;
    }
    .error-box {
        background-color: #ffebee;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #f44336;
        margin: 1rem 0;
    }
    .stButton button {
        width: 100%;
        transition: all 0.3s ease;
    }
    .stButton button:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 8px rgba(0,0,0,0.1);
    }
    .download-btn {
        background-color: #8a3ab9 !important;
        color: white !important;
    }
    .analyze-btn {
        background-color: #4c68d7 !important;
        color: white !important;
    }
    .clear-btn {
        background-color: #cd486b !important;
        color: white !important;
    }
    .progress-bar {
        height: 8px;
        border-radius: 4px;
    }
    .file-card {
        background-color: #f8f9fa;
        border-radius: 0.5rem;
        padding: 1rem;
        margin: 1rem 0;
        color:black;
        border-left: 4px solid #8a3ab9;
    }
    @media (max-width: 768px) {
        .main-header {
            font-size: 2rem;
        }
        .col-action-buttons {
            flex-direction: column;
        }
    }
</style>
""", unsafe_allow_html=True)

# ---------- Session state ----------
if "logs" not in st.session_state:
    st.session_state.logs = []
if "info" not in st.session_state:
    st.session_state.info = None
if "outfile" not in st.session_state:
    st.session_state.outfile = None
if "downloaded" not in st.session_state:
    st.session_state.downloaded = False

# ---------- Helpers ----------
def append_log(line: str):
    st.session_state.logs.append(str(line))

class StreamlitLogger:
    def debug(self, msg):
        msg = str(msg)
        if not msg.startswith("[debug]"):
            append_log(msg)
    def warning(self, msg):
        append_log(f"⚠️ {msg}")
    def error(self, msg):
        append_log(f"❌ {msg}")

def human_size(num):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num < 1024.0:
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"

def build_ydl_opts(format_sel, template, write_thumb):
    # fmt_map without audio-only or any post-processor that needs FFmpeg
    fmt_map = {
        "Best (auto)": "best",
        "MP4 (no-merge preferred)": "best[ext=mp4]/best",
    }
    fmt = fmt_map[format_sel]
    
    # Create a temporary directory for downloads
    temp_dir = tempfile.mkdtemp()
    
    opts = {
        "quiet": True,
        "no_warnings": True,
        "outtmpl": os.path.join(temp_dir, template),
        "format": fmt,
        "logger": StreamlitLogger(),
        "noprogress": True,
        "progress_hooks": [],
        "postprocessors": [],  # <-- empty, no FFmpeg
    }
    if write_thumb:
        opts["writethumbnail"] = True
    return opts, temp_dir

def analyze_url(url, opts):
    with yt_dlp.YoutubeDL(opts) as ydl:
        return ydl.extract_info(url, download=False)

def run_download(url, opts, progress_placeholder, temp_dir):
    prog_bar = progress_placeholder.progress(0, text="Starting…")
    latest_filename = {"name": None}

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            pct = (done / total) if total else 0
            spd = d.get("speed")
            eta = d.get("eta")
            name = d.get("filename")
            if name:
                latest_filename["name"] = name
            bits = []
            if total:
                bits.append(f"{human_size(done)} / {human_size(total)}")
            if spd:
                bits.append(f"@ {human_size(spd)}/s")
            if eta:
                bits.append(f"ETA {eta}s")
            prog_bar.progress(min(1.0, pct),
                              text="Downloading… " + (" | ".join(bits) if bits else ""))
        elif d["status"] == "finished":
            prog_bar.progress(1.0, text="Processing…")

    opts["progress_hooks"] = [hook]
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([url])

    # Find the downloaded file
    out = latest_filename["name"]
    if out and os.path.exists(out):
        return out, temp_dir
    
    # If we can't find the specific file, look for the newest file in the temp directory
    candidates = list(Path(temp_dir).glob("*"))
    if candidates:
        newest_file = max(candidates, key=lambda p: p.stat().st_mtime)
        return str(newest_file), temp_dir
    
    return None, temp_dir

# ---------- Header ----------
st.markdown('<h1 class="main-header">🎬 Instagram Downloader</h1>', unsafe_allow_html=True)
st.caption("Paste a public Reel/Post URL. Download responsibly.")

# ---------- Main UI ----------
url = st.text_input(
    "Instagram URL",
    placeholder="https://www.instagram.com/reel/... or /p/...",
    label_visibility="visible"
)

# Format selection
format_sel = st.selectbox(
    "Format Preference",
    ["MP4 (no-merge preferred)", "Best (auto)"],
    index=0,
    help="Choose MP4 to avoid separate audio/video streams.",
)

# Action buttons
cols = st.columns([1, 1])
with cols[0]:
    analyze_clicked = st.button("🔎 Analyze", key="analyze", use_container_width=True)
with cols[1]:
    download_clicked = st.button("⬇️ Download", key="download", use_container_width=True)

# Progress and log areas
progress_placeholder = st.empty()
log_box = st.expander("📋 Activity Logs", expanded=False)

# Handle actions
if analyze_clicked:
    st.session_state.logs = []
    st.session_state.info = None
    st.session_state.downloaded = False
    if not url.strip():
        st.markdown('<div class="error-box">Please paste an Instagram URL.</div>', unsafe_allow_html=True)
    else:
        with st.spinner("Analyzing URL..."):
            try:
                opts, temp_dir = build_ydl_opts(format_sel, "%(title)s [%(id)s].%(ext)s", False)
                info = analyze_url(url.strip(), opts)
                st.session_state.info = info
                st.markdown('<div class="success-box">Analysis complete. Ready to download.</div>', unsafe_allow_html=True)
                # Clean up temp directory
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception as e:
                st.markdown(f'<div class="error-box">Analyze failed: {e}</div>', unsafe_allow_html=True)
                append_log(f"Analyze error: {e}")
                # Clean up temp directory even if there's an error
                shutil.rmtree(temp_dir, ignore_errors=True)

if download_clicked:
    st.session_state.logs = []
    st.session_state.outfile = None
    st.session_state.downloaded = False
    if not url.strip():
        st.markdown('<div class="error-box">Please paste an Instagram URL.</div>', unsafe_allow_html=True)
    else:
        try:
            opts, temp_dir = build_ydl_opts(format_sel, "%(title)s [%(id)s].%(ext)s", False)
            
            # Show download status
            with st.status("Downloading media...", expanded=True) as status:
                st.write("Connecting to Instagram...")
                out, temp_dir = run_download(url.strip(), opts, progress_placeholder, temp_dir)
                
                if out and os.path.exists(out):
                    file_size = os.path.getsize(out)
                    st.write(f"Download complete! File size: {human_size(file_size)}")
                    status.update(label="Download complete! ✅", state="complete")
                    append_log(f"Saved: {out}")
                    st.session_state.downloaded = True
                    st.session_state.outfile = out
                    st.session_state.temp_dir = temp_dir
                else:
                    status.update(label="Couldn't locate the output file. ❌", state="error")
                    st.error("Download may have failed. Check logs for details.")
                    # Clean up temp directory
                    shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception as e:
            st.markdown(f'<div class="error-box">Download failed: {e}</div>', unsafe_allow_html=True)
            append_log(f"Download error: {e}")
            # Clean up temp directory even if there's an error
            if 'temp_dir' in locals():
                shutil.rmtree(temp_dir, ignore_errors=True)

# ---------- Show analysis ----------
if st.session_state.info:
    info = st.session_state.info
    st.markdown("---")
    st.markdown('<p class="sub-header">📄 MEDIA INFORMATION</p>', unsafe_allow_html=True)
    
    col1, col2 = st.columns([2, 1])
    
    with col1:
        title = info.get("title") or "Untitled"
        uploader = info.get("uploader") or info.get("channel") or "Unknown"
        dur = info.get("duration")
        
        st.markdown(f"**Title:** {title}")
        st.markdown(f"**Uploader:** {uploader}")
        if dur:
            st.markdown(f"**Duration:** {dur} seconds")
            
        # Show formats available
        if "formats" in info:
            st.markdown("**Available formats:**")
            formats = list(set([f.get('ext', 'unknown') for f in info["formats"]]))
            st.markdown(f"`{'`, `'.join(formats)}`")
    
    with col2:
        thumb = info.get("thumbnail")
        if thumb:
            st.image(thumb, caption="Thumbnail", use_container_width=True)

# ---------- Show result / download button ----------
if st.session_state.outfile and os.path.exists(st.session_state.outfile):
    out = st.session_state.outfile
    st.markdown("---")
    st.markdown('<p class="sub-header">✅ DOWNLOAD COMPLETE</p>', unsafe_allow_html=True)
    
    # File info card
    file_size = os.path.getsize(out)
    mod_time = datetime.fromtimestamp(os.path.getmtime(out))
    
    st.markdown(f'<div class="file-card">'
                f'<b>File:</b> {Path(out).name}<br>'
                f'<b>Size:</b> {human_size(file_size)}<br>'
                f'<b>Downloaded:</b> {mod_time.strftime("%Y-%m-%d %H:%M:%S")}'
                f'</div>', unsafe_allow_html=True)
    
    # Preview based on file type
    ext = Path(out).suffix.lower()
    if ext in [".mp4", ".m4v", ".webm", ".mov"]:
        st.video(out)
    elif ext in [".jpg", ".jpeg", ".png", ".webp"]:
        st.image(out, use_container_width=True)
    
    # Download button - this will save directly to user's device
    with open(out, "rb") as f:
        file_data = f.read()
        btn = st.download_button(
            label="📥 Save to Device",
            data=file_data,
            file_name=Path(out).name,
            use_container_width=True,
            key="download-file"
        )
        
    if btn:
        st.success("Download started!")
        # Clean up temporary files after download
        if 'temp_dir' in st.session_state:
            shutil.rmtree(st.session_state.temp_dir, ignore_errors=True)

# ---------- Logs ----------
if st.session_state.logs:
    with log_box:
        st.text_area(
            "Logs",
            value="\n".join(st.session_state.logs[-10:]),  # Show only last 10 lines
            height=120,
            label_visibility="collapsed"
        )
else:
    with log_box:
        st.info("No activity yet. Logs will appear here.")

# ---------- Footer ----------
st.markdown("---")
st.caption("""
<div style="text-align: center">
    <p>💡 Tip: Choose MP4 format to avoid separate audio/video files</p>
    <p>⚠️ Please use responsibly and respect copyright laws</p>
</div>
""", unsafe_allow_html=True)