import streamlit as st
from pathlib import Path
import tempfile, shutil, zipfile, io, traceback, contextlib
from processors.amor_eir import run

st.set_page_config(page_title="Fee Marketing EIR & PV", page_icon="📊", layout="wide")

st.markdown("""
<style>
:root {
    --navy: #142B4A;
    --navy-deep: #0B1D33;
    --navy-soft: #243F60;
    --pink: #F4C7D7;
    --pink-soft: #FCEEF3;
    --pink-strong: #E9A9C1;
    --ink: #23364D;
}
.block-container {max-width: 1250px; padding-top: 2rem; padding-bottom: 3rem;}
.stApp {background: linear-gradient(145deg, #F7F9FC 0%, #FFF7FA 100%); color: var(--ink);}
[data-testid="stHeader"] {background: rgba(20,43,74,.04);}
h1, h2, h3 {color: var(--navy) !important;}
[data-testid="stMetric"] {
    background: linear-gradient(135deg, #FFFFFF 0%, var(--pink-soft) 100%);
    border: 1px solid #F0D5E0; padding: 16px; border-radius: 14px;
    box-shadow: 0 3px 12px rgba(20,43,74,.05);
}
[data-testid="stMetricLabel"] {color: var(--navy-soft) !important;}
[data-testid="stMetricValue"] {color: var(--navy) !important;}
[data-testid="stFileUploader"] section {
    background: #FFFFFF; border: 1.5px dashed var(--pink-strong); border-radius: 14px;
}
[data-testid="stFileUploader"] section:hover {border-color: var(--navy-soft);}
.stButton > button, [data-testid="stDownloadButton"] > button {
    background: var(--navy); color: #FFFFFF; border: 1px solid var(--navy);
    border-radius: 10px; font-weight: 600; transition: all .18s ease;
}
.stButton > button:hover, [data-testid="stDownloadButton"] > button:hover {
    background: var(--navy-soft); color: #FFFFFF; border-color: var(--pink-strong);
}
.stButton > button:disabled {background: #AAB6C4; color: #FFFFFF; border-color: #AAB6C4;}
[data-testid="stAlert"] {border-radius: 12px;}
[data-testid="stExpander"] {background: rgba(255,255,255,.78); border: 1px solid #E8DCE3; border-radius: 12px;}
hr {border-color: #E8DCE3;}
</style>
""", unsafe_allow_html=True)

st.markdown("<div style='background:linear-gradient(110deg,#0B1D33 0%,#142B4A 72%,#8E5972 100%);padding:25px 28px;border-radius:18px;border-bottom:5px solid #F4C7D7;margin-bottom:12px;'><div style='color:#F4C7D7;font-size:12px;font-weight:700;letter-spacing:2px;text-transform:uppercase;'>MIS • DATA PROCESSING</div><div style='color:#FFFFFF;font-size:28px;font-weight:750;margin-top:6px;'>Fee Marketing Amortization</div><div style='color:#FCEEF3;font-size:16px;margin-top:2px;'>EIR &amp; Present Value</div></div>", unsafe_allow_html=True)
st.caption("A navy & pastel pink workspace · Rule B · EIR · PV · Daily & Monthly Amortization")

st.info(
    "Upload tiga file sumber sesuai perannya. Perhitungan inti mengikuti script sumber; "
    "UI ini hanya mengganti hardcode lokasi file dan menyediakan tombol proses serta unduhan."
)

with st.expander("Aturan perhitungan yang digunakan", expanded=False):
    st.markdown("""
    - Rule B: setiap Nomor Loan dihitung satu kali dari Fee pertama.
    - Join Fee ke Form11 berdasarkan Nomor Loan = nomorRekening.
    - Pokok untuk arus kas EIR menggunakan plafonAwal (dengan fallback dari plafon positif pertama).
    - Awal amortisasi menggunakan periode Fee pertama.
    - Status L0STAD = A: akhir amortisasi menggunakan tanggal jatuh tempo.
    - Status L0STAD selain A: akhir amortisasi menggunakan akhir bulan periode Form11 terakhir.
    - Fee = PN × FM; pajak mengikuti konfigurasi script sebesar 11%.
    - Basis hari 365; delimiter file TXT `;`.

    **Catatan:** model ini adalah model perhitungan/sampling, bukan opini kepatuhan PSAK 71.
    """)

