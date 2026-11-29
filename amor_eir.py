from pathlib import Path
import re
import math
import pandas as pd
import numpy as np

# AMORTISASI FEE MARKETING - MODEL EIR (BASIS FEE = PN x FM)- yaaaaaaaaaa ALLLLAHH V14

# ATURAN DATA DAN BISNIS:
# 1. Rule B: setiap Nomor Loan hanya dihitung satu kali, dari Fee pertama.
# 2. JOIN Fee ke Form11 hanya berdasarkan Nomor Loan = nomorRekening.
# 3. Basis pokok = plafonAwal.
#    - Jika Form11 memiliki kolom plafonAwal, gunakan nilai positif pertama.
#    - Jika tidak ada, bentuk plafonAwal dari saldo plafon positif paling awal
#      menurut periode Form11. Ini merupakan fallback dari struktur file saat ini.
# 4. Awal amortisasi = periode Fee pertama/ dicatat pertama sesuai nominatif kredit ritel.
# 5. L0STAD = 'A': akhir amortisasi = tanggalJatuhTempo. dianggap loan aktif- data lloan sampai nov 23 
# 6. L0STAD selain 'A': akhir amortisasi = akhir bulan periode Form11 terakhir.
# 7. Jika awal = akhir amortisasi, seluruh FM + pajak 11% diakui satu kali. case loan selesai langsung setelah cair
# 8. Nilai FM = PN x FM (PN berasal dari FILE_FEE); pajak = 11% dari nilai FM.
# 8a. PN=0 valid: nilai Fee, pajak, dan amortisasi = 0; tidak menjalankan solver EIR.
# 9. plafonAwal hanya menjadi pokok pinjaman untuk model arus kas EIR, bukan basis nilai Fee.
#
#  EIR:
# - masih pakai asumsi untuk bunga kontraktual. dimana plafon x bunga x hari/360. detailnya harus sesuai jadwal angsuran
# - VERSI KOREKSI: Fee Marketing diasumsikan dibayar BANK kepada pihak ketiga
#   dan memenuhi syarat sebagai biaya transaksi yang dapat diatribusikan
#   langsung. Karena itu biaya MENAMBAH nilai tercatat awal aset:
#       nilai tercatat awal = pokok + biaya transaksi -psak 71 p5 5 2
#   EIR dicari sehingga PV arus kas kontraktual = pokok + biaya transaksi. - menambah lawan provisi
# - Amortisasi biaya transaksi per hari = bunga kontraktual akrual - pendapatan
#   bunga EIR. Untuk biaya yang dikapitalisasi pada aset, nilai tercatat awal
#   lebih tinggi dan EIR biasanya lebih rendah daripada bunga kontraktual.
# - Pajak 11% tetap dihitung sesuai konfigurasi lama, tetapi hanya boleh ikut
#   dikapitalisasi jika menurut kebijakan akuntansi pajak tersebut memang
#   merupakan bagian biaya transaksi yang memenuhi syarat.
# - Script ini adalah model perhitungan/sampling, bukan opini kepatuhan PSAK 71.



DELIMITER = ";"
ENCODING = "utf-8-sig"
TAX_RATE = 0.11
DAY_BASIS = 365
TOLERANCE = 0.01


def norm_col(value):
    return re.sub(r"[^a-z0-9]", "", str(value).strip().lower())


def find_col(columns, candidates, required=True):
    mapping = {norm_col(c): c for c in columns}
    for candidate in candidates:
        key = norm_col(candidate)
        if key in mapping:
            return mapping[key]
    if required:
        raise ValueError(
            f"Kolom tidak ditemukan. Kandidat={candidates}; tersedia={list(columns)}"
        )
    return None


def read_selected(path, schema):
    if not path.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {path}")
    header = pd.read_csv(
        path, sep=DELIMITER, nrows=0, encoding=ENCODING, dtype=str
    ).columns
    selected = {}
    for standard_name, candidates in schema.items():
        selected[standard_name] = find_col(
            header, candidates, required=not standard_name.endswith("__optional")
        )
    actual_columns = [v for v in selected.values() if v is not None]
    df = pd.read_csv(
        path, sep=DELIMITER, usecols=list(dict.fromkeys(actual_columns)),
        dtype=str, encoding=ENCODING, low_memory=False
    )
    rename = {v: k.replace("__optional", "") for k, v in selected.items() if v is not None}
    df = df.rename(columns=rename)
    for standard_name in schema:
        clean_name = standard_name.replace("__optional", "")
        if clean_name not in df.columns:
            df[clean_name] = pd.NA
    return df

