import base64
import json
import os
import subprocess
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from tkinter import messagebox
from urllib.parse import quote
import customtkinter as ctk
from scraper import tum_ilanlari_cek
from database import (
    veritabani_hazirla,
    ilanlari_kaydet,
    ilanlari_getir,
    ilan_durum_guncelle,
    ilan_not_guncelle,
    veritabanini_temizle,
    tr_kucult,
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

KLASOR = os.path.dirname(os.path.abspath(__file__))
LOG_YOLU = os.path.join(KLASOR, "hata.log")
AYARLAR_YOLU = os.path.join(KLASOR, "ayarlar.json")

KAYNAK_RENKLERI = {
    "Youthall": "#6b46c1",
    "Toptalent": "#c05621",
    "LinkedIn": "#1f6aa5",
}

KARIYER_SEHIR_SLUG = {
    "İzmir": "izmir",
    "Manisa": "manisa",
    "Denizli": "denizli",
    "İstanbul": "istanbul",
    "Ankara": "ankara",
}

HAZIR_KELIMELER = [
    "yaz stajı",
    "kısa dönem staj",
    "yönetim stajı",
    "summer intern",
]

DONEM_MODLARI = {
    "Yaz & Kısa Dönem": {"yaz", "kisa_donem"},
    "Sadece Yaz Dönemi": {"yaz"},
    "Sadece Kısa Dönem": {"kisa_donem"},
    "Uzun Dönem Hariç": {"yaz", "kisa_donem", "belirsiz"},
    "Tüm Dönemler": {"yaz", "kisa_donem", "belirsiz", "uzun_donem"},
}

OTO_TARAMA_ARALIGI_MS = 2 * 60 * 60 * 1000  # 2 saat


def hata_logla(mesaj):
    try:
        zaman = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_YOLU, "a", encoding="utf-8") as f:
            f.write(f"[{zaman}] {mesaj}\n")
    except Exception:
        pass


def yeni_ilan_mi(eklenme_tarihi):
    if not eklenme_tarihi:
        return False
    try:
        eklenme = datetime.strptime(eklenme_tarihi, "%Y-%m-%d %H:%M")
        return (datetime.now() - eklenme).total_seconds() < 86400
    except Exception:
        return False


def ayarlari_yukle():
    varsayilan = {
        "sehir": "İzmir",
        "donem_modu": "Yaz & Kısa Dönem",
        "ozel_kelime": "",
        "hazir_kelimeler": ["yaz stajı", "kısa dönem staj", "summer intern"],
        "kaynaklar": ["Youthall", "Toptalent", "LinkedIn"],
        "oto_tara": False,
    }
    try:
        if os.path.exists(AYARLAR_YOLU):
            with open(AYARLAR_YOLU, "r", encoding="utf-8") as f:
                kayitli = json.load(f)
            varsayilan.update(kayitli)
    except Exception as e:
        hata_logla(f"Ayar yükleme hatası: {e}")

    if varsayilan.get("donem_modu") not in DONEM_MODLARI:
        varsayilan["donem_modu"] = "Yaz & Kısa Dönem"
    return varsayilan


def windows_bildirim_gonder(baslik, mesaj):
    try:
        baslik_temiz = baslik.replace("'", " ")
        mesaj_temiz = mesaj.replace("'", " ")
        ps_komut = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.Visible = $true; "
            f"$n.ShowBalloonTip(5000, '{baslik_temiz}', '{mesaj_temiz}', "
            "[System.Windows.Forms.ToolTipIcon]::Info); "
            "Start-Sleep -Seconds 6; $n.Dispose()"
        )
        encoded = base64.b64encode(ps_komut.encode("utf-16le")).decode("ascii")
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", encoded],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as e:
        hata_logla(f"Bildirim hatası: {e}")