st.subheader("1. Upload file sumber")
c1, c2, c3 = st.columns(3)
with c1:
    fee_file = st.file_uploader("FILE FEE (TXT)", type=["txt", "csv"], key="fee")
    st.caption("Berisi Nomor Loan, FM, PN, periodeData.")
with c2:
    form_file = st.file_uploader("FORM11 (TXT)", type=["txt", "csv"], key="form11")
    st.caption("Berisi data rekening, plafon, tanggal, dan suku bunga.")
with c3:
    master_file = st.file_uploader("MASTER LOAN (TXT)", type=["txt", "csv"], key="master")
    st.caption("Berisi L0LNNO, L0STAT, L0STAD, dan atribut master.")

st.subheader("2. Parameter model")
p1, p2, p3 = st.columns(3)
with p1:
    st.metric("Pajak", "11%")
with p2:
    st.metric("Basis hari", "365")
with p3:
    st.metric("Toleransi audit", "0,01")

st.caption("Parameter di atas mengikuti konstanta script sumber dan dikunci agar aturan perhitungan tidak berubah.")

ready = fee_file is not None and form_file is not None and master_file is not None
if st.button("▶ Jalankan amortisasi EIR", type="primary", use_container_width=True, disabled=not ready):
    work = Path(tempfile.mkdtemp(prefix="amor_eir_"))
    inp = work / "input"
    out = work / "output"
    inp.mkdir()
    out.mkdir()

    uploaded = {
        "fee": fee_file,
        "form11": form_file,
        "master": master_file,
    }
    input_paths = {}
    for key, file in uploaded.items():
        safe_name = Path(file.name).name
        target = inp / safe_name
        target.write_bytes(file.getvalue())
        input_paths[key] = target

    log_buffer = io.StringIO()
    try:
        with st.spinner("Sedang membaca file dan menghitung amortisasi..."):
            with contextlib.redirect_stdout(log_buffer):
                result = run(input_paths=input_paths, output_dir=out)

        st.success("Proses selesai.")
        logs = log_buffer.getvalue()
        if logs:
            with st.expander("Log proses", expanded=True):
                st.code(logs)

        output_paths = [Path(v) for v in result.values() if Path(v).exists()]
        if output_paths:
            st.subheader("3. Hasil proses")
            labels = {
                "detail_harian_EIR_fee_PN.txt": "Detail Harian",
                "detail_bulanan_EIR_fee_PN.txt": "Detail Bulanan",
                "rekap_amortisasi_EIR_fee_PN.txt": "Rekap Amortisasi",
                "audit_EIR_fee_PN.txt": "Audit EIR & PV",
                "loan_invalid_EIR_fee_PN.txt": "Loan Invalid",
            }
            for path in output_paths:
                with st.container(border=True):
                    st.write(f"**{labels.get(path.name, path.name)}**")
                    st.caption(f"{path.name} · {path.stat().st_size:,} bytes")
                    st.download_button(
                        f"⬇ Download {path.name}",
                        data=path.read_bytes(),
                        file_name=path.name,
                        mime="text/plain",
                        key=f"dl_{path.name}",
                        use_container_width=True
                    )

            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for path in output_paths:
                    zf.write(path, arcname=path.name)
            st.download_button(
                "⬇ Download semua hasil (ZIP)",
                data=zip_buffer.getvalue(),
                file_name="hasil_amortisasi_EIR_PV.zip",
                mime="application/zip",
                type="primary",
                use_container_width=True
            )
        else:
            st.warning("Proses berjalan tetapi file output tidak ditemukan.")
    except Exception:
        st.error("Proses gagal. Periksa format dan kelengkapan file.")
        with st.expander("Detail error teknis", expanded=True):
            st.code(traceback.format_exc())
        if log_buffer.getvalue():
            with st.expander("Log sebelum error"):
                st.code(log_buffer.getvalue())
    finally:
        shutil.rmtree(work, ignore_errors=True)

st.divider()
st.caption("Untuk menjaga kerahasiaan data, jalankan secara lokal dan gunakan data sintetis untuk demo portofolio publik.")