#ini buat ngerapihinnnn biar angkanya nggak dibaca gede karena tanda bca
def parse_number(value):
    """Parse angka dengan pemisah ribuan/desimal Indonesia maupun US.

    Contoh:
      756,549,084.999999 -> 756549084.999999
      756.549.084,99    -> 756549084.99
      756549084.999999  -> 756549084.999999
      756.549.084       -> 756549084
      756,549,084       -> 756549084
    """
    if pd.isna(value):
        return np.nan
    s = str(value).strip().replace(" ", "")
    if s.lower() in {"", "nan", "none", "null", "-"}:
        return np.nan

    # Hilangkan simbol mata uang 
    s = s.replace("Rp", "").replace("rp", "")
    negative = s.startswith("-")
    if negative:
        s = s[1:]

    if "," in s and "." in s:
        # Pemisah yang muncul paling akhir dianggap desimal
        if s.rfind(".") > s.rfind(","):
            # Format US: 1,234,567.89
            s = s.replace(",", "")
        else:
            # Format Indonesia: 1.234.567,89
            s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        # biasanya kalau koma ribuatn nggak sihhhhhh
        if s.count(",") > 1:
            s = s.replace(",", "")
        else:
            left, right = s.split(",")
            # Tiga digit di belakang koma dianggap pemisah ribuan
            # Selain itu dianggap desimal
            if len(right) == 3 and left.isdigit() and right.isdigit():
                s = left + right
            else:
                s = left + "." + right
    elif "." in s:
        if s.count(".") > 1:
            # Titik berulang: pemisah ribuan Indonesia- sumpah apa sih angkanyaa elah 
            s = s.replace(".", "")
        else:
            left, right = s.split(".")
            # Satu titik dengan tiga digit di belakang lazimnya ribuan
            # enam digit desimal (mis. .999999) tetap dipertahankan
            if len(right) == 3 and left.isdigit() and right.isdigit():
                s = left + right

    try:
        result = float(s)
        return -result if negative else result
    except (ValueError, TypeError):
        return np.nan


def parse_percent(value):
    if pd.isna(value):
        return np.nan

    s = str(value).strip().replace(" ", "")

    if s.lower() in {"", "nan", "none", "null", "-"}:
        return np.nan

    has_percent = "%" in s
    s = s.replace("%", "")

    # Jika ada titik dan koma, tentukan format desimalnya.
    if "," in s and "." in s:
        if s.rfind(".") > s.rfind(","):
            # Format 1,234.56
            s = s.replace(",", "")
        else:
            # Format 1.234,56
            s = s.replace(".", "").replace(",", ".")

    elif "," in s:
        # Format desimal koma
        s = s.replace(",", ".")

    # Titik tunggal selalu dipertahankan sebagai desimal.
    try:
        number = float(s)
    except (ValueError, TypeError):
        return np.nan

    if has_percent or abs(number) >= 1:
        number /= 100

    return number


def parse_dates(series):
    s = series.astype("string").str.strip()
    out = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
    mask = out.isna() & s.notna() & (s != "")
    if mask.any():
        out.loc[mask] = pd.to_datetime(s.loc[mask], errors="coerce", dayfirst=True)
    return out.dt.normalize()


def write_txt(df, path):
    df.to_csv(path, sep=DELIMITER, index=False, encoding=ENCODING, na_rep="")
    print(f"Tersimpan: {path}")

#bikin jadwal angsuran tapi dianggapnya bunga selalu sama ini tiap bulan masihh. asumsi. harusnya disesuaikan dgn jenis
def make_cashflows(principal, annual_coupon, start_date, end_date):
    """Asumsi bunga dibayar akhir bulan dan pokok saat jatuh tempo."""
    dates = []
    month_end = start_date + pd.offsets.MonthEnd(0)
    if month_end <= start_date:
        month_end += pd.offsets.MonthEnd(1)
    while month_end < end_date:
        dates.append(month_end)
        month_end += pd.offsets.MonthEnd(1)
    dates.append(end_date)

    flows = []
    previous = start_date
    for dt in dates:
        days = (dt - previous).days
        coupon = principal * annual_coupon * days / DAY_BASIS
        amount = coupon
        if dt == end_date:
            amount += principal
        flows.append((dt, amount))
        previous = dt
    return flows

