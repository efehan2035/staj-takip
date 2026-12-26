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
from scraper import tum_ilanlari_cek, ilanlari_zenginlestir, ilan_detay_cek
from ai_analiz import ai_aktif_mi, ilanlari_ai_analiz_et
from database import (
    veritabani_hazirla,
    mevcut_linkleri_getir,
    tum_ham_ilanlari_getir,
    ilan_aciklama_getir,
    ilanlari_filtrele,
    ilanlari_kaydet,
    ilan_durum_guncelle,
    ilan_not_guncelle,
    ilan_okundu_isaretle,
    ilan_detay_guncelle,
    tumunu_okundu_yap,
    sistem_durumu_getir,
    zaman_tr_formatla,
    veritabanini_temizle,
    sehirleri_birlestir,
    staj_tipi_tespit,
    tarih_ve_sure_cikar,
    son_basvuru_cikar,
    son_basvuru_formatla,
    html_temizle,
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
    "Uzun Dönem Hariç": {"yaz", "kisa_donem", "belirsiz"},
    "Sadece Yaz Dönemi": {"yaz"},
    "Sadece Kısa Dönem": {"kisa_donem"},
    "Tüm Dönemler": {"yaz", "kisa_donem", "belirsiz", "uzun_donem"},
}

TIP_ETIKETLERI = {
    "yaz": ("Yaz Dönemi", "#0f766e"),
    "kisa_donem": ("Kısa Dönem", "#2b6cb0"),
    "uzun_donem": ("Uzun Dönem", "#4a5568"),
    "belirsiz": ("Dönem Belirsiz", "#52525b"),
}

KART_RENK_OKUNMUS = "#2b2b2b"
KART_RENK_YENI = "#1a293a"
KART_KENAR_YENI = "#f59e0b"

OTO_TARAMA_ARALIGI_MS = 2 * 60 * 60 * 1000  # 2 saat
BULUT_YENILEME_ARALIGI_MS = 10 * 60 * 1000  # 10 dakika
SAYFA_BOYUTU = 40


def hata_logla(mesaj):
    try:
        zaman = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_YOLU, "a", encoding="utf-8") as f:
            f.write(f"[{zaman}] {mesaj}\n")
    except Exception:
        pass


