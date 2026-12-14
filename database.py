import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime
import requests

KLASOR = os.path.dirname(os.path.abspath(__file__))
DB_YOLU = os.path.join(KLASOR, "stajlar.db")
ENV_YOLU = os.path.join(KLASOR, ".env")


def _env_yukle():
    """Ekstra paket gerektirmeden .env dosyasındaki değişkenleri okur."""
    if not os.path.exists(ENV_YOLU):
        return
    try:
        with open(ENV_YOLU, "r", encoding="utf-8") as f:
            for satir in f:
                satir = satir.strip()
                if not satir or satir.startswith("#") or "=" not in satir:
                    continue
                anahtar, deger = satir.split("=", 1)
                anahtar = anahtar.strip()
                deger = deger.strip().strip('"').strip("'")
                if anahtar and anahtar not in os.environ:
                    os.environ[anahtar] = deger
    except Exception:
        pass


_env_yukle()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "").strip()


def bulut_aktif_mi():
    return bool(SUPABASE_URL and SUPABASE_KEY)


def _supabase_tablo_url():
    return f"{SUPABASE_URL}/rest/v1/ilanlar"


def _supabase_headers(ek_headers=None):
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    # Legacy JWT (eyJ...) anahtarı ise Bearer ekle; yeni sb_secret_ anahtarında apikey yeterli
    if SUPABASE_KEY.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    if ek_headers:
        headers.update(ek_headers)
    return headers


GENEL_KONUM_KELIMELERI = {
    "turkiye", "turkey", "genel", "tum", "belirtilmemis",
    "uzaktan", "remote", "hibrit", "hybrid", "online",
}

ILLER = {
    "adana": "Adana", "adiyaman": "Adıyaman", "afyonkarahisar": "Afyonkarahisar",
    "afyon": "Afyonkarahisar", "agri": "Ağrı", "aksaray": "Aksaray",
    "amasya": "Amasya", "ankara": "Ankara", "antalya": "Antalya",
    "ardahan": "Ardahan", "artvin": "Artvin", "aydin": "Aydın",
    "balikesir": "Balıkesir", "bartin": "Bartın", "batman": "Batman",
    "bayburt": "Bayburt", "bilecik": "Bilecik", "bingol": "Bingöl",
    "bitlis": "Bitlis", "bolu": "Bolu", "burdur": "Burdur", "bursa": "Bursa",
    "canakkale": "Çanakkale", "cankiri": "Çankırı", "corum": "Çorum",
    "denizli": "Denizli", "diyarbakir": "Diyarbakır", "duzce": "Düzce",
    "edirne": "Edirne", "elazig": "Elazığ", "erzincan": "Erzincan",
    "erzurum": "Erzurum", "eskisehir": "Eskişehir", "gaziantep": "Gaziantep",
    "giresun": "Giresun", "gumushane": "Gümüşhane", "hakkari": "Hakkari",
    "hatay": "Hatay", "igdir": "Iğdır", "isparta": "Isparta",
    "istanbul": "İstanbul", "izmir": "İzmir", "kahramanmaras": "Kahramanmaraş",
    "karabuk": "Karabük", "karaman": "Karaman", "kars": "Kars",
    "kastamonu": "Kastamonu", "kayseri": "Kayseri", "kirikkale": "Kırıkkale",
    "kirklareli": "Kırklareli", "kirsehir": "Kırşehir", "kilis": "Kilis",
    "kocaeli": "Kocaeli", "konya": "Konya", "kutahya": "Kütahya",
    "malatya": "Malatya", "manisa": "Manisa", "mardin": "Mardin",
    "mersin": "Mersin", "mugla": "Muğla", "mus": "Muş", "nevsehir": "Nevşehir",
    "nigde": "Niğde", "ordu": "Ordu", "osmaniye": "Osmaniye", "rize": "Rize",
    "sakarya": "Sakarya", "samsun": "Samsun", "siirt": "Siirt", "sinop": "Sinop",
    "sivas": "Sivas", "sanliurfa": "Şanlıurfa", "sirnak": "Şırnak",
    "tekirdag": "Tekirdağ", "tokat": "Tokat", "trabzon": "Trabzon",
    "tunceli": "Tunceli", "usak": "Uşak", "van": "Van", "yalova": "Yalova",
    "yozgat": "Yozgat", "zonguldak": "Zonguldak",
}