#ini disamain semuaaa dah 
def pv_at_rate(cashflows, start_date, annual_rate):
    if annual_rate <= -0.999999:
        return float("inf")
    total = 0.0
    for dt, amount in cashflows:
        days = (dt - start_date).days
        total += amount / ((1.0 + annual_rate) ** (days / DAY_BASIS))
    return total

#buat cari eir
def solve_eir(principal, transaction_cost, annual_coupon, start_date, end_date):
    """Biaya transaksi dibayar bank: PV arus kas = pokok + biaya transaksi."""
    #ini disini buat bikin cashflow
    cashflows = make_cashflows(principal, annual_coupon, start_date, end_date)
    target = principal + transaction_cost
    if target <= 0:
        raise ValueError("Nilai tercatat awal (pokok + biaya) harus positif")

    def objective(rate):
        return pv_at_rate(cashflows, start_date, rate) - target

    low, high = -0.95, max(1.0, annual_coupon + 1.0)
    f_low, f_high = objective(low), objective(high)
    tries = 0
    while f_low * f_high > 0 and tries < 40:
        high = high * 2 + 0.5
        f_high = objective(high)
        tries += 1
    if f_low * f_high > 0:
        raise ValueError("EIR tidak dapat dicari; periksa pokok, biaya, bunga, dan tenor")

    for _ in range(250):
        mid = (low + high) / 2
        f_mid = objective(mid)
        if abs(f_mid) < max(0.01, target * 1e-12):
            return mid, cashflows, abs(f_mid)
        if f_low * f_mid <= 0:
            high, f_high = mid, f_mid
        else:
            low, f_low = mid, f_mid
    rate = (low + high) / 2
    return rate, cashflows, abs(objective(rate))


def build_daily_schedule(row):
    """Bangun amortisasi EIR dengan rekonsiliasi per tanggal arus kas.

    EIR dihitung dari PV arus kas kontraktual = pokok + biaya transaksi.
    Amortisasi per periode = bunga kontraktual periode - pendapatan EIR periode.
    Untuk detail harian, nilai amortisasi periode dialokasikan ke hari-hari
    dalam periode secara merata; total harian tetap sama persis dengan hasil
    metode EIR per periode. Pembayaran kupon/pokok terjadi pada tanggal CF,
    bukan dianggap dibayar setiap hari.
    """
    pn_raw = row.get("PN")
    if pd.isna(pn_raw):
        raise ValueError("PN kosong")
    pn_basis = float(pn_raw)
    fm_rate = float(row["FM"])
    fm_value = pn_basis * fm_rate
    tax_value = fm_value * TAX_RATE
    total_cost = fm_value + tax_value
    start = row["awalAmortisasi"]
    end = row["akhirAmortisasi"]

    if pn_basis < 0:
        raise ValueError("PN negatif")
    if fm_rate < 0 or total_cost < 0:
        raise ValueError("FM/biaya transaksi negatif")
    if pd.isna(start) or pd.isna(end) or end < start:
        raise ValueError("Tanggal amortisasi tidak valid")

    principal_raw = row.get("plafonAwal")
    principal = float(principal_raw) if pd.notna(principal_raw) else np.nan
    coupon_raw = row.get("sukuBunga")
    coupon_rate = float(coupon_raw) if pd.notna(coupon_raw) else np.nan

    if pn_basis == 0 or total_cost == 0:
        daily = pd.DataFrame([{
            "tanggalAmortisasi": start,
            "amortisasiHarian": 0.0,
            "bungaKontraktualHarian": 0.0,
            "pendapatanEIRHarian": 0.0,
            "saldoBiayaTransaksiAkhirHari": 0.0,
            "penyesuaianResidualAkhir": 0.0,
            "flagAmortisasiSekaligus": "PN NOL - AMORTISASI NOL",
        }])
        eir = np.nan
        pv_error = 0.0
        pv_cashflows = np.nan
        initial_carrying_amount = (principal + total_cost) if pd.notna(principal) else np.nan
        residual = 0.0
    elif end == start:
        daily = pd.DataFrame([{
            "tanggalAmortisasi": start,
            "amortisasiHarian": total_cost,
            "bungaKontraktualHarian": 0.0,
            "pendapatanEIRHarian": 0.0,
            "saldoBiayaTransaksiAkhirHari": 0.0,
            "penyesuaianResidualAkhir": 0.0,
            "flagAmortisasiSekaligus": "YA - AWAL DAN AKHIR SAMA",
        }])
        eir = np.nan
        pv_error = 0.0
        pv_cashflows = np.nan
        initial_carrying_amount = (principal + total_cost) if pd.notna(principal) else np.nan
        residual = 0.0
    else:
        if pd.isna(principal) or principal <= 0:
            raise ValueError("plafonAwal (pokok untuk cashflow EIR) kosong/nol")
        if pd.isna(coupon_rate) or coupon_rate < 0:
            raise ValueError("Suku bunga kontraktual kosong/negatif")

        eir, cashflows, pv_error = solve_eir(
            principal, total_cost, coupon_rate, start, end
        )
        initial_carrying_amount = principal + total_cost
        pv_cashflows = pv_at_rate(cashflows, start, eir)
        daily_rate = (1.0 + eir) ** (1.0 / DAY_BASIS) - 1.0
        carrying = principal + total_cost
        rows = []
        previous_date = start
        remaining_cost = total_cost

        for payment_date, total_cashflow in cashflows:
            days = (payment_date - previous_date).days
            if days <= 0:
                continue

            # Dalam asumsi model ini, setiap cashflow terdiri dari kupon;
            # pada jatuh tempo ditambah pelunasan pokok.
            contractual_coupon_period = principal * coupon_rate * days / DAY_BASIS
            eir_income_period = carrying * ((1.0 + eir) ** (days / DAY_BASIS) - 1.0)
            amort_period = contractual_coupon_period - eir_income_period

            # Amortisasi harian = bunga kontraktual akrual harian - pendapatan
            # EIR harian. Bunga EIR dihitung compounding dari saldo awal periode;
            # pembayaran kupon tunai tetap terjadi pada tanggal pembayaran.
            period_dates = pd.date_range(previous_date, payment_date - pd.Timedelta(days=1), freq="D")
            allocated = 0.0
            previous_factor = 1.0
            for i, day in enumerate(period_dates, start=1):
                factor = (1.0 + eir) ** (i / DAY_BASIS)
                eir_income_day = carrying * (factor - previous_factor)
                previous_factor = factor
                coupon_day = principal * coupon_rate / DAY_BASIS
                amort_day = coupon_day - eir_income_day
                adjustment = 0.0
                if i == len(period_dates):
                    # Koreksi hanya untuk floating point agar total harian
                    # tepat sama dengan amortisasi EIR periode.
                    correction = amort_period - (allocated + amort_day)
                    amort_day += correction
                    adjustment = correction
                allocated += amort_day
                remaining_cost -= amort_day
                rows.append({
                    "tanggalAmortisasi": day,
                    "amortisasiHarian": amort_day,
                    "bungaKontraktualHarian": coupon_day,
                    "pendapatanEIRHarian": eir_income_day,
                    "saldoBiayaTransaksiAkhirHari": remaining_cost,
                    "penyesuaianResidualAkhir": adjustment,
                    "flagAmortisasiSekaligus": "TIDAK",
                })

            # Update nilai tercatat setelah bunga EIR dan pembayaran kupon.
            # Pokok dibayar hanya pada tanggal jatuh tempo.
            principal_payment = principal if payment_date == end else 0.0
            carrying = carrying + eir_income_period - contractual_coupon_period - principal_payment
            remaining_cost = carrying - principal if payment_date != end else 0.0
            previous_date = payment_date

        residual = carrying
        daily = pd.DataFrame(rows)
        if daily.empty:
            raise ValueError("Jadwal harian EIR kosong")
        # Residual akhir harus mendekati nol. Tidak ada penyesuaian paksa;
        # audit menampilkan jika asumsi arus kas tidak merekonsiliasi.

    daily["periodeAmortisasi"] = daily["tanggalAmortisasi"].dt.to_period("M")
    monthly = daily.groupby("periodeAmortisasi", as_index=False).agg(
        jumlahHari=("tanggalAmortisasi", "count"),
        amortisasiPeriode=("amortisasiHarian", "sum"),
        totalPendapatanEIR=("pendapatanEIRHarian", "sum"),
        totalBungaKontraktual=("bungaKontraktualHarian", "sum"),
        penyesuaianResidualAkhir=("penyesuaianResidualAkhir", "sum"),
    )
    ratio_tax = tax_value / total_cost if total_cost else 0.0
    monthly["amortisasiFMPeriode"] = monthly["amortisasiPeriode"] * (1 - ratio_tax)
    monthly["amortisasiPajakPeriode"] = monthly["amortisasiPeriode"] * ratio_tax
    monthly["periodeAmortisasi"] = monthly["periodeAmortisasi"].astype(str)

    total_result = float(daily["amortisasiHarian"].sum())
    audit = {
        "plafonAwalPokokEIR": principal,
        "NilaiAwalTercatatEIR": initial_carrying_amount,
        "PVArusKasKontraktual": pv_cashflows,
        "PNBasisFee": pn_basis,
        "nilaiFM": fm_value,
        "nilaiPajak11Persen": tax_value,
        "totalNilaiHarusDiamortisasi": total_cost,
        "totalAmortisasiHasil": total_result,
        "selisih": total_result - total_cost,
        "EIRTahunan": eir,
        "sukuBungaKontraktualTahunan": coupon_rate,
        "PVErrorEIR": pv_error,
        "residualBiayaBelumDiamortisasiAkhir": residual,
        "residualSebelumPenyesuaian": residual,
        "jumlahHariJadwal": len(daily),
        "flagAmortisasiSekaligus": "PN NOL" if pn_basis == 0 else ("YA" if end == start else "TIDAK"),
    }
    return daily, monthly, audit