def ayarlari_yukle():
    varsayilan = {
        "sehir": "Tüm Türkiye",
        "donem_modu": "Uzun Dönem Hariç",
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
        varsayilan["donem_modu"] = "Uzun Dönem Hariç"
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

        ctk.CTkLabel(
            self, text="Ekstra Tarama Kelimesi (Opsiyonel)", font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=20, pady=(2, 4))

        self.ozel_kelime_kutusu = ctk.CTkEntry(
            self, placeholder_text="Ör. tedarik, lojistik, üretim, planlama...", height=34
        )
        if ayarlar.get("ozel_kelime"):
            self.ozel_kelime_kutusu.insert(0, ayarlar["ozel_kelime"])
        self.ozel_kelime_kutusu.pack(fill="x", padx=20, pady=(0, 12))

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

        self.oto_var = ctk.BooleanVar(value=ayarlar.get("oto_tara", False))
        ctk.CTkSwitch(
            self,
            text="PC açıkken de 2 saatte bir yerel tara (bulut zaten tarıyor)",
            variable=self.oto_var,
        ).pack(anchor="w", padx=20, pady=(4, 16))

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
        self.geometry("1120x760")

        veritabani_hazirla()
        self.ayarlar = ayarlari_yukle()

        self.ham_ilanlar = []
        self.filtreli_ilanlar = []
        self.gosterilen_adet = 0
        self.daha_fazla_btn = None
        self.sistem_durumu = None
        self.tarama_aktif = False
        self.yenileme_aktif = False
        self.kapaniyor = False
        self.oto_zamanlayici_id = None
        self.bulut_zamanlayici_id = None
        self.arama_zamanlayici_id = None

        self.protocol("WM_DELETE_WINDOW", self.kapat)

        # Üst Başlık Çubuğu
        ust_bar = ctk.CTkFrame(self, fg_color="transparent")
        ust_bar.pack(fill="x", padx=20, pady=(14, 6))

        ctk.CTkLabel(
            ust_bar, text="Yaz Yönetim Stajı Takip Paneli", font=("Segoe UI", 21, "bold")
        ).pack(side="left")

        self.ayarlar_btn = ctk.CTkButton(
            ust_bar,
            text="⚙ Ayarlar",
            width=92,
            height=32,
            fg_color="#333842",
            hover_color="#454c59",
            command=self.ayarlar_penceresi_ac,
        )
        self.ayarlar_btn.pack(side="right")

        self.kariyer_btn = ctk.CTkButton(
            ust_bar,
            text="Kariyer.net'te Aç",
            width=122,
            height=32,
            fg_color="#0f766e",
            hover_color="#115e59",
            command=self.kariyernet_ac,
        )
        self.kariyer_btn.pack(side="right", padx=(0, 8))

        self.yenile_btn = ctk.CTkButton(
            ust_bar,
            text="↻ Yenile",
            width=86,
            height=32,
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            command=lambda: self.buluttan_yenile(sessiz=False),
        )
        self.yenile_btn.pack(side="right", padx=(0, 8))

        self.bulut_rozet = ctk.CTkLabel(
            ust_bar,
            text="☁ Bulut bağlanıyor...",
            font=("Segoe UI", 11, "bold"),
            text_color="#94a3b8",
        )
        self.bulut_rozet.pack(side="right", padx=(0, 12))

        # 1. Satır: Arama, Şehir, Dönem ve Tara
        ana_bar = ctk.CTkFrame(self)
        ana_bar.pack(fill="x", padx=20, pady=4)

        self.yerel_filtre = ctk.CTkEntry(
            ana_bar,
            placeholder_text="İlanlarda anlık ara (şirket, pozisyon, konum, not)...",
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
        self.sehir_secim.set(self.ayarlar.get("sehir", "Tüm Türkiye"))
        self.sehir_secim.pack(side="left", padx=5, pady=10)

        self.donem_secim = ctk.CTkOptionMenu(
            ana_bar,
            values=list(DONEM_MODLARI.keys()),
            width=165,
            height=36,
            command=lambda _: self._ana_filtre_degisti(),
        )
        self.donem_secim.set(self.ayarlar.get("donem_modu", "Uzun Dönem Hariç"))
        self.donem_secim.pack(side="left", padx=5, pady=10)

        self.tara_btn = ctk.CTkButton(
            ana_bar,
            text="Siteleri Tara",
            command=self.taramayi_baslat,
            width=120,
            height=36,
            font=("Segoe UI", 13, "bold"),
        )
        self.tara_btn.pack(side="left", padx=(6, 12), pady=10)

        # 2. Satır: Sekmeler + Tümünü Okundu Yap + Kaynak filtresi
        sekme_bar = ctk.CTkFrame(self, fg_color="transparent")
        sekme_bar.pack(fill="x", padx=20, pady=(6, 2))

        self.sekme_secim = ctk.CTkSegmentedButton(
            sekme_bar,
            values=["Tümü", "Favoriler", "Başvurulanlar", "Gizlenenler"],
            command=lambda _: self.listeyi_ciz(),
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
            command=lambda _: self.listeyi_ciz(),
        )
        self.kaynak_filtre.set("Tüm Kaynaklar")
        self.kaynak_filtre.pack(side="right")

        self.okundu_btn = ctk.CTkButton(
            sekme_bar,
            text="✓ Tümünü Okundu Yap",
            width=150,
            height=30,
            fg_color="#334155",
            hover_color="#475569",
            command=self._tumunu_okundu_isaretle,
        )
        self.okundu_btn.pack(side="right", padx=(0, 8))

        # Durum satırı
        self.durum_etiketi = ctk.CTkLabel(
            self,
            text="Buluttan güncel ilanlar alınıyor...",
            text_color="gray75",
            wraplength=1060,
        )
        self.durum_etiketi.pack(pady=(6, 4))

        # İlan listesi
        self.liste_alani = ctk.CTkScrollableFrame(self)
        self.liste_alani.pack(pady=(2, 16), padx=20, fill="both", expand=True)

        self._oto_taramayi_uygula()
        self.buluttan_yenile(sessiz=False)
        self._bulut_yenileme_planla()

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
        self.listeyi_ciz()

    def _oto_taramayi_uygula(self):
        if self.oto_zamanlayici_id:
            try:
                self.after_cancel(self.oto_zamanlayici_id)
            except Exception:
                pass
            self.oto_zamanlayici_id = None

        if self.ayarlar.get("oto_tara"):
            self.oto_zamanlayici_id = self.after(
                OTO_TARAMA_ARALIGI_MS, self._oto_tarama_tetikle
            )

    def _oto_tarama_tetikle(self):
        if self.kapaniyor or not self.ayarlar.get("oto_tara"):
            return
        if not self.tarama_aktif:
            self.taramayi_baslat()
        self.oto_zamanlayici_id = self.after(
            OTO_TARAMA_ARALIGI_MS, self._oto_tarama_tetikle
        )

    def _bulut_yenileme_planla(self):
        if self.kapaniyor:
            return
        self.bulut_zamanlayici_id = self.after(
            BULUT_YENILEME_ARALIGI_MS, self._periyodik_bulut_yenile
        )

    def _periyodik_bulut_yenile(self):
        if self.kapaniyor:
            return
        if not self.tarama_aktif and not self.yenileme_aktif:
            self.buluttan_yenile(sessiz=True)
        self._bulut_yenileme_planla()

    def kapat(self):
        self.kapaniyor = True
        self.ayarlari_kaydet()
        for zid in (self.oto_zamanlayici_id, self.bulut_zamanlayici_id, self.arama_zamanlayici_id):
            if zid:
                try:
                    self.after_cancel(zid)
                except Exception:
                    pass
        self.destroy()

    def _arama_gecikmeli_yenile(self, event=None):
        if self.arama_zamanlayici_id:
            self.after_cancel(self.arama_zamanlayici_id)
        self.arama_zamanlayici_id = self.after(180, self.listeyi_ciz)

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
        self.buluttan_yenile(
            sessiz=False,
            ozel_mesaj="Favori, başvurulan ve gizlenenler hariç diğer kayıtlar temizlendi.",
        )

    def buluttan_yenile(self, sessiz=False, ozel_mesaj=None):
        if self.yenileme_aktif:
            return
        self.yenileme_aktif = True
        if not sessiz:
            self.yenile_btn.configure(state="disabled", text="...")

        def is_parcacigi():
            try:
                yeni_liste = tum_ham_ilanlari_getir()
                durum = sistem_durumu_getir()
                if not self.kapaniyor:
                    self.after(
                        0,
                        lambda: self._bulut_yenileme_bitti(
                            yeni_liste, durum, sessiz, ozel_mesaj
                        ),
                    )
            except Exception as e:
                hata_logla(f"Bulut yenileme hatası: {e}")
                if not self.kapaniyor:
                    self.after(0, lambda err=str(e): self._bulut_yenileme_hata(err))

        threading.Thread(target=is_parcacigi, daemon=True).start()

    def _bulut_yenileme_bitti(self, yeni_liste, durum, sessiz, ozel_mesaj):
        self.yenileme_aktif = False
        self.yenile_btn.configure(state="normal", text="↻ Yenile")

        eski_aciklamalar = {
            i["id"]: i.get("aciklama", "")
            for i in self.ham_ilanlar
            if i.get("_aciklama_yuklendi")
            and i.get("aciklama")
            and not i["aciklama"].startswith("Açıklama metni kaynaktan otomatik okunamadı")
        }
        for ilan in yeni_liste:
            if ilan["id"] in eski_aciklamalar:
                ilan["aciklama"] = eski_aciklamalar[ilan["id"]]
                ilan["_aciklama_yuklendi"] = True

        eski_id_sayisi = len(self.ham_ilanlar)
        self.ham_ilanlar = yeni_liste
        self.sistem_durumu = durum
        self._bulut_rozetini_guncelle()

        if sessiz and len(yeni_liste) == eski_id_sayisi and not ozel_mesaj:
            return
        self.listeyi_ciz(ozel_mesaj=ozel_mesaj)

    def _bulut_yenileme_hata(self, err):
        self.yenileme_aktif = False
        self.yenile_btn.configure(state="normal", text="↻ Yenile")
        self.durum_etiketi.configure(text=f"Buluttan veri alınamadı: {err}")

    def _okunmamis_sayisi(self):
        return sum(
            1
            for i in self.ham_ilanlar
            if i.get("durum") != "gizli" and not i.get("okundu", True)
        )

    def _bulut_rozetini_guncelle(self):
        okunmamis = self._okunmamis_sayisi()
        parcalar = []

        if self.sistem_durumu and self.sistem_durumu.get("son_bulut_tarama"):
            saat = zaman_tr_formatla(self.sistem_durumu["son_bulut_tarama"])
            son_yeni = self.sistem_durumu.get("son_yeni_sayisi", 0)
            parcalar.append(f"☁ Bulut: {saat} (+{son_yeni} yeni)")
        else:
            parcalar.append("☁ Bulut aktif")

        if okunmamis > 0:
            parcalar.append(f"{okunmamis} okunmamış")
            self.bulut_rozet.configure(text="  •  ".join(parcalar), text_color="#fbbf24")
            self.okundu_btn.configure(state="normal", fg_color="#b45309", hover_color="#92400e")
        else:
            self.bulut_rozet.configure(text="  •  ".join(parcalar), text_color="#4ade80")
            self.okundu_btn.configure(state="disabled", fg_color="#2a2f3a")

    def _tumunu_okundu_isaretle(self):
        for ilan in self.ham_ilanlar:
            ilan["okundu"] = True
        self._bulut_rozetini_guncelle()
        self.listeyi_ciz()
        threading.Thread(target=tumunu_okundu_yap, daemon=True).start()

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
            mevcut_linkler = mevcut_linkleri_getir()
            ilanlar, hatalar, kaynak_ozeti = tum_ilanlari_cek(
                kelimeler,
                sehir,
                secili_kaynaklar=secili_kaynaklar,
                ilerleme_callback=self._ilerleme_guncelle,
            )
            ilanlari_zenginlestir(
                ilanlar,
                mevcut_linkler=mevcut_linkler,
                max_detay=20,
                ilerleme_callback=self._ilerleme_guncelle,
            )
            if ai_aktif_mi():
                ilanlari_ai_analiz_et(
                    ilanlar,
                    mevcut_linkler=mevcut_linkler,
                    max_analiz=10,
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

        self.buluttan_yenile(sessiz=False, ozel_mesaj=mesaj)

    def listeyi_ciz(self, ozel_mesaj=None, koru_adet=False):
        sehir = self.sehir_secim.get()
        donem_modu = self.donem_secim.get()
        sekme = self.sekme_secim.get()
        filtre = self.yerel_filtre.get()
        kaynak = self.kaynak_filtre.get()
        izinli_tipler = DONEM_MODLARI.get(donem_modu)

        ilanlar = ilanlari_filtrele(
            self.ham_ilanlar,
            sehir=sehir,
            filtre_metni=filtre,
            sekme=sekme,
            kaynak=kaynak,
            izinli_tipler=izinli_tipler,
        )

        hedef_adet = max(SAYFA_BOYUTU, self.gosterilen_adet) if koru_adet else SAYFA_BOYUTU
        self.filtreli_ilanlar = ilanlar
        self.gosterilen_adet = 0
        self.daha_fazla_btn = None

        for widget in self.liste_alani.winfo_children():
            widget.destroy()

        if not koru_adet:
            try:
                self.liste_alani._parent_canvas.yview_moveto(0)
            except Exception:
                pass

        self._bulut_rozetini_guncelle()

        if ozel_mesaj:
            self.durum_etiketi.configure(text=ozel_mesaj)
        else:
            okunmamis_gosterilen = sum(1 for i in ilanlar if not i.get("okundu", True))
            ek = f" ({okunmamis_gosterilen} okunmamış)" if okunmamis_gosterilen else ""
            self.durum_etiketi.configure(
                text=f"{sehir} • {donem_modu} • {kaynak} • {sekme}: {len(ilanlar)} ilan{ek}  (Detay için karta tıkla)"
            )

        if not ilanlar:
            ctk.CTkLabel(
                self.liste_alani,
                text=(
                    f"'{sehir}' ve '{donem_modu}' filtresinde kayıtlı ilan yok.\n"
                    "Başlığında 'yaz' geçmeyen ilanlar için 'Uzun Dönem Hariç' veya 'Tüm Türkiye' seçebilirsin."
                ),
                text_color="gray70",
                justify="center",
            ).pack(pady=40)
            return

        self._sonraki_sayfayi_yukle(adet=hedef_adet)

    def _sonraki_sayfayi_yukle(self, adet=SAYFA_BOYUTU):
        if self.daha_fazla_btn is not None and self.daha_fazla_btn.winfo_exists():
            self.daha_fazla_btn.destroy()
        self.daha_fazla_btn = None

        baslangic = self.gosterilen_adet
        bitis = min(baslangic + adet, len(self.filtreli_ilanlar))
        for ilan in self.filtreli_ilanlar[baslangic:bitis]:
            self._ilan_karti_olustur(ilan)
        self.gosterilen_adet = bitis

        kalan = len(self.filtreli_ilanlar) - self.gosterilen_adet
        if kalan > 0:
            sonraki = min(SAYFA_BOYUTU, kalan)
            self.daha_fazla_btn = ctk.CTkButton(
                self.liste_alani,
                text=f"Daha Fazla Göster (+{sonraki} / kalan {kalan} ilan)",
                height=38,
                fg_color="#1e293b",
                hover_color="#334155",
                command=lambda: self._sonraki_sayfayi_yukle(SAYFA_BOYUTU),
            )
            self.daha_fazla_btn.pack(fill="x", padx=6, pady=(10, 14))

    def _durum_degistir(self, ilan_id, hedef_durum, mevcut_durum):
        yeni = "yeni" if mevcut_durum == hedef_durum else hedef_durum
        bugun = datetime.now().strftime("%d.%m.%Y") if yeni == "basvuruldu" else ""
        for item in self.ham_ilanlar:
            if item["id"] == ilan_id:
                item["durum"] = yeni
                item["basvuru_tarihi"] = bugun
                item["okundu"] = True
                break
        self.listeyi_ciz(koru_adet=True)
        threading.Thread(
            target=ilan_durum_guncelle, args=(ilan_id, yeni), daemon=True
        ).start()

    def _not_penceresi_ac(self, ilan):
        NotPenceresi(self, ilan, self._not_kaydet)

    def _not_kaydet(self, ilan_id, not_metni):
        for item in self.ham_ilanlar:
            if item["id"] == ilan_id:
                item["not_metni"] = not_metni.strip()
                break
        self.listeyi_ciz(koru_adet=True)
        threading.Thread(
            target=ilan_not_guncelle, args=(ilan_id, not_metni), daemon=True
        ).start()

    def _ilan_karti_olustur(self, ilan):
        okunmamis = not ilan.get("okundu", True)
        kart = ctk.CTkFrame(
            self.liste_alani,
            corner_radius=10,
            fg_color=KART_RENK_YENI if okunmamis else KART_RENK_OKUNMUS,
            border_width=2 if okunmamis else 0,
            border_color=KART_KENAR_YENI if okunmamis else KART_RENK_OKUNMUS,
        )
        kart.pack(fill="x", pady=5, padx=6)

        # Üst özet satırı
        ust_govde = ctk.CTkFrame(kart, fg_color="transparent")
        ust_govde.pack(fill="x")

        sol_kutu = ctk.CTkFrame(ust_govde, fg_color="transparent", cursor="hand2")
        sol_kutu.pack(side="left", fill="both", expand=True, padx=14, pady=10)

        ust_satir = ctk.CTkFrame(sol_kutu, fg_color="transparent")
        ust_satir.pack(anchor="w", fill="x")

        ok_etiket = ctk.CTkLabel(
            ust_satir,
            text="▸",
            font=("Segoe UI", 14, "bold"),
            text_color="#94a3b8",
            width=16,
            cursor="hand2",
        )
        ok_etiket.pack(side="left", padx=(0, 6))

        yeni_rozet = None
        if okunmamis:
            yeni_rozet = ctk.CTkLabel(
                ust_satir,
                text="YENİ",
                fg_color="#d97706",
                corner_radius=6,
                padx=7,
                pady=2,
                font=("Segoe UI", 10, "bold"),
                cursor="hand2",
            )
            yeni_rozet.pack(side="left", padx=(0, 6))

        rozet_rengi = KAYNAK_RENKLERI.get(ilan["kaynak"], "#2b7a5b")
        ctk.CTkLabel(
            ust_satir,
            text=ilan["kaynak"],
            fg_color=rozet_rengi,
            corner_radius=6,
            padx=8,
            pady=2,
            font=("Segoe UI", 11, "bold"),
            cursor="hand2",
        ).pack(side="left", padx=(0, 6))

        tip = ilan.get("staj_tipi", "belirsiz")
        tip_yazi, tip_renk = TIP_ETIKETLERI.get(tip, ("Dönem Belirsiz", "#52525b"))
        tip_rozet = ctk.CTkLabel(
            ust_satir,
            text=tip_yazi,
            fg_color=tip_renk,
            corner_radius=6,
            padx=8,
            pady=2,
            font=("Segoe UI", 11, "bold"),
            cursor="hand2",
        )
        tip_rozet.pack(side="left", padx=(0, 6))

        ai_puan = ilan.get("ai_puan")
        if ai_puan is not None:
            puan_renk = "#059669" if ai_puan >= 8 else ("#b45309" if ai_puan >= 5 else "#475569")
            ctk.CTkLabel(
                ust_satir,
                text=f"🎯 {ai_puan}/10",
                fg_color=puan_renk,
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
                cursor="hand2",
            ).pack(side="left", padx=(0, 6))

        son_basvuru_etiket = son_basvuru_formatla(ilan.get("son_basvuru_tarihi"))
        if son_basvuru_etiket:
            if "Bugün" in son_basvuru_etiket or "Yarın" in son_basvuru_etiket:
                tarih_renk = "#b91c1c"
            elif "Süresi doldu" in son_basvuru_etiket:
                tarih_renk = "#3f3f46"
            else:
                tarih_renk = "#0369a1"
            ctk.CTkLabel(
                ust_satir,
                text=f"⏳ {son_basvuru_etiket}",
                fg_color=tarih_renk,
                corner_radius=6,
                padx=8,
                pady=2,
                font=("Segoe UI", 11, "bold"),
                cursor="hand2",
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
                cursor="hand2",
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
                cursor="hand2",
            ).pack(side="left", padx=(0, 6))

        ctk.CTkLabel(
            ust_satir,
            text=ilan["baslik"],
            font=("Segoe UI", 14, "bold"),
            anchor="w",
            justify="left",
            wraplength=500,
            cursor="hand2",
        ).pack(side="left", fill="x")

        detay_parcalari = [ilan["sirket"], ilan["konum"]]
        if ilan.get("tarih"):
            detay_parcalari.append(ilan["tarih"])
        alt_bilgi_etiket = ctk.CTkLabel(
            sol_kutu,
            text="  •  ".join(detay_parcalari),
            font=("Segoe UI", 12),
            text_color="gray75",
            anchor="w",
            cursor="hand2",
        )
        alt_bilgi_etiket.pack(anchor="w", padx=(22, 0), pady=(5, 0))

        if ilan.get("ai_ozet"):
            ctk.CTkLabel(
                sol_kutu,
                text=f"✨ {ilan['ai_ozet']}",
                font=("Segoe UI", 12),
                text_color="#cbd5e1",
                anchor="w",
                justify="left",
                wraplength=760,
                cursor="hand2",
            ).pack(anchor="w", padx=(22, 0), pady=(4, 0))

        if ilan.get("not_metni"):
            ctk.CTkLabel(
                sol_kutu,
                text=f"Not: {ilan['not_metni']}",
                font=("Segoe UI", 12, "italic"),
                text_color="#f6ad55",
                anchor="w",
                justify="left",
                wraplength=650,
                cursor="hand2",
            ).pack(anchor="w", padx=(22, 0), pady=(3, 0))

        # Aşağı açılan detay alanı (başlangıçta gizli)
        detay_kutu = ctk.CTkFrame(kart, fg_color="#1f232b", corner_radius=8)

        # Açıklamanın üstündeki yapılandırılmış özet bilgi kutusu
        ozet_kutu = ctk.CTkFrame(
            detay_kutu,
            fg_color="#161b22",
            corner_radius=8,
            border_width=1,
            border_color="#2d3748",
        )
        ozet_kutu.pack(fill="x", padx=12, pady=(12, 8))

        bilgi_sehir = ctk.CTkLabel(
            ozet_kutu,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color="#93c5fd",
            anchor="w",
            justify="left",
            wraplength=920,
        )
        bilgi_sehir.pack(anchor="w", padx=12, pady=(8, 2))

        bilgi_tarih = ctk.CTkLabel(
            ozet_kutu,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color="#fcd34d",
            anchor="w",
            justify="left",
            wraplength=920,
        )
        bilgi_tarih.pack(anchor="w", padx=12, pady=2)

        bilgi_meta = ctk.CTkLabel(
            ozet_kutu,
            text="",
            font=("Segoe UI", 11),
            text_color="#94a3b8",
            anchor="w",
            justify="left",
            wraplength=920,
        )
        bilgi_meta.pack(anchor="w", padx=12, pady=(2, 8))

        ctk.CTkLabel(
            detay_kutu,
            text="İlan Açıklaması",
            font=("Segoe UI", 12, "bold"),
            text_color="#cbd5e1",
            anchor="w",
        ).pack(anchor="w", padx=14, pady=(4, 4))

        detay_metin_etiket = ctk.CTkLabel(
            detay_kutu,
            text="",
            font=("Segoe UI", 12),
            text_color="#e2e8f0",
            anchor="w",
            justify="left",
            wraplength=920,
        )
        detay_metin_etiket.pack(anchor="w", padx=14, pady=(0, 14))

        durum_sozluk = {"acik": False, "cekiliyor": False, "yukleniyor": False}

        def okundu_yap():
            if not ilan.get("okundu", True):
                ilan["okundu"] = True
                kart.configure(fg_color=KART_RENK_OKUNMUS, border_width=0)
                if yeni_rozet is not None and yeni_rozet.winfo_exists():
                    yeni_rozet.destroy()
                self._bulut_rozetini_guncelle()
                threading.Thread(
                    target=ilan_okundu_isaretle, args=(ilan["id"], True), daemon=True
                ).start()

        def arayuz_detay_guncelle():
            if not kart.winfo_exists():
                return
            detay_icerigini_yaz()
            y_tip_ad, y_tip_renk = TIP_ETIKETLERI.get(
                ilan.get("staj_tipi"), ("Dönem Belirsiz", "#52525b")
            )
            tip_rozet.configure(text=y_tip_ad, fg_color=y_tip_renk)
            parcalar = [ilan["sirket"], ilan["konum"]]
            if ilan.get("tarih"):
                parcalar.append(ilan["tarih"])
            alt_bilgi_etiket.configure(text="  •  ".join(parcalar))

        def detay_icerigini_yaz():
            eklenme = ilan.get("eklenme_tarihi") or "-"
            tip_ad = TIP_ETIKETLERI.get(ilan.get("staj_tipi"), ("Dönem Belirsiz", ""))[0]

            if not ilan.get("_aciklama_yuklendi") and durum_sozluk["yukleniyor"]:
                bilgi_sehir.configure(text=f"📍 Şehirler:  {ilan['konum']}")
                bilgi_tarih.configure(text="📅 Tarih / Süre:  Yükleniyor...")
                bilgi_meta.configure(
                    text=f"🗓️ Dönem: {tip_ad}   •   Sisteme Eklenme: {eklenme}"
                )
                detay_metin_etiket.configure(
                    text="İlan açıklaması veritabanından yükleniyor..."
                )
                return

            aciklama = html_temizle(ilan.get("aciklama") or "")
            ilan["aciklama"] = aciklama

            tarih_araligi = tarih_ve_sure_cikar(aciklama, ilan["baslik"])
            son_basvuru = son_basvuru_cikar(
                aciklama,
                ilan.get("tarih", ""),
                son_basvuru_tarihi=ilan.get("son_basvuru_tarihi", ""),
            )

            bilgi_sehir.configure(text=f"📍 Şehirler:  {ilan['konum']}")
            bilgi_tarih.configure(text=f"📅 Tarih / Süre:  {tarih_araligi}")
            bilgi_meta.configure(
                text=f"🗓️ Dönem: {tip_ad}   •   ⏳ İlan / Başvuru: {son_basvuru}   •   Sisteme Eklenme: {eklenme}"
            )

            if aciklama:
                if len(aciklama) > 3200:
                    gosterilecek = (
                        aciklama[:3200].rsplit(" ", 1)[0]
                        + "...\n\n(Devamı için sağdaki 'İlana Git' butonunu kullanabilirsin)"
                    )
                else:
                    gosterilecek = aciklama
                detay_metin_etiket.configure(text=gosterilecek)
            elif durum_sozluk["cekiliyor"]:
                detay_metin_etiket.configure(
                    text="İlan açıklaması kaynaktan çekiliyor, lütfen 2-3 saniye bekle..."
                )
            else:
                detay_metin_etiket.configure(
                    text="İlan açıklaması bulunamadı; detaylar için 'İlana Git' butonunu kullanabilirsin."
                )

        def canli_detay_cek():
            if durum_sozluk["cekiliyor"]:
                return
            durum_sozluk["cekiliyor"] = True
            detay_icerigini_yaz()

            def is_parcacigi():
                try:
                    aciklama = html_temizle(ilan_detay_cek(ilan["link"], playwright_izin=True))
                    if aciklama:
                        yeni_konum = sehirleri_birlestir(
                            ilan.get("konum", ""), ilan["baslik"], aciklama
                        )
                        yeni_tip = staj_tipi_tespit(
                            ilan["baslik"], ilan.get("sirket", ""), aciklama
                        )
                        ilan["aciklama"] = aciklama
                        ilan["konum"] = yeni_konum
                        ilan["staj_tipi"] = yeni_tip
                        ilan["_aciklama_yuklendi"] = True
                        ilan_detay_guncelle(
                            ilan["id"], aciklama, konum=yeni_konum, staj_tipi=yeni_tip
                        )
                    else:
                        ilan["aciklama"] = (
                            "Açıklama metni kaynaktan otomatik okunamadı; "
                            "detayları görmek için 'İlana Git' butonunu kullanabilirsin."
                        )
                        ilan["_aciklama_yuklendi"] = True
                        ilan_detay_guncelle(ilan["id"], ilan["aciklama"])
                except Exception as e:
                    hata_logla(f"Canlı detay hatası: {e}")
                    ilan["aciklama"] = "Detay çekilirken geçici bir hata oluştu."
                finally:
                    durum_sozluk["cekiliyor"] = False

                if not self.kapaniyor:
                    self.after(0, arayuz_detay_guncelle)

            threading.Thread(target=is_parcacigi, daemon=True).start()

        def veritabanindan_aciklama_yukle():
            if durum_sozluk["yukleniyor"] or durum_sozluk["cekiliyor"]:
                return
            durum_sozluk["yukleniyor"] = True
            detay_icerigini_yaz()

            def is_parcacigi():
                canli_gerekli = False
                hata_mesaji = None
                try:
                    temiz, kirli = ilan_aciklama_getir(ilan["id"])
                    if temiz:
                        ilan["_aciklama_yuklendi"] = True
                        yeni_konum = sehirleri_birlestir(
                            ilan.get("konum", ""), ilan["baslik"], temiz
                        )
                        yeni_tip = staj_tipi_tespit(
                            ilan["baslik"], ilan.get("sirket", ""), temiz
                        )
                        ilan["aciklama"] = temiz
                        ilan["konum"] = yeni_konum
                        ilan["staj_tipi"] = yeni_tip
                        if kirli:
                            ilan_detay_guncelle(
                                ilan["id"], temiz, konum=yeni_konum, staj_tipi=yeni_tip
                            )
                    else:
                        canli_gerekli = True
                except Exception as e:
                    hata_logla(f"Açıklama lazy-load hatası (id={ilan['id']}): {e}")
                    ilan["_aciklama_yuklendi"] = False
                    hata_mesaji = "Açıklama yüklenirken bağlantı hatası oluştu; kartı kapatıp tekrar açabilirsin."
                finally:
                    durum_sozluk["yukleniyor"] = False

                def tamamlandi():
                    if not kart.winfo_exists():
                        return
                    if hata_mesaji:
                        detay_metin_etiket.configure(text=hata_mesaji)
                        return
                    if canli_gerekli:
                        canli_detay_cek()
                    else:
                        arayuz_detay_guncelle()

                if not self.kapaniyor:
                    self.after(0, tamamlandi)

            threading.Thread(target=is_parcacigi, daemon=True).start()

        def kart_tiklandi(event=None):
            okundu_yap()
            if durum_sozluk["acik"]:
                detay_kutu.pack_forget()
                ok_etiket.configure(text="▸")
                durum_sozluk["acik"] = False
            else:
                detay_kutu.pack(fill="x", padx=14, pady=(0, 12))
                ok_etiket.configure(text="▾")
                durum_sozluk["acik"] = True

                if not ilan.get("_aciklama_yuklendi"):
                    veritabanindan_aciklama_yukle()
                else:
                    detay_icerigini_yaz()
                    if ilan.get("_html_kirli"):
                        ilan["_html_kirli"] = False
                        threading.Thread(
                            target=ilan_detay_guncelle,
                            args=(ilan["id"], ilan["aciklama"]),
                            kwargs={"konum": ilan["konum"], "staj_tipi": ilan["staj_tipi"]},
                            daemon=True,
                        ).start()
                    elif not (ilan.get("aciklama") or "").strip():
                        canli_detay_cek()

        def tiklama_bagla_ozyinelemeli(widget):
            widget.bind("<Button-1>", kart_tiklandi)
            for cocuk in widget.winfo_children():
                tiklama_bagla_ozyinelemeli(cocuk)

        tiklama_bagla_ozyinelemeli(sol_kutu)

        # Sağ aksiyon butonları
        buton_kutu = ctk.CTkFrame(ust_govde, fg_color="transparent")
        buton_kutu.pack(side="right", padx=12, pady=10)

        def linke_git(url=ilan["link"]):
            okundu_yap()
            webbrowser.open(url)

        ctk.CTkButton(
            buton_kutu,
            text="İlana Git",
            width=78,
            height=30,
            command=linke_git,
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