ILCE_IL = {
    "gebze": "Kocaeli", "dilovasi": "Kocaeli", "izmit": "Kocaeli",
    "cayirova": "Kocaeli", "golcuk": "Kocaeli",
    "corlu": "Tekirdağ", "cerkezkoy": "Tekirdağ", "kapakli": "Tekirdağ",
    "tuzla": "İstanbul", "pendik": "İstanbul", "umraniye": "İstanbul",
    "maslak": "İstanbul", "levent": "İstanbul", "besiktas": "İstanbul",
    "kadikoy": "İstanbul", "atasehir": "İstanbul", "basaksehir": "İstanbul",
    "esenyurt": "İstanbul", "sariyer": "İstanbul", "sisli": "İstanbul",
    "bornova": "İzmir", "aliaga": "İzmir", "kemalpasa": "İzmir",
    "torbali": "İzmir", "cigli": "İzmir", "buca": "İzmir", "konak": "İzmir",
    "bayrakli": "İzmir", "gaziemir": "İzmir", "menderes": "İzmir",
    "turgutlu": "Manisa", "akhisar": "Manisa", "salihli": "Manisa",
    "yunusemre": "Manisa", "sehzadeler": "Manisa",
    "pamukkale": "Denizli", "merkezefendi": "Denizli", "honaz": "Denizli",
    "cankaya": "Ankara", "ostim": "Ankara", "sincan": "Ankara", "yenimahalle": "Ankara",
    "nilufer": "Bursa", "inegol": "Bursa", "osmangazi": "Bursa", "gemlik": "Bursa",
}

TUM_SEHIR_ANAHTARLARI = set(ILLER.keys()) | set(ILCE_IL.keys())

GENEL_SIRKETLER = {
    "", "bilinmiyor", "youthall ilani", "youthall programi",
    "toptalent ilani", "toptalent programi",
}


def tr_kucult(metin):
    """Türkçe karakterleri (İ/I/ı/ş/ğ/ü/ö/ç) eşleştirme için normalize eder."""
    if not metin:
        return ""
    metin = metin.replace("İ", "i").replace("I", "i").replace("ı", "i")
    metin = metin.lower()
    for eski, yeni in [
        ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("\u0307", ""),
    ]:
        metin = metin.replace(eski, yeni)
    return metin


def sehir_bul(metin, varsayilan="Türkiye / Genel"):
    kelimeler = re.findall(r"[a-z]+", tr_kucult(metin))
    for k in kelimeler:
        if k in ILLER:
            return ILLER[k]
        if k in ILCE_IL:
            return ILCE_IL[k]
    return varsayilan


def staj_tipi_tespit(baslik, ek_metin=""):
    """İlanı 'yaz', 'kisa_donem', 'uzun_donem' veya 'belirsiz' olarak ayırır."""
    metin = tr_kucult(f"{baslik} {ek_metin}")

    yaz_ifadeler = (
        "yaz staj", "yaz donem", "yaz program", "yaz okulu", "yaz 20",
        "summer intern", "summer internship", "summer program", "summer talent",
        "summer camp", "summer school", "summer 20", "haziran", "temmuz", "agustos",
    )
    kisa_ifadeler = (
        "kisa donem", "short term", "short-term", "zorunlu staj",
        "30 is gunu", "20 is gunu", "40 is gunu", "donemlik staj",
    )
    uzun_ifadeler = (
        "uzun donem", "long term", "long-term", "part time", "part-time",
        "yari zamanli", "haftada 3", "haftada 4", "haftada 2", "kis donem",
        "yil boyu", "donem ici", "en az 3 gun", "minimum 3 gun",
        "6 aylik", "12 aylik",
    )

    if any(y in metin for y in yaz_ifadeler):
        return "yaz"
    if any(k in metin for k in kisa_ifadeler):
        return "kisa_donem"
    if any(u in metin for u in uzun_ifadeler):
        return "uzun_donem"
    return "belirsiz"


def ilan_anahtari_uret(sirket, baslik):
    s_norm = " ".join(re.findall(r"[a-z0-9]+", tr_kucult(sirket)))
    b_norm = " ".join(re.findall(r"[a-z0-9]+", tr_kucult(baslik)))
    if not b_norm or s_norm in GENEL_SIRKETLER:
        return ""
    return f"{s_norm}||{b_norm}"


def konum_genel_mi(konum):
    kelimeler = re.findall(r"[a-z]+", tr_kucult(konum))
    if not kelimeler:
        return True
    return all(k in GENEL_KONUM_KELIMELERI for k in kelimeler)