def run(input_paths, output_dir):
    FILE_FEE = Path(input_paths['fee'])
    FILE_FORM11 = Path(input_paths['form11'])
    FILE_MASTER = Path(input_paths['master'])
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    OUT_DETAIL_HARIAN = output_dir / 'detail_harian_EIR_fee_PN.txt'
    OUT_DETAIL_BULANAN = output_dir / 'detail_bulanan_EIR_fee_PN.txt'
    OUT_REKAP = output_dir / 'rekap_amortisasi_EIR_fee_PN.txt'
    OUT_AUDIT = output_dir / 'audit_EIR_fee_PN.txt'
    OUT_INVALID = output_dir / 'loan_invalid_EIR_fee_PN.txt'

    print("Membaca FILE_FEE...")
    fee = read_selected(FILE_FEE, {
        "Nomor Loan": ["Nomor Loan", "Nomor Loan 1", "NomorLoan"],
        "FM": ["FM", "Fee Marketing"],
        "PN": ["PN", "PN digunakan", "PN Digunakan", "nilaiPN", "Nilai PN", "nominalPN", "Nominal PN", "jumlahPN", "Jumlah PN"],
        "periodeDataFee": ["periodeData", "Periode Data"],
    })
    fee["periodeDataFee"] = parse_dates(fee["periodeDataFee"])
    fee["FM"] = fee["FM"].apply(parse_percent)
    fee["PN"] = fee["PN"].apply(parse_number)
    fee["Nomor Loan"] = fee["Nomor Loan"].astype("string").str.strip()
    fee["Nomor Loan"] = fee["Nomor Loan"].str.split(r"\s+")
    fee = fee.explode("Nomor Loan", ignore_index=True)
    fee["Nomor Loan"] = fee["Nomor Loan"].astype("string").str.strip()
    fee = fee.dropna(subset=["periodeDataFee"])
    fee = fee[(fee["Nomor Loan"].notna()) & (fee["Nomor Loan"] != "")]
    fee = fee.sort_values(["Nomor Loan", "periodeDataFee"], kind="stable")
    fee_first = fee.drop_duplicates("Nomor Loan", keep="first").copy()

    print("Membaca FORM11...")
    form = read_selected(FILE_FORM11, {
        "nomorRekening": ["nomorRekening", "Nomor Rekening"],
        "periodeDataForm11": ["periodeData", "Periode Data"],
        "idPelapor": ["idPelapor", "ID Pelapor"],
        "plafon": ["plafon", "Plafon"],
        "plafonAwal__optional": ["plafonAwal", "Plafon Awal"],
        "tanggalAkadAwal": ["tanggalAkadAwal", "Tanggal Akad Awal"],
        "tanggalJatuhTempo": ["tanggalJatuhTempo", "Tanggal Jatuh Tempo"],
        "sukuBungaRaw": ["sukuBungaPersentaseImbalanBulanLaporan", "sukuBunga", "Suku Bunga"],
    })
    form["periodeDataForm11"] = parse_dates(form["periodeDataForm11"])
    form["tanggalAkadAwal"] = parse_dates(form["tanggalAkadAwal"])
    form["tanggalJatuhTempo"] = parse_dates(form["tanggalJatuhTempo"])
    form["plafon"] = form["plafon"].apply(parse_number)
    form["plafonAwal"] = form["plafonAwal"].apply(parse_number)
    form["sukuBunga"] = form["sukuBungaRaw"].apply(parse_percent)
    form["nomorRekening"] = form["nomorRekening"].astype("string").str.strip()
    form = form.dropna(subset=["periodeDataForm11", "nomorRekening"]).copy()
    form = form.sort_values(["nomorRekening", "periodeDataForm11"], kind="stable")

    # Bentuk plafonAwal per loan. Jika kolom eksplisit ada dan bernilai positif,
    # gunakan nilai eksplisit paling awal. Jika tidak, fallback ke plafon positif
    # paling awal dari riwayat Form11 (bukan plafon terakhir/saldo berjalan).
    form["plafonAwal_eksplisit_valid"] = form["plafonAwal"].where(form["plafonAwal"] > 0)
    form["plafon_awal_fallback"] = form["plafon"].where(form["plafon"] > 0)
    form_awal_explicit = (
        form.dropna(subset=["plafonAwal_eksplisit_valid"])
        .drop_duplicates("nomorRekening", keep="first")
        [["nomorRekening", "plafonAwal_eksplisit_valid"]]
        .rename(columns={"plafonAwal_eksplisit_valid": "plafonAwalEksplisit"})
    )
    form_awal_fallback = (
        form.dropna(subset=["plafon_awal_fallback"])
        .drop_duplicates("nomorRekening", keep="first")
        [["nomorRekening", "plafon_awal_fallback"]]
        .rename(columns={"plafon_awal_fallback": "plafonAwalDariRiwayat"})
    )

    # Atribut selain plafonAwal diambil dari nilai terakhir yang tersedia.
    form_attr = form.groupby("nomorRekening", as_index=False, sort=False).agg({
        "idPelapor": "last",
        "tanggalAkadAwal": "first",
        "tanggalJatuhTempo": "last",
        "sukuBungaRaw": "last",
        "sukuBunga": "last",
    })
    form_attr = form_attr.merge(form_awal_explicit, on="nomorRekening", how="left")
    form_attr = form_attr.merge(form_awal_fallback, on="nomorRekening", how="left")
    form_attr["plafonAwal"] = form_attr["plafonAwalEksplisit"].combine_first(
        form_attr["plafonAwalDariRiwayat"]
    )
    form_attr["sumberPlafonAwal"] = np.where(
        form_attr["plafonAwalEksplisit"].notna(),
        "KOLOM plafonAwal FORM11",
        "PLAFON POSITIF PERTAMA DARI RIWAYAT FORM11",
    )

    form_last = (
        form.groupby("nomorRekening", as_index=False)["periodeDataForm11"]
        .max()
        .rename(columns={"periodeDataForm11": "periodeForm11Terakhir"})
    )

    print("Membaca MASTER LOAN...")
    master = read_selected(FILE_MASTER, {
        "L0LNNO": ["L0LNNO"],
        "L0STAT": ["L0STAT"],
        "L0STAD": ["L0STAD"],
        "L0BRCD": ["L0BRCD"],
        "L0BRCA": ["L0BRCA"],
    })
    master["L0LNNO"] = master["L0LNNO"].astype("string").str.strip()
    master["L0STAD"] = master["L0STAD"].astype("string").str.strip().str.upper()
    master = master.drop_duplicates("L0LNNO", keep="last")

    src = fee_first.merge(form_attr, left_on="Nomor Loan", right_on="nomorRekening", how="left")
    src = src.merge(master, left_on="Nomor Loan", right_on="L0LNNO", how="left")
    src = src.merge(form_last, left_on="Nomor Loan", right_on="nomorRekening", how="left", suffixes=("", "_last"))
    src["periodeForm11Terakhir"] = pd.to_datetime(src["periodeForm11Terakhir"], errors="coerce")
    src["akhirAmortisasi"] = src["tanggalJatuhTempo"]
    mask_nonaktif = src["L0STAD"].notna() & (src["L0STAD"] != "A")
    src.loc[mask_nonaktif, "akhirAmortisasi"] = (
        src.loc[mask_nonaktif, "periodeForm11Terakhir"] + pd.offsets.MonthEnd(0)
    )
    src["awalAmortisasi"] = src["periodeDataFee"]

    reasons = []
    for _, row in src.iterrows():
        r = []
        if pd.isna(row.get("nomorRekening")): r.append("NOMOR LOAN TIDAK DITEMUKAN DI FORM11")
        pn_value = row.get("PN")
        pn_zero = pd.notna(pn_value) and float(pn_value) == 0
        if pd.isna(row.get("FM")): r.append("FM KOSONG")
        if pd.isna(pn_value): r.append("PN KOSONG (BASIS FEE)")
        elif float(pn_value) < 0: r.append("PN NEGATIF (BASIS FEE)")
        if not pn_zero:
            if pd.isna(row.get("plafonAwal")) or row.get("plafonAwal", 0) <= 0: r.append("PLAFON AWAL KOSONG/NOL")
            if pd.isna(row.get("sukuBunga")): r.append("SUKU BUNGA KOSONG")
            if pd.isna(row.get("tanggalAkadAwal")): r.append("TANGGAL AKAD KOSONG")
            if pd.isna(row.get("tanggalJatuhTempo")): r.append("TANGGAL JATUH TEMPO KOSONG")
        if pd.isna(row.get("L0STAD")): r.append("MASTER LOAN TIDAK DITEMUKAN/STATUS KOSONG")
        if pd.isna(row.get("akhirAmortisasi")): r.append("TANGGAL AKHIR AMORTISASI KOSONG")
        if pd.notna(row.get("awalAmortisasi")) and pd.notna(row.get("akhirAmortisasi")) and row["akhirAmortisasi"] < row["awalAmortisasi"]:
            r.append("TANGGAL AKHIR < TANGGAL MULAI")
        reasons.append("; ".join(r))
    src["alasanInvalid"] = reasons
    invalid = src[src["alasanInvalid"] != ""].copy()
    valid = src[src["alasanInvalid"] == ""].copy()

    all_daily, all_monthly, audits = [], [], []
    for _, row in valid.iterrows():
        try:
            daily, monthly, audit = build_daily_schedule(row)
            loan = row["Nomor Loan"]
            early_flag = "YA - AKHIR MENGIKUTI FORM11 TERAKHIR" if row["L0STAD"] != "A" else "TIDAK"
            daily.insert(0, "Nomor Loan", loan)
            daily.insert(1, "idPelapor", row.get("idPelapor"))
            daily.insert(2, "flagPelunasanDipercepat", early_flag)
            daily.insert(3, "PN", row["PN"])
            daily.insert(4, "FM", row["FM"])
            daily.insert(5, "nilaiFM", audit["nilaiFM"])
            daily.insert(6, "plafonAwalPokokEIR", row["plafonAwal"])
            daily.insert(7, "sumberPlafonAwal", row["sumberPlafonAwal"])
            all_daily.append(daily)

            monthly.insert(0, "Nomor Loan", loan)
            monthly.insert(1, "idPelapor", row.get("idPelapor"))
            monthly.insert(2, "flagPelunasanDipercepat", early_flag)
            monthly.insert(3, "PN", row["PN"])
            monthly.insert(4, "FM", row["FM"])
            monthly.insert(5, "plafonAwalPokokEIR", row["plafonAwal"])
            monthly.insert(6, "nilaiFM", audit["nilaiFM"])
            monthly.insert(7, "nilaiPajak11Persen", audit["nilaiPajak11Persen"])
            monthly.insert(8, "totalNilaiHarusDiamortisasi", audit["totalNilaiHarusDiamortisasi"])
            monthly.insert(9, "EIRTahunan", audit["EIRTahunan"])
            all_monthly.append(monthly)

            audits.append({
                "Nomor Loan": loan,
                "idPelapor": row.get("idPelapor"),
                "L0STAT": row.get("L0STAT"),
                "L0STAD": row.get("L0STAD"),
                "L0BRCD": row.get("L0BRCD"),
                "L0BRCA": row.get("L0BRCA"),
                "periodeDataFee": row["periodeDataFee"].strftime("%Y%m%d"),
                "periodeForm11Terakhir": row["periodeForm11Terakhir"].strftime("%Y%m%d") if pd.notna(row.get("periodeForm11Terakhir")) else "",
                "awalAmortisasi": row["awalAmortisasi"].strftime("%Y%m%d"),
                "akhirAmortisasi": row["akhirAmortisasi"].strftime("%Y%m%d"),
                "PN": row["PN"],
                "FM": row["FM"],
                "nilaiFM_basis_PN_x_FM": audit["nilaiFM"],
                "plafonAwalPokokEIR": row["plafonAwal"],
                "sumberPlafonAwal": row["sumberPlafonAwal"],
                **audit,
                "statusAudit": "OK" if abs(audit["selisih"]) < TOLERANCE else "CEK SELISIH",
            })
        except Exception as exc:
            bad = row.to_dict()
            bad["alasanInvalid"] = f"GAGAL HITUNG EIR: {exc}"
            invalid = pd.concat([invalid, pd.DataFrame([bad])], ignore_index=True)

    # Tetap hasilkan seluruh file meskipun tidak ada loan yang lolos.
    detail_daily = pd.concat(all_daily, ignore_index=True) if all_daily else pd.DataFrame()
    # Nomor urut hari amortisasi untuk setiap loan: 1, 2, 3, ...
    # Hari Ke-1 dimulai dari tanggalAmortisasi pertama pada masing-masing loan.
    if not detail_daily.empty:
        detail_daily = detail_daily.sort_values(
            ["Nomor Loan", "tanggalAmortisasi"], kind="stable"
        ).reset_index(drop=True)
        detail_daily.insert(
            detail_daily.columns.get_loc("tanggalAmortisasi"),
            "Hari Ke",
            detail_daily.groupby("Nomor Loan", sort=False).cumcount() + 1,
        )
    else:
        detail_daily["Hari Ke"] = pd.Series(dtype="int64")

    detail_monthly = pd.concat(all_monthly, ignore_index=True) if all_monthly else pd.DataFrame()
    audit_df = pd.DataFrame(audits)
    if not detail_monthly.empty:
        rekap = detail_monthly.groupby(["periodeAmortisasi", "idPelapor"], as_index=False, dropna=False).agg(
            jumlahLoan=("Nomor Loan", "nunique"),
            totalAmortisasiFM=("amortisasiFMPeriode", "sum"),
            totalAmortisasiPajak=("amortisasiPajakPeriode", "sum"),
            totalAmortisasiPeriode=("amortisasiPeriode", "sum"),
        )
    else:
        rekap = pd.DataFrame(columns=["periodeAmortisasi", "idPelapor", "jumlahLoan", "totalAmortisasiFM", "totalAmortisasiPajak", "totalAmortisasiPeriode"])

    write_txt(detail_daily, OUT_DETAIL_HARIAN)
    write_txt(detail_monthly, OUT_DETAIL_BULANAN)
    write_txt(rekap, OUT_REKAP)
    write_txt(audit_df, OUT_AUDIT)
    write_txt(invalid, OUT_INVALID)

    print("\n=== RINGKASAN ===")
    print("Loan Fee pertama:", fee_first["Nomor Loan"].nunique())
    print("Loan valid dihitung:", detail_monthly["Nomor Loan"].nunique() if not detail_monthly.empty else 0)
    print("Loan invalid:", invalid["Nomor Loan"].nunique() if not invalid.empty else 0)
    if not audit_df.empty:
        print("Total PN x FM:", audit_df["nilaiFM"].sum())
        print("Total pajak 11%:", audit_df["nilaiPajak11Persen"].sum())
        print("Total target FM + pajak:", audit_df["totalNilaiHarusDiamortisasi"].sum())
        print("Total hasil amortisasi:", detail_monthly["amortisasiPeriode"].sum())
        print("Total selisih audit:", audit_df["selisih"].sum())
        print("Maksimum absolut selisih per loan:", audit_df["selisih"].abs().max())
        print("Loan dengan selisih audit:", (audit_df["selisih"].abs() >= TOLERANCE).sum())
    print("Selesai. Periksa file detail harian, detail bulanan, rekap, audit, dan invalid.")
    return {
        'detail_harian': OUT_DETAIL_HARIAN,
        'detail_bulanan': OUT_DETAIL_BULANAN,
        'rekap': OUT_REKAP,
        'audit': OUT_AUDIT,
        'invalid': OUT_INVALID,
    }