class AyarlarPenceresi(ctk.CTkToplevel):
    def __init__(self, parent, ayarlar, kaydet_callback, temizle_callback):
        super().__init__(parent)
        self.title("Tarama Ayarları")
        self.geometry("470x430")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.kaydet_callback = kaydet_callback
        self.temizle_callback = temizle_callback

        # Tarama Paketleri
        ctk.CTkLabel(
            self, text="Tarama Paketleri", font=("Segoe UI", 14, "bold")
        ).pack(anchor="w", padx=20, pady=(16, 6))

        paket_kutu = ctk.CTkFrame(self)
        paket_kutu.pack(fill="x", padx=20, pady=(0, 12))

        kayitli_paketler = set(ayarlar.get("hazir_kelimeler", []))
        self.paket_varlari = {}
        for i, kelime in enumerate(HAZIR_KELIMELER):
            var = ctk.BooleanVar(value=(kelime in kayitli_paketler))
            self.paket_varlari[kelime] = var
            ctk.CTkCheckBox(paket_kutu, text=kelime, variable=var).grid(
                row=i // 2, column=i % 2, sticky="w", padx=14, pady=8
            )

        # Ekstra kelime
        ctk.CTkLabel(
            self, text="Ekstra Tarama Kelimesi (Opsiyonel)", font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=20, pady=(2, 4))

        self.ozel_kelime_kutusu = ctk.CTkEntry(
            self, placeholder_text="Ör. tedarik, lojistik, üretim, planlama...", height=34
        )
        if ayarlar.get("ozel_kelime"):
            self.ozel_kelime_kutusu.insert(0, ayarlar["ozel_kelime"])
        self.ozel_kelime_kutusu.pack(fill="x", padx=20, pady=(0, 12))

        # Kaynaklar
        ctk.CTkLabel(
            self, text="Taranacak Siteler", font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=20, pady=(2, 4))

        kaynak_kutu = ctk.CTkFrame(self)
        kaynak_kutu.pack(fill="x", padx=20, pady=(0, 12))

        kayitli_kaynaklar = set(ayarlar.get("kaynaklar", ["Youthall", "Toptalent", "LinkedIn"]))
        self.kaynak_varlari = {}
        for site in ["Youthall", "Toptalent", "LinkedIn"]:
            var = ctk.BooleanVar(value=(site in kayitli_kaynaklar))
            self.kaynak_varlari[site] = var
            ctk.CTkCheckBox(kaynak_kutu, text=site, variable=var, width=110).pack(
                side="left", padx=12, pady=10
            )

        # Otomatik tarama
        self.oto_var = ctk.BooleanVar(value=ayarlar.get("oto_tara", False))
        ctk.CTkSwitch(
            self,
            text="2 saatte bir otomatik tara ve Windows bildirimi gönder",
            variable=self.oto_var,
        ).pack(anchor="w", padx=20, pady=(4, 16))

        # Alt butonlar
        alt_satir = ctk.CTkFrame(self, fg_color="transparent")
        alt_satir.pack(fill="x", padx=20, pady=(4, 16))

        ctk.CTkButton(
            alt_satir,
            text="Listeyi Temizle",
            width=125,
            fg_color="#5c2626",
            hover_color="#7a2e2e",
            command=self._temizle,
        ).pack(side="left")

        ctk.CTkButton(
            alt_satir, text="Kaydet", width=105, command=self._kaydet
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            alt_satir,
            text="İptal",
            width=80,
            fg_color="#3a3a3a",
            command=self.destroy,
        ).pack(side="right")

        self.bind("<Escape>", lambda _: self.destroy())

    def _temizle(self):
        self.destroy()
        self.temizle_callback()

    def _kaydet(self):
        yeni_ayar = {
            "hazir_kelimeler": [k for k, v in self.paket_varlari.items() if v.get()],
            "ozel_kelime": self.ozel_kelime_kutusu.get().strip(),
            "kaynaklar": [k for k, v in self.kaynak_varlari.items() if v.get()],
            "oto_tara": self.oto_var.get(),
        }
        self.kaydet_callback(yeni_ayar)
        self.destroy()


