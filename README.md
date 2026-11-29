# Fee Marketing Amortization — EIR & PV (Streamlit UI)

UI untuk menjalankan script `AMOR VERSI EIR DITAMBAH PV NYA.py` dengan upload tiga file:
1. FILE FEE
2. FORM11
3. MASTER LOAN

## Jalankan di Windows
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## Catatan implementasi
- Formula dan business rules dari script sumber dipertahankan pada processor.
- Perubahan utama: path file hardcode diganti menjadi input dari UI; output diarahkan ke folder sementara dan dapat diunduh.
- File input Fee, Form11, dan Master Loan tetap harus menggunakan struktur kolom yang dikenali script.
- Delimiter TXT tetap `;`, encoding `utf-8-sig`, pajak 11%, basis hari 365, toleransi 0.01.
- Format input yang diterima UI: TXT/CSV, tetapi pembacaan processor mengikuti delimiter `;` dari script asli.
- Untuk portofolio publik, gunakan data dummy/sintetis. Jangan unggah data nasabah atau data internal bank.

## Struktur
```text
amor_eir_streamlit/
├── app.py
├── requirements.txt
├── README.md
└── processors/
    ├── __init__.py
    └── amor_eir.py
```

## Hal yang perlu diperhatikan
Model arus kas di script sumber memiliki asumsi pembayaran kupon bulanan dan pokok pada tanggal jatuh tempo. UI tidak mengubah asumsi tersebut.