def _baglan():
    conn = sqlite3.connect(DB_YOLU, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def veritabani_hazirla():
    if bulut_aktif_mi():
        resp = requests.get(
            _supabase_tablo_url(),
            params={"select": "id", "limit": 1},
            headers=_supabase_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ilanlar (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                link TEXT UNIQUE,
                kaynak TEXT,
                baslik TEXT,
                sirket TEXT,
                konum TEXT,
                tarih TEXT,
                durum TEXT DEFAULT 'yeni',
                eklenme_tarihi TEXT,
                staj_tipi TEXT DEFAULT 'belirsiz',
                ilan_anahtari TEXT DEFAULT '',
                not_metni TEXT DEFAULT '',
                basvuru_tarihi TEXT DEFAULT ''
            )
            """
        )
        conn.commit()


def ilanlari_kaydet(ilanlar):
    if not ilanlar:
        return 0

    simdi = datetime.now().strftime("%Y-%m-%d %H:%M")

    if bulut_aktif_mi():
        # Mevcut link ve anahtarları çekip çift ilanları baştan ele
        mevcut_resp = requests.get(
            _supabase_tablo_url(),
            params={"select": "link,ilan_anahtari", "limit": 5000},
            headers=_supabase_headers(),
            timeout=15,
        )
        mevcut_resp.raise_for_status()
        mevcut_satirlar = mevcut_resp.json()
        mevcut_linkler = {r["link"] for r in mevcut_satirlar if r.get("link")}
        mevcut_anahtarlar = {
            r["ilan_anahtari"] for r in mevcut_satirlar if r.get("ilan_anahtari")
        }

        eklenecekler = []
        for ilan in ilanlar:
            link = ilan["link"]
            if link in mevcut_linkler:
                continue

            staj_tipi = ilan.get("staj_tipi") or staj_tipi_tespit(
                ilan["baslik"], ilan.get("sirket", "")
            )
            anahtar = ilan_anahtari_uret(ilan.get("sirket", ""), ilan["baslik"])
            if anahtar and anahtar in mevcut_anahtarlar:
                continue

            eklenecekler.append({
                "link": link,
                "kaynak": ilan["kaynak"],
                "baslik": ilan["baslik"],
                "sirket": ilan.get("sirket", ""),
                "konum": ilan.get("konum", "Türkiye / Genel"),
                "tarih": ilan.get("tarih", ""),
                "durum": "yeni",
                "eklenme_tarihi": simdi,
                "staj_tipi": staj_tipi,
                "ilan_anahtari": anahtar,
                "not_metni": "",
                "basvuru_tarihi": "",
            })
            mevcut_linkler.add(link)
            if anahtar:
                mevcut_anahtarlar.add(anahtar)

        if not eklenecekler:
            return 0

        kayit_resp = requests.post(
            _supabase_tablo_url(),
            params={"on_conflict": "link"},
            headers=_supabase_headers(
                {"Prefer": "resolution=ignore-duplicates,return=representation"}
            ),
            json=eklenecekler,
            timeout=20,
        )
        kayit_resp.raise_for_status()
        return len(kayit_resp.json())

    # Yerel SQLite yedek akışı
    yeni_sayisi = 0
    with closing(_baglan()) as conn:
        cursor = conn.cursor()
        mevcut_anahtarlar = {
            row["ilan_anahtari"]
            for row in cursor.execute(
                "SELECT ilan_anahtari FROM ilanlar WHERE ilan_anahtari != ''"
            ).fetchall()
        }

        for ilan in ilanlar:
            staj_tipi = ilan.get("staj_tipi") or staj_tipi_tespit(
                ilan["baslik"], ilan.get("sirket", "")
            )
            anahtar = ilan_anahtari_uret(ilan.get("sirket", ""), ilan["baslik"])
            if anahtar and anahtar in mevcut_anahtarlar:
                continue

            cursor.execute(
                """
                INSERT OR IGNORE INTO ilanlar
                (link, kaynak, baslik, sirket, konum, tarih, durum, eklenme_tarihi, staj_tipi, ilan_anahtari)
                VALUES (?, ?, ?, ?, ?, ?, 'yeni', ?, ?, ?)
                """,
                (
                    ilan["link"], ilan["kaynak"], ilan["baslik"], ilan["sirket"],
                    ilan["konum"], ilan["tarih"], simdi, staj_tipi, anahtar,
                ),
            )
            if cursor.rowcount > 0:
                yeni_sayisi += 1
                if anahtar:
                    mevcut_anahtarlar.add(anahtar)

        conn.commit()

    return yeni_sayisi


def ilan_durum_guncelle(ilan_id, yeni_durum):
    bugun = datetime.now().strftime("%d.%m.%Y") if yeni_durum == "basvuruldu" else ""

    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url(),
            params={"id": f"eq.{ilan_id}"},
            headers=_supabase_headers(),
            json={"durum": yeni_durum, "basvuru_tarihi": bugun},
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            "UPDATE ilanlar SET durum = ?, basvuru_tarihi = ? WHERE id = ?",
            (yeni_durum, bugun, ilan_id),
        )
        conn.commit()


def ilan_not_guncelle(ilan_id, not_metni):
    temiz_not = not_metni.strip()

    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url(),
            params={"id": f"eq.{ilan_id}"},
            headers=_supabase_headers(),
            json={"not_metni": temiz_not},
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            "UPDATE ilanlar SET not_metni = ? WHERE id = ?",
            (temiz_not, ilan_id),
        )
        conn.commit()


def veritabanini_temizle():
    """Favori, başvurulan ve gizlenen ilanları koruyarak diğer kayıtları temizler."""
    if bulut_aktif_mi():
        resp = requests.delete(
            _supabase_tablo_url(),
            params={"durum": "not.in.(favori,basvuruldu,gizli)"},
            headers=_supabase_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            "DELETE FROM ilanlar WHERE durum NOT IN ('favori', 'basvuruldu', 'gizli')"
        )
        conn.commit()


def ilanlari_getir(
    sehir="Tüm Türkiye",
    filtre_metni="",
    sekme="Tümü",
    kaynak="Tüm Kaynaklar",
    izinli_tipler=None,
):
    if izinli_tipler is not None and len(izinli_tipler) == 0 and sekme == "Tümü":
        return []

    if bulut_aktif_mi():
        params = {"select": "*", "order": "id.desc", "limit": 1000}
        if sekme == "Favoriler":
            params["durum"] = "eq.favori"
        elif sekme == "Başvurulanlar":
            params["durum"] = "eq.basvuruldu"
        elif sekme == "Gizlenenler":
            params["durum"] = "eq.gizli"
        else:
            params["durum"] = "neq.gizli"

        resp = requests.get(
            _supabase_tablo_url(),
            params=params,
            headers=_supabase_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        satirlar = resp.json()
    else:
        with closing(_baglan()) as conn:
            if sekme == "Favoriler":
                satirlar = conn.execute(
                    "SELECT * FROM ilanlar WHERE durum = 'favori' ORDER BY id DESC"
                ).fetchall()
            elif sekme == "Başvurulanlar":
                satirlar = conn.execute(
                    "SELECT * FROM ilanlar WHERE durum = 'basvuruldu' ORDER BY id DESC"
                ).fetchall()
            elif sekme == "Gizlenenler":
                satirlar = conn.execute(
                    "SELECT * FROM ilanlar WHERE durum = 'gizli' ORDER BY id DESC"
                ).fetchall()
            else:
                satirlar = conn.execute(
                    "SELECT * FROM ilanlar WHERE durum != 'gizli' ORDER BY id DESC"
                ).fetchall()

    sonuclar = []
    hedef_sehir = tr_kucult(sehir)
    aranan = tr_kucult(filtre_metni.strip())

    for satir in satirlar:
        ilan = dict(satir)
        tip = ilan.get("staj_tipi") or staj_tipi_tespit(ilan["baslik"], ilan["sirket"])
        ilan["staj_tipi"] = tip

        if kaynak != "Tüm Kaynaklar" and ilan["kaynak"] != kaynak:
            continue

        if izinli_tipler is not None and sekme == "Tümü" and tip not in izinli_tipler:
            continue

        if aranan:
            birlesik = tr_kucult(
                f"{ilan['baslik']} {ilan['sirket']} {ilan['konum']} {ilan.get('not_metni', '')}"
            )
            if aranan not in birlesik:
                continue

        if sehir == "Tüm Türkiye":
            sonuclar.append(ilan)
            continue

        konum_kelimeler = set(re.findall(r"[a-z]+", tr_kucult(ilan["konum"])))
        baslik_kelimeler = set(re.findall(r"[a-z]+", tr_kucult(ilan["baslik"])))
        tum_kelimeler = konum_kelimeler | baslik_kelimeler

        if sehir == "Genel / Belirsiz":
            if konum_genel_mi(ilan["konum"]) and not (baslik_kelimeler & TUM_SEHIR_ANAHTARLARI):
                sonuclar.append(ilan)
            continue

        hedef_ilceler = {
            ilce for ilce, il in ILCE_IL.items() if tr_kucult(il) == hedef_sehir
        }
        hedef_kume = {hedef_sehir} | hedef_ilceler

        if tum_kelimeler & hedef_kume:
            sonuclar.append(ilan)

    oncelik = {"yaz": 0, "kisa_donem": 1, "belirsiz": 2, "uzun_donem": 3}
    sonuclar.sort(key=lambda x: (oncelik.get(x["staj_tipi"], 2), -x["id"]))
    return sonuclar