class NotPenceresi(ctk.CTkToplevel):
    def __init__(self, parent, ilan, kaydet_callback):
        super().__init__(parent)
        self.title("İlan Notu")
        self.geometry("460x260")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.ilan_id = ilan["id"]
        self.kaydet_callback = kaydet_callback

        ctk.CTkLabel(
            self,
            text=f"{ilan['sirket']} — {ilan['baslik'][:55]}",
            font=("Segoe UI", 13, "bold"),
            wraplength=420,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(14, 6))

        self.metin_kutusu = ctk.CTkTextbox(self, height=130, font=("Segoe UI", 12))
        self.metin_kutusu.pack(fill="both", expand=True, padx=16, pady=6)
        if ilan.get("not_metni"):
            self.metin_kutusu.insert("1.0", ilan["not_metni"])
        self.metin_kutusu.focus()

        buton_satiri = ctk.CTkFrame(self, fg_color="transparent")
        buton_satiri.pack(fill="x", padx=16, pady=(6, 14))

        ctk.CTkButton(
            buton_satiri, text="Kaydet", width=100, command=self._kaydet
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            buton_satiri,
            text="Notu Sil",
            width=90,
            fg_color="#5c2626",
            hover_color="#7a2e2e",
            command=self._sil,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            buton_satiri,
            text="İptal",
            width=80,
            fg_color="#3a3a3a",
            command=self.destroy,
        ).pack(side="right")

        self.bind("<Escape>", lambda _: self.destroy())

    def _kaydet(self):
        not_metni = self.metin_kutusu.get("1.0", "end").strip()
        self.kaydet_callback(self.ilan_id, not_metni)
        self.destroy()

    def _sil(self):
        self.kaydet_callback(self.ilan_id, "")
        self.destroy()


class StajTakipApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Staj Takip Asistanı")
        self.geometry("1100x740")

        veritabani_hazirla()
        self.ayarlar = ayarlari_yukle()

        self.tarama_aktif = False
        self.kapaniyor = False
        self.oto_zamanlayici_id = None
        self.arama_zamanlayici_id = None

        self.protocol("WM_DELETE_WINDOW", self.kapat)

        # Üst Başlık Çubuğu (Kompakt)
        ust_bar = ctk.CTkFrame(self, fg_color="transparent")
        ust_bar.pack(fill="x", padx=20, pady=(14, 6))

        ctk.CTkLabel(
            ust_bar, text="Yaz Yönetim Stajı Takip Paneli", font=("Segoe UI", 21, "bold")
        ).pack(side="left")

        self.ayarlar_btn = ctk.CTkButton(
            ust_bar,
            text="⚙ Ayarlar",
            width=95,
            height=32,
            fg_color="#333842",
            hover_color="#454c59",
            command=self.ayarlar_penceresi_ac,
        )
        self.ayarlar_btn.pack(side="right")

        self.kariyer_btn = ctk.CTkButton(
            ust_bar,
            text="Kariyer.net'te Aç",
            width=125,
            height=32,
            fg_color="#0f766e",
            hover_color="#115e59",
            command=self.kariyernet_ac,
        )
        self.kariyer_btn.pack(side="right", padx=(0, 8))

        self.oto_rozet = ctk.CTkLabel(
            ust_bar,
            text="",
            font=("Segoe UI", 11, "bold"),
            text_color="#4ade80",
        )
        self.oto_rozet.pack(side="right", padx=(0, 12))

        # 1. Satır: Tek arama kutusu, Şehir, Dönem ve Tara butonu
        ana_bar = ctk.CTkFrame(self)
        ana_bar.pack(fill="x", padx=20, pady=4)

        self.yerel_filtre = ctk.CTkEntry(
            ana_bar,
            placeholder_text="İlanlarda anlık ara (şirket, pozisyon, not)...",
            height=36,
        )
        self.yerel_filtre.pack(side="left", padx=(12, 8), pady=10, fill="x", expand=True)
        self.yerel_filtre.bind("<KeyRelease>", self._arama_gecikmeli_yenile)

        self.sehir_secim = ctk.CTkOptionMenu(
            ana_bar,
            values=[
                "İzmir", "Manisa", "Denizli", "İstanbul", "Ankara",
                "Genel / Belirsiz", "Tüm Türkiye",
            ],
            width=140,
            height=36,
            command=lambda _: self._ana_filtre_degisti(),
        )
        self.sehir_secim.set(self.ayarlar.get("sehir", "İzmir"))
        self.sehir_secim.pack(side="left", padx=5, pady=10)

        self.donem_secim = ctk.CTkOptionMenu(
            ana_bar,
            values=list(DONEM_MODLARI.keys()),
            width=165,
            height=36,
            command=lambda _: self._ana_filtre_degisti(),
        )
        self.donem_secim.set(self.ayarlar.get("donem_modu", "Yaz & Kısa Dönem"))
        self.donem_secim.pack(side="left", padx=5, pady=10)

        self.tara_btn = ctk.CTkButton(
            ana_bar,
            text="Siteleri Tara",
            command=self.taramayi_baslat,
            width=125,
            height=36,
            font=("Segoe UI", 13, "bold"),
        )
        self.tara_btn.pack(side="left", padx=(6, 12), pady=10)

        # 2. Satır: Sekmeler + Kaynak filtresi
        sekme_bar = ctk.CTkFrame(self, fg_color="transparent")
        sekme_bar.pack(fill="x", padx=20, pady=(6, 2))

        self.sekme_secim = ctk.CTkSegmentedButton(
            sekme_bar,
            values=["Tümü", "Favoriler", "Başvurulanlar", "Gizlenenler"],
            command=lambda _: self.listeyi_yenile(),
        )
        self.sekme_secim.set("Tümü")
        self.sekme_secim.pack(side="left")

        self.kaynak_filtre = ctk.CTkOptionMenu(
            sekme_bar,
            values=["Tüm Kaynaklar", "Youthall", "Toptalent", "LinkedIn"],
            width=140,
            height=30,
            fg_color="#2b303a",
            button_color="#3a414f",
            command=lambda _: self.listeyi_yenile(),
        )
        self.kaynak_filtre.set("Tüm Kaynaklar")
        self.kaynak_filtre.pack(side="right")

        # Durum satırı
        self.durum_etiketi = ctk.CTkLabel(
            self, text="Kayıtlı ilanlar yükleniyor...", text_color="gray75", wraplength=1040
        )
        self.durum_etiketi.pack(pady=(6, 4))

        # İlan listesi
        self.liste_alani = ctk.CTkScrollableFrame(self)
        self.liste_alani.pack(pady=(2, 16), padx=20, fill="both", expand=True)

        self._oto_taramayi_uygula()
        self.listeyi_yenile()

    def report_callback_exception(self, exc, val, tb):
        hata_logla("".join(traceback.format_exception(exc, val, tb)))

    def ayarlari_kaydet(self):
        self.ayarlar["sehir"] = self.sehir_secim.get()
        self.ayarlar["donem_modu"] = self.donem_secim.get()
        try:
            with open(AYARLAR_YOLU, "w", encoding="utf-8") as f:
                json.dump(self.ayarlar, f, ensure_ascii=False, indent=2)
        except Exception as e:
            hata_logla(f"Ayar kaydetme hatası: {e}")

    def ayarlar_penceresi_ac(self):
        AyarlarPenceresi(
            self, self.ayarlar, self._ayarlar_penceresinden_kaydet, self.kayitlari_temizle
        )

    def _ayarlar_penceresinden_kaydet(self, yeni_degerler):
        self.ayarlar.update(yeni_degerler)
        self.ayarlari_kaydet()
        self._oto_taramayi_uygula()
        self.durum_etiketi.configure(text="Tarama ayarları kaydedildi.")

    def _ana_filtre_degisti(self):
        self.ayarlari_kaydet()
        self.listeyi_yenile()

    def _oto_taramayi_uygula(self):
        if self.oto_zamanlayici_id:
            try:
                self.after_cancel(self.oto_zamanlayici_id)
            except Exception:
                pass
            self.oto_zamanlayici_id = None

        if self.ayarlar.get("oto_tara"):
            self.oto_rozet.configure(text="● Oto-Tarama Açık (2 sa)")
            self.oto_zamanlayici_id = self.after(
                OTO_TARAMA_ARALIGI_MS, self._oto_tarama_tetikle
            )
        else:
            self.oto_rozet.configure(text="")

    def _oto_tarama_tetikle(self):
        if self.kapaniyor or not self.ayarlar.get("oto_tara"):
            return
        if not self.tarama_aktif:
            self.taramayi_baslat()
        self.oto_zamanlayici_id = self.after(
            OTO_TARAMA_ARALIGI_MS, self._oto_tarama_tetikle
        )

    def kapat(self):
        self.kapaniyor = True
        self.ayarlari_kaydet()
        if self.oto_zamanlayici_id:
            try:
                self.after_cancel(self.oto_zamanlayici_id)
            except Exception:
                pass
        if self.arama_zamanlayici_id:
            try:
                self.after_cancel(self.arama_zamanlayici_id)
            except Exception:
                pass
        self.destroy()

    def _arama_gecikmeli_yenile(self, event=None):
        if self.arama_zamanlayici_id:
            self.after_cancel(self.arama_zamanlayici_id)
        self.arama_zamanlayici_id = self.after(250, self.listeyi_yenile)

    def _secili_arama_kelimelerini_al(self):
        kelimeler = list(self.ayarlar.get("hazir_kelimeler", []))
        ozel = self.ayarlar.get("ozel_kelime", "").strip()
        if ozel and ozel not in kelimeler:
            kelimeler.insert(0, ozel)
        return kelimeler or ["yaz stajı"]

    def kariyernet_ac(self):
        kelime = self._secili_arama_kelimelerini_al()[0]
        sehir = self.sehir_secim.get()
        slug = KARIYER_SEHIR_SLUG.get(sehir)

        if slug:
            url = f"https://www.kariyer.net/is-ilanlari/{slug}-stajyer"
        else:
            url = "https://www.kariyer.net/is-ilanlari/stajyer"

        if tr_kucult(kelime) not in {"staj", "stajyer"}:
            url += f"?kw={quote(kelime)}"
        webbrowser.open(url)

    def kayitlari_temizle(self):
        onay = messagebox.askyesno(
            "Listeyi Temizle",
            "Favori, Başvurulan ve Gizlenen ilanların korunacak.\n"
            "İşaretlenmemiş diğer tüm ilanlar silinsin mi?",
        )
        if not onay:
            return
        veritabanini_temizle()
        self.listeyi_yenile(
            ozel_mesaj="Favori, başvurulan ve gizlenenler hariç diğer kayıtlar temizlendi."
        )

    def taramayi_baslat(self):
        if self.tarama_aktif:
            return
        secili_kaynaklar = self.ayarlar.get("kaynaklar", [])
        if not secili_kaynaklar:
            self.durum_etiketi.configure(
                text="Ayarlar penceresinden en az bir kaynak seçmelisin."
            )
            return

        kelimeler = self._secili_arama_kelimelerini_al()
        sehir = self.sehir_secim.get()

        self.tarama_aktif = True
        self.tara_btn.configure(state="disabled", text="Taranıyor...")
        self.durum_etiketi.configure(
            text=f"Taranıyor ({', '.join(kelimeler[:3])})... Lütfen bekle."
        )

        threading.Thread(
            target=self._arka_plan_tara,
            args=(kelimeler, sehir, secili_kaynaklar),
            daemon=True,
        ).start()

    def _ilerleme_guncelle(self, mesaj):
        if not self.kapaniyor:
            self.after(0, lambda m=mesaj: self.durum_etiketi.configure(text=m))

    def _arka_plan_tara(self, kelimeler, sehir, secili_kaynaklar):
        try:
            ilanlar, hatalar, kaynak_ozeti = tum_ilanlari_cek(
                kelimeler,
                sehir,
                secili_kaynaklar=secili_kaynaklar,
                ilerleme_callback=self._ilerleme_guncelle,
            )
            yeni_sayisi = ilanlari_kaydet(ilanlar)
            if not self.kapaniyor:
                self.after(
                    0,
                    lambda: self.tarama_bitti(
                        len(ilanlar), yeni_sayisi, hatalar, kaynak_ozeti
                    ),
                )
        except Exception as e:
            hata_logla(f"Tarama hatası: {traceback.format_exc()}")
            if not self.kapaniyor:
                self.after(
                    0,
                    lambda err=str(e): self.tarama_bitti(
                        0, 0, [f"Beklenmeyen hata: {err}"], {}
                    ),
                )

    def tarama_bitti(self, toplam_cekilen, yeni_sayisi, hatalar, kaynak_ozeti):
        self.tarama_aktif = False
        self.tara_btn.configure(state="normal", text="Siteleri Tara")

        dagilim = " | ".join(f"{k}: {v}" for k, v in kaynak_ozeti.items())
        mesaj = f"{dagilim}  •  Toplam {toplam_cekilen} çekildi, {yeni_sayisi} YENİ."
        if hatalar:
            mesaj += " | Not: " + " / ".join(hatalar)

        if yeni_sayisi > 0:
            windows_bildirim_gonder(
                "Staj Takip Asistanı",
                f"{yeni_sayisi} yeni staj ilanı bulundu! ({dagilim})",
            )

        self.listeyi_yenile(ozel_mesaj=mesaj)

    def listeyi_yenile(self, ozel_mesaj=None):
        sehir = self.sehir_secim.get()
        donem_modu = self.donem_secim.get()
        sekme = self.sekme_secim.get()
        filtre = self.yerel_filtre.get()
        kaynak = self.kaynak_filtre.get()
        izinli_tipler = DONEM_MODLARI.get(donem_modu)

        ilanlar = ilanlari_getir(
            sehir=sehir,
            filtre_metni=filtre,
            sekme=sekme,
            kaynak=kaynak,
            izinli_tipler=izinli_tipler,
        )

        for widget in self.liste_alani.winfo_children():
            widget.destroy()

        if ozel_mesaj:
            self.durum_etiketi.configure(text=ozel_mesaj)
        else:
            self.durum_etiketi.configure(
                text=f"{sehir} • {donem_modu} • {kaynak} • {sekme}: {len(ilanlar)} ilan."
            )

        if not ilanlar:
            ctk.CTkLabel(
                self.liste_alani,
                text=(
                    f"'{sehir}' ve '{donem_modu}' filtresinde kayıtlı ilan yok.\n"
                    "Ulusal programlar için 'Genel / Belirsiz' veya 'Tüm Türkiye' seçebilirsin."
                ),
                text_color="gray70",
                justify="center",
            ).pack(pady=40)
            return

        for ilan in ilanlar:
            self._ilan_karti_olustur(ilan)

    def _durum_degistir(self, ilan_id, hedef_durum, mevcut_durum):
        yeni = "yeni" if mevcut_durum == hedef_durum else hedef_durum
        ilan_durum_guncelle(ilan_id, yeni)
        self.listeyi_yenile()

    def _not_penceresi_ac(self, ilan):
        NotPenceresi(self, ilan, self._not_kaydet)

    def _not_kaydet(self, ilan_id, not_metni):
        ilan_not_guncelle(ilan_id, not_metni)
        self.listeyi_yenile()

    def _ilan_karti_olustur(self, ilan):
        kart = ctk.CTkFrame(self.liste_alani, corner_radius=10)
        kart.pack(fill="x", pady=5, padx=6)

        sol_kutu = ctk.CTkFrame(kart, fg_color="transparent")
        sol_kutu.pack(side="left", fill="both", expand=True, padx=14, pady=10)

        ust_satir = ctk.CTkFrame(sol_kutu, fg_color="transparent")
        ust_satir.pack(anchor="w", fill="x")

        if ilan["durum"] == "yeni" and yeni_ilan_mi(ilan.get("eklenme_tarihi")):
            ctk.CTkLabel(
                ust_satir,
                text="YENİ",
                fg_color="#d97706",
                corner_radius=6,
                padx=7,
                pady=2,
                font=("Segoe UI", 10, "bold"),
            ).pack(side="left", padx=(0, 6))

        rozet_rengi = KAYNAK_RENKLERI.get(ilan["kaynak"], "#2b7a5b")
        ctk.CTkLabel(
            ust_satir,
            text=ilan["kaynak"],
            fg_color=rozet_rengi,
            corner_radius=6,
            padx=8,
            pady=2,
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left", padx=(0, 6))

        tip = ilan.get("staj_tipi")
        if tip == "yaz":
            ctk.CTkLabel(
                ust_satir,
                text="Yaz Dönemi",
                fg_color="#0f766e",
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=(0, 6))
        elif tip == "kisa_donem":
            ctk.CTkLabel(
                ust_satir,
                text="Kısa Dönem",
                fg_color="#2b6cb0",
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=(0, 6))
        elif tip == "uzun_donem":
            ctk.CTkLabel(
                ust_satir,
                text="Uzun Dönem",
                fg_color="#4a5568",
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=(0, 6))

        if ilan["durum"] == "favori":
            ctk.CTkLabel(
                ust_satir,
                text="★ Favori",
                fg_color="#b8860b",
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=(0, 6))
        elif ilan["durum"] == "basvuruldu":
            tarih_eki = f" ({ilan['basvuru_tarihi']})" if ilan.get("basvuru_tarihi") else ""
            ctk.CTkLabel(
                ust_satir,
                text=f"✓ Başvuruldu{tarih_eki}",
                fg_color="#1f7a3f",
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left", padx=(0, 6))

        ctk.CTkLabel(
            ust_satir,
            text=ilan["baslik"],
            font=("Segoe UI", 14, "bold"),
            anchor="w",
            justify="left",
            wraplength=520,
        ).pack(side="left", fill="x")

        detay_parcalari = [ilan["sirket"], ilan["konum"]]
        if ilan["tarih"]:
            detay_parcalari.append(ilan["tarih"])
        ctk.CTkLabel(
            sol_kutu,
            text="  •  ".join(detay_parcalari),
            font=("Segoe UI", 12),
            text_color="gray75",
            anchor="w",
        ).pack(anchor="w", pady=(5, 0))

        if ilan.get("not_metni"):
            ctk.CTkLabel(
                sol_kutu,
                text=f"Not: {ilan['not_metni']}",
                font=("Segoe UI", 12, "italic"),
                text_color="#f6ad55",
                anchor="w",
                justify="left",
                wraplength=650,
            ).pack(anchor="w", pady=(3, 0))

        buton_kutu = ctk.CTkFrame(kart, fg_color="transparent")
        buton_kutu.pack(side="right", padx=12, pady=10)

        ctk.CTkButton(
            buton_kutu,
            text="İlana Git",
            width=78,
            height=30,
            command=lambda url=ilan["link"]: webbrowser.open(url),
        ).pack(side="left", padx=3)

        not_rengi = "#b7791f" if ilan.get("not_metni") else "#3a3a3a"
        ctk.CTkButton(
            buton_kutu,
            text="Not",
            width=46,
            height=30,
            fg_color=not_rengi,
            hover_color="#975a16",
            command=lambda item=ilan: self._not_penceresi_ac(item),
        ).pack(side="left", padx=3)

        if ilan["durum"] != "gizli":
            ctk.CTkButton(
                buton_kutu,
                text="★",
                width=34,
                height=30,
                fg_color="#b8860b" if ilan["durum"] == "favori" else "#3a3a3a",
                hover_color="#9a7009",
                command=lambda i=ilan["id"], d=ilan["durum"]: self._durum_degistir(
                    i, "favori", d
                ),
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                buton_kutu,
                text="✓",
                width=34,
                height=30,
                fg_color="#1f7a3f" if ilan["durum"] == "basvuruldu" else "#3a3a3a",
                hover_color="#176130",
                command=lambda i=ilan["id"], d=ilan["durum"]: self._durum_degistir(
                    i, "basvuruldu", d
                ),
            ).pack(side="left", padx=3)

            ctk.CTkButton(
                buton_kutu,
                text="✕",
                width=34,
                height=30,
                fg_color="#5c2626",
                hover_color="#7a2e2e",
                command=lambda i=ilan["id"], d=ilan["durum"]: self._durum_degistir(
                    i, "gizli", d
                ),
            ).pack(side="left", padx=3)
        else:
            ctk.CTkButton(
                buton_kutu,
                text="Geri Al",
                width=70,
                height=30,
                fg_color="#3a3a3a",
                command=lambda i=ilan["id"]: self._durum_degistir(i, "yeni", "gizli"),
            ).pack(side="left", padx=3)


if __name__ == "__main__":
    try:
        app = StajTakipApp()
        app.mainloop()
    except Exception:
        hata_logla(f"Başlatma hatası:\n{traceback.format_exc()}")
        sys.exit(1)