# Potret Harga Rumah Jabodetabek

Dashboard Streamlit untuk membandingkan pilihan rumah dan menguji estimasi harga penawaran di lima wilayah Jabodetabek.

## Menjalankan di Windows

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Jika `.venv` sudah ada, gunakan lingkungan tersebut. Buka http://localhost:8501.

## Cara membaca dashboard

- **Ringkasan** menjelaskan tujuan proyek, cakupan data, dan komposisi listing per wilayah.
- **Eksplorasi** memakai filter anggaran dan wilayah yang sama di kedua tab. Anggaran menampilkan grafik pembanding dan ranking. Spesifikasi menampilkan luas bangunan, kombinasi kamar, serta daftar listing dengan pencarian dan unduhan CSV. Batas anggaran awal Rp1 miliar dan bersifat inklusif.
- **Model** menampilkan simulasi harga penawaran, galat validasi dan uji, serta grafik aktual dibanding estimasi. Panel “Cara model diuji” memuat penyiapan data, aturan pemisahan lokasi, dan diagnostik per wilayah.
- **Temuan** merangkum tambahan pilihan pada dua kenaikan anggaran dan wilayah dengan pilihan terbanyak hingga Rp500 juta, berdasarkan seluruh workbook.

Sumber data adalah `data/Data_Rumah_Jabodetabek.xlsx`, sheet `Data`. Angka menunjukkan harga penawaran rumah sekunder. Workbook tidak memuat periode pengumpulan. Setiap baris dihitung sebagai satu listing.

Untuk deployment, sertakan `housing_model.py` bersama `app.py`, komponen dashboard, CSS, konfigurasi Streamlit, workbook, `requirements.txt`, dan aset latar `static/jakarta-senja.webp`.

Jalankan pengujian dengan `.\.venv\Scripts\python.exe -m unittest -v`.
