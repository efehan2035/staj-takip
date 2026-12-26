import html as html_lib
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone, timedelta
import requests

KLASOR = os.path.dirname(os.path.abspath(__file__))
DB_YOLU = os.path.join(KLASOR, "stajlar.db")
ENV_YOLU = os.path.join(KLASOR, ".env")
TR_SAAT_DILIMI = timezone(timedelta(hours=3))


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


def _supabase_tablo_url(tablo="ilanlar"):
    return f"{SUPABASE_URL}/rest/v1/{tablo}"


def _supabase_headers(ek_headers=None):
    headers = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
    }
    if SUPABASE_KEY.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {SUPABASE_KEY}"
    if ek_headers:
        headers.update(ek_headers)
    return headers


GENEL_KONUM_KELIMELERI = {
    "turkiye", "turkey", "genel", "tum", "belirtilmemis",
    "uzaktan", "remote", "hibrit", "hybrid", "online", "coklu", "sehir",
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

BELIRSIZ_SEHIR_KELIMELERI = {"van", "aydin", "agri", "ordu", "batman", "mus", "kars", "bolu"}
TUM_SEHIR_ANAHTARLARI = set(ILLER.keys()) | set(ILCE_IL.keys())

GENEL_SIRKETLER = {
    "", "bilinmiyor", "youthall ilani", "youthall programi",
    "toptalent ilani", "toptalent programi",
}

HTML_KIRLI_REGEX = re.compile(
    r"<(?:p|br|strong|b|em|i|ul|ol|li|div|span|h[1-6]|a)\b|&(?:amp|lt|gt|nbsp|quot);",
    flags=re.IGNORECASE,
)

AYLAR_REGEX = (
    r"(?:ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|"
    r"ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik|"
    r"january|february|march|april|may|june|july|august|september|"
    r"october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)

AYLAR_ARALIK_REGEX = (
    r"(?:ocak|şubat|subat|mart|nisan|mayıs|mayis|haziran|temmuz|"
    r"ağustos|agustos|eylül|eylul|ekim|kasım|kasim|aralık|aralik|"
    r"january|february|march|april|june|july|august|september|"
    r"october|november|december)"
)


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


def html_kirli_mi(metin):
    return bool(metin and HTML_KIRLI_REGEX.search(metin))


def html_temizle(ham_metin, max_uzunluk=3500):
    """Çift kodlu (&lt;p&gt;, &amp;) dahil tüm HTML etiketlerini temizleyip okunaklı metne çevirir."""
    if not ham_metin:
        return ""

    metin = str(ham_metin)
    for _ in range(3):
        cozulmus = html_lib.unescape(metin)
        if cozulmus == metin:
            break
        metin = cozulmus

    if "<" in metin and ">" in metin:
        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(metin, "html.parser")
            for tag in soup.find_all(["script", "style", "noscript"]):
                tag.decompose()
            for br in soup.find_all("br"):
                br.replace_with("\n")
            for li in soup.find_all("li"):
                if not li.parent:
                    continue
                ic = " ".join(li.get_text(" ", strip=True).split())
                li.replace_with(f"\n• {ic}\n" if ic else "\n")
            for blok in soup.find_all(
                ["p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "tr"]
            ):
                if blok.parent:
                    blok.insert_before("\n")
                    blok.insert_after("\n")
            metin = soup.get_text(" ")
        except Exception:
            metin = re.sub(r"<br\s*/?>", "\n", metin, flags=re.IGNORECASE)
            metin = re.sub(r"</?li[^>]*>", "\n• ", metin, flags=re.IGNORECASE)
            metin = re.sub(r"</?(p|div|ul|ol|h[1-6])[^>]*>", "\n", metin, flags=re.IGNORECASE)
            metin = re.sub(r"<[^>]+>", " ", metin)

    gurultu = {
        "daha fazla goster", "daha az goster", "show more", "show less",
        "basvur", "hemen basvur", "hizli basvuru", "kaydet", "paylas",
    }
    satirlar = []
    onceki = ""
    for s in metin.splitlines():
        temiz = " ".join(s.split()).strip()
        temiz = re.sub(r"\s+([.,;:!?])", r"\1", temiz)
        if temiz in {"•", "-", "*"}:
            continue
        if not temiz:
            if satirlar and satirlar[-1] != "":
                satirlar.append("")
            continue
        if tr_kucult(temiz) in gurultu:
            continue
        if temiz == onceki:
            continue
        satirlar.append(temiz)
        onceki = temiz

    sonuc = "\n".join(satirlar).strip()
    sonuc = re.sub(r"\n{3,}", "\n\n", sonuc)
    if len(sonuc) > max_uzunluk:
        sonuc = sonuc[:max_uzunluk].rsplit(" ", 1)[0] + "..."
    return sonuc


def tarih_ve_sure_cikar(aciklama, baslik=""):
    """İlan açıklamasından staj tarih aralığını ve süresini otomatik çıkarır."""
    metin = html_temizle(aciklama or "", max_uzunluk=6000)
    tarih_bulunan = ""

    # 1. Açıkça etiketlenmiş tarih satırları (Internship Dates:, Staj Tarihleri:, vb.)
    etiket_m = re.search(
        r"(?:internship\s+dates?|program\s+dates?|staj\s+tarih(?:i|leri)?|"
        r"program\s+tarih(?:i|leri)?|dönem\s+tarih(?:i|leri)?|start\s+date|"
        r"başlangıç\s+tarihi)\s*[:：\-]\s*([^\n]{4,80})",
        metin,
        flags=re.IGNORECASE,
    )
    if etiket_m:
        aday = etiket_m.group(1).strip()
        aday = re.split(r"\s{2,}|\s*[|•]\s*", aday)[0].strip(" .,-;")
        if len(aday) >= 4:
            tarih_bulunan = aday

    # 2. Gün + Ay - Gün + Ay aralığı (July 19th - August 27th, 2027 veya 19 Temmuz - 27 Ağustos 2027)
    if not tarih_bulunan:
        desenler = [
            rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{AYLAR_REGEX}(?:\s*,?\s*20\d{{2}})?\s*(?:-|–|—|to|ile)\s*\d{{1,2}}(?:st|nd|rd|th)?\s+{AYLAR_REGEX}(?:\s*,?\s*20\d{{2}})?\b",
            rf"\b{AYLAR_REGEX}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*20\d{{2}})?\s*(?:-|–|—|to|ile)\s*{AYLAR_REGEX}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*20\d{{2}})?\b",
            r"\b\d{1,2}[./]\d{1,2}[./]20\d{2}\s*(?:-|–|—)\s*\d{1,2}[./]\d{1,2}[./]20\d{2}\b",
            rf"\b{AYLAR_ARALIK_REGEX}\s*(?:-|–|—|/|to|ile)\s*{AYLAR_ARALIK_REGEX}(?:\s*20\d{{2}})?\b",
        ]
        for desen in desenler:
            m = re.search(desen, metin, flags=re.IGNORECASE)
            if m:
                tarih_bulunan = " ".join(m.group(0).split())
                break

    # 3. Süre bilgisi (6-week, 8 hafta, 20 iş günü, 2 ay, 6 months)
    sure_m = re.search(
        r"\b(\d{1,2}(?:\s*(?:-|–)\s*\d{1,2})?\s*(?:-|–)?\s*"
        r"(?:hafta(?:lık|lik)?|weeks?|iş\s*günü|is\s*gunu|ay(?:lık|lik)?|months?))\b",
        metin,
        flags=re.IGNORECASE,
    )
    sure_bulunan = " ".join(sure_m.group(1).split()) if sure_m else ""

    parcalar = []
    if tarih_bulunan:
        parcalar.append(tarih_bulunan)
    if sure_bulunan and sure_bulunan.lower() not in tarih_bulunan.lower():
        parcalar.append(sure_bulunan)

    if parcalar:
        return "  •  ".join(parcalar)

    # Açıklamada kesin tarih yoksa başlıkta yıl/yaz geçiyorsa onu belirt
    yil_m = re.search(r"\b(202\d)\b", f"{baslik} {metin[:400]}")
    if yil_m and any(w in tr_kucult(baslik) for w in ("yaz", "summer")):
        return f"Yaz {yil_m.group(1)} (kesin gün belirtilmemiş)"

    return "İlanda tarih aralığı belirtilmemiş"


def son_basvuru_formatla(iso_tarih):
    """YYYY-MM-DD biçimindeki son başvuru tarihini okunaklı TR tarih + kalan gün olarak döndürür."""
    metin = str(iso_tarih or "").strip()
    if not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", metin):
        return ""
    try:
        hedef = datetime.strptime(metin, "%Y-%m-%d").date()
        bugun = datetime.now(TR_SAAT_DILIMI).date()
        fark = (hedef - bugun).days
        tr_tarih = hedef.strftime("%d.%m.%Y")
        if fark < 0:
            return f"{tr_tarih} (Süresi doldu)"
        if fark == 0:
            return f"{tr_tarih} (Bugün son gün!)"
        if fark == 1:
            return f"{tr_tarih} (Yarın son gün!)"
        return f"{tr_tarih} ({fark} gün kaldı)"
    except ValueError:
        return ""


def son_basvuru_cikar(aciklama, ilan_tarihi="", son_basvuru_tarihi=""):
    """Kesin AI son başvuru tarihi varsa onu, yoksa açıklamadan regex ile çekip döndürür."""
    if son_basvuru_tarihi:
        formatli = son_basvuru_formatla(son_basvuru_tarihi)
        if formatli:
            return f"Son Başvuru: {formatli}"
    metin = html_temizle(aciklama or "", max_uzunluk=6000)
    m = re.search(
        r"(?:son\s+başvuru(?:\s+tarihi)?|application\s+deadline|deadline)\s*[:：\-]\s*([^\n.;]{3,45})",
        metin,
        flags=re.IGNORECASE,
    )
    if m:
        return f"Son Başvuru: {m.group(1).strip()}"
    if ilan_tarihi:
        return ilan_tarihi
    return "Belirtilmemiş"


def _metinden_sehirler(metin, riskli_buyuk_harf=False):
    if not metin:
        return []
    bulunanlar = []
    for ham in re.findall(r"[A-Za-zÇĞİÖŞÜçğıöşü]+", metin):
        norm = tr_kucult(ham)
        il = ILLER.get(norm) or ILCE_IL.get(norm)
        if not il:
            continue
        if riskli_buyuk_harf and norm in BELIRSIZ_SEHIR_KELIMELERI:
            if not ham[0].isupper():
                continue
        if il not in bulunanlar:
            bulunanlar.append(il)
    return bulunanlar


def sehir_bul(metin, varsayilan="Türkiye / Genel"):
    sehirler = _metinden_sehirler(metin, riskli_buyuk_harf=False)
    if not sehirler:
        return varsayilan
    return ", ".join(sehirler[:5])


def sehirleri_birlestir(ham_konum, baslik="", aciklama="", varsayilan="Türkiye / Genel"):
    """Konum, başlık ve açıklama metnindeki tüm şehirleri güvenli biçimde birleştirir."""
    sehirler = []
    for s in _metinden_sehirler(ham_konum, riskli_buyuk_harf=False):
        if s not in sehirler:
            sehirler.append(s)
    for s in _metinden_sehirler(baslik, riskli_buyuk_harf=True):
        if s not in sehirler:
            sehirler.append(s)

    if aciklama:
        temiz_aciklama = html_temizle(aciklama, max_uzunluk=6000) if html_kirli_mi(aciklama) else aciklama
        aciklama_sehirler = _metinden_sehirler(temiz_aciklama, riskli_buyuk_harf=True)
        if 0 < len(aciklama_sehirler) <= 6:
            for s in aciklama_sehirler:
                if s not in sehirler:
                    sehirler.append(s)
        elif len(aciklama_sehirler) > 6 and not sehirler:
            return "Türkiye / Genel (Çoklu Şehir)"

    if not sehirler:
        return ham_konum if (ham_konum and not konum_genel_mi(ham_konum)) else varsayilan
    return ", ".join(sehirler[:5])


def _metinden_tip_bul(metin, aciklama_modu=False):
    norm = tr_kucult(metin)
    if not norm:
        return "belirsiz"

    yaz_ifadeler = (
        "yaz staj", "yaz donem", "yaz program", "yaz okulu", "yaz 20",
        "summer intern", "summer internship", "summer program", "summer talent",
        "summer camp", "summer school", "summer 20",
    )
    kisa_ifadeler = (
        "kisa donem", "short term", "short-term", "zorunlu staj",
        "zorunlu yaz", "30 is gunu", "20 is gunu", "40 is gunu",
        "donemlik staj", "mandatory intern", "1 aylik staj", "2 aylik staj",
    )
    uzun_ifadeler = (
        "uzun donem", "long term", "long-term", "part time", "part-time",
        "yari zamanli", "haftada 3", "haftada 4", "haftada 2", "kis donem",
        "yil boyu", "donem ici", "en az 3 gun", "minimum 3 gun",
        "haftada en az 3", "haftada en az 2", "haftada en az 4",
        "6 aylik", "12 aylik", "6 months", "12 months",
        "minimum 6 ay", "en az 6 ay", "winter intern", "wintern",
    )

    yaz_aylari = sum(
        1 for ay in ("haziran", "temmuz", "agustos", "june", "july", "august")
        if re.search(rf"\b{ay}\b", norm)
    )

    acik_yaz = any(y in norm for y in yaz_ifadeler)
    yaz_var = acik_yaz or (yaz_aylari >= 2 if aciklama_modu else yaz_aylari >= 1)
    kisa_var = any(k in norm for k in kisa_ifadeler)
    uzun_var = any(u in norm for u in uzun_ifadeler)

    if aciklama_modu:
        if acik_yaz:
            return "yaz"
        if uzun_var and not kisa_var:
            return "uzun_donem"
        if yaz_var:
            return "yaz"
        if kisa_var:
            return "kisa_donem"
        if uzun_var:
            return "uzun_donem"
        return "belirsiz"

    if yaz_var:
        return "yaz"
    if kisa_var:
        return "kisa_donem"
    if uzun_var:
        return "uzun_donem"
    return "belirsiz"


def staj_tipi_tespit(baslik, ek_metin="", aciklama=""):
    """Önce başlığa bakar; belirsizse ilan açıklamasının tamamını okuyup karar verir."""
    baslik_tip = _metinden_tip_bul(f"{baslik} {ek_metin}", aciklama_modu=False)
    if baslik_tip != "belirsiz":
        return baslik_tip
    if aciklama:
        temiz = html_temizle(aciklama, max_uzunluk=6000) if html_kirli_mi(aciklama) else aciklama
        return _metinden_tip_bul(temiz, aciklama_modu=True)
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
            _supabase_tablo_url("ilanlar"),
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
                basvuru_tarihi TEXT DEFAULT '',
                aciklama TEXT DEFAULT '',
                okundu INTEGER DEFAULT 0,
                ai_puan INTEGER DEFAULT NULL,
                ai_ozet TEXT DEFAULT '',
                son_basvuru_tarihi TEXT DEFAULT ''
            )
            """
        )
        for col_sql in (
            "ALTER TABLE ilanlar ADD COLUMN aciklama TEXT DEFAULT ''",
            "ALTER TABLE ilanlar ADD COLUMN okundu INTEGER DEFAULT 1",
            "ALTER TABLE ilanlar ADD COLUMN ai_puan INTEGER DEFAULT NULL",
            "ALTER TABLE ilanlar ADD COLUMN ai_ozet TEXT DEFAULT ''",
            "ALTER TABLE ilanlar ADD COLUMN son_basvuru_tarihi TEXT DEFAULT ''",
        ):
            try:
                conn.execute(col_sql)
            except Exception:
                pass

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sistem_durumu (
                id INTEGER PRIMARY KEY,
                son_bulut_tarama TEXT,
                son_yeni_sayisi INTEGER DEFAULT 0,
                son_ozet TEXT DEFAULT ''
            )
            """
        )
        conn.commit()


def mevcut_linkleri_getir():
    if bulut_aktif_mi():
        resp = requests.get(
            _supabase_tablo_url("ilanlar"),
            params={"select": "link", "limit": 5000},
            headers=_supabase_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        return {r["link"] for r in resp.json() if r.get("link")}

    with closing(_baglan()) as conn:
        rows = conn.execute("SELECT link FROM ilanlar").fetchall()
        return {r["link"] for r in rows if r["link"]}


def aciklamasiz_ilanlari_getir(limit=15):
    if bulut_aktif_mi():
        resp = requests.get(
            _supabase_tablo_url("ilanlar"),
            params={
                "select": "id,link,baslik,sirket,konum,kaynak,staj_tipi",
                "or": "(aciklama.is.null,aciklama.eq.)",
                "order": "id.desc",
                "limit": limit,
            },
            headers=_supabase_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()

    with closing(_baglan()) as conn:
        rows = conn.execute(
            """
            SELECT id, link, baslik, sirket, konum, kaynak, staj_tipi
            FROM ilanlar
            WHERE aciklama IS NULL OR aciklama = ''
            ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def _ai_sutun_eksik_mi(resp):
    if resp.status_code != 400:
        return False
    txt = (resp.text or "").lower()
    return any(c in txt for c in ("ai_puan", "ai_ozet", "son_basvuru_tarihi"))


def ai_analizsiz_ilanlari_getir(limit=10):
    """Açıklaması mevcut olup henüz Gemini AI analizi yapılmamış ilanları getirir."""
    if bulut_aktif_mi():
        resp = requests.get(
            _supabase_tablo_url("ilanlar"),
            params={
                "select": "id,link,baslik,sirket,konum,tarih,kaynak,staj_tipi,aciklama",
                "ai_puan": "is.null",
                "aciklama": "neq.",
                "order": "id.desc",
                "limit": limit,
            },
            headers=_supabase_headers(),
            timeout=15,
        )
        if _ai_sutun_eksik_mi(resp):
            print("Supabase'de AI sütunları eksik — supabase_migration.sql çalıştırılmalı.")
            return []
        resp.raise_for_status()
        satirlar = resp.json()
    else:
        with closing(_baglan()) as conn:
            rows = conn.execute(
                """
                SELECT id, link, baslik, sirket, konum, tarih, kaynak, staj_tipi, aciklama
                FROM ilanlar
                WHERE ai_puan IS NULL AND aciklama IS NOT NULL AND aciklama != ''
                ORDER BY id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
            satirlar = [dict(r) for r in rows]

    return [
        r
        for r in satirlar
        if (r.get("aciklama") or "").strip()
        and not (r.get("aciklama") or "").startswith("Açıklama metni kaynaktan otomatik okunamadı")
    ]


def ilan_ai_guncelle(
    ilan_id,
    ai_puan,
    ai_ozet,
    son_basvuru_tarihi="",
    konum=None,
    staj_tipi=None,
):
    guncelleme = {
        "ai_puan": int(ai_puan) if ai_puan is not None else None,
        "ai_ozet": (ai_ozet or "").strip(),
        "son_basvuru_tarihi": (son_basvuru_tarihi or "").strip(),
    }
    if konum:
        guncelleme["konum"] = konum
    if staj_tipi and staj_tipi != "belirsiz":
        guncelleme["staj_tipi"] = staj_tipi

    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url("ilanlar"),
            params={"id": f"eq.{ilan_id}"},
            headers=_supabase_headers(),
            json=guncelleme,
            timeout=15,
        )
        if _ai_sutun_eksik_mi(resp):
            print("Supabase'de AI sütunları eksik — supabase_migration.sql çalıştırılmalı.")
            return False
        resp.raise_for_status()
        return True

    with closing(_baglan()) as conn:
        set_sql = ", ".join(f"{k} = ?" for k in guncelleme)
        conn.execute(
            f"UPDATE ilanlar SET {set_sql} WHERE id = ?",
            (*guncelleme.values(), ilan_id),
        )
        conn.commit()
    return True


def ilan_detay_guncelle(ilan_id, aciklama, konum=None, staj_tipi=None):
    temiz_aciklama = html_temizle(aciklama or "") if aciklama else ""
    guncelleme = {"aciklama": temiz_aciklama}
    if konum:
        guncelleme["konum"] = konum
    if staj_tipi:
        guncelleme["staj_tipi"] = staj_tipi

    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url("ilanlar"),
            params={"id": f"eq.{ilan_id}"},
            headers=_supabase_headers(),
            json=guncelleme,
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        set_sql = ", ".join(f"{k} = ?" for k in guncelleme)
        conn.execute(
            f"UPDATE ilanlar SET {set_sql} WHERE id = ?",
            (*guncelleme.values(), ilan_id),
        )
        conn.commit()


def ilan_okundu_isaretle(ilan_id, okundu=True):
    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url("ilanlar"),
            params={"id": f"eq.{ilan_id}"},
            headers=_supabase_headers(),
            json={"okundu": bool(okundu)},
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            "UPDATE ilanlar SET okundu = ? WHERE id = ?",
            (1 if okundu else 0, ilan_id),
        )
        conn.commit()


def tumunu_okundu_yap():
    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url("ilanlar"),
            params={"okundu": "eq.false"},
            headers=_supabase_headers(),
            json={"okundu": True},
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute("UPDATE ilanlar SET okundu = 1 WHERE okundu = 0")
        conn.commit()


def sistem_durumu_guncelle(yeni_sayisi, ozet=""):
    simdi_iso = datetime.now(timezone.utc).isoformat()
    if bulut_aktif_mi():
        resp = requests.post(
            _supabase_tablo_url("sistem_durumu"),
            params={"on_conflict": "id"},
            headers=_supabase_headers({"Prefer": "resolution=merge-duplicates"}),
            json={
                "id": 1,
                "son_bulut_tarama": simdi_iso,
                "son_yeni_sayisi": int(yeni_sayisi),
                "son_ozet": ozet[:240],
            },
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO sistem_durumu (id, son_bulut_tarama, son_yeni_sayisi, son_ozet)
            VALUES (1, ?, ?, ?)
            """,
            (simdi_iso, int(yeni_sayisi), ozet[:240]),
        )
        conn.commit()


def sistem_durumu_getir():
    try:
        if bulut_aktif_mi():
            resp = requests.get(
                _supabase_tablo_url("sistem_durumu"),
                params={"id": "eq.1", "select": "*"},
                headers=_supabase_headers(),
                timeout=10,
            )
            resp.raise_for_status()
            satirlar = resp.json()
            return satirlar[0] if satirlar else None

        with closing(_baglan()) as conn:
            row = conn.execute("SELECT * FROM sistem_durumu WHERE id = 1").fetchone()
            return dict(row) if row else None
    except Exception:
        return None


def zaman_tr_formatla(iso_metin):
    if not iso_metin:
        return ""
    try:
        dt = datetime.fromisoformat(iso_metin.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        tr_dt = dt.astimezone(TR_SAAT_DILIMI)
        bugun = datetime.now(TR_SAAT_DILIMI).date()
        if tr_dt.date() == bugun:
            return tr_dt.strftime("%H:%M")
        return tr_dt.strftime("%d.%m %H:%M")
    except Exception:
        return ""


def ilanlari_kaydet(ilanlar):
    if not ilanlar:
        return 0

    simdi = datetime.now(TR_SAAT_DILIMI).strftime("%Y-%m-%d %H:%M")

    if bulut_aktif_mi():
        mevcut_resp = requests.get(
            _supabase_tablo_url("ilanlar"),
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

            aciklama = html_temizle(ilan.get("aciklama", "") or "")
            staj_tipi = ilan.get("staj_tipi") or staj_tipi_tespit(
                ilan["baslik"], ilan.get("sirket", ""), aciklama
            )
            konum = sehirleri_birlestir(
                ilan.get("konum", "Türkiye / Genel"), ilan["baslik"], aciklama
            )
            anahtar = ilan_anahtari_uret(ilan.get("sirket", ""), ilan["baslik"])
            if anahtar and anahtar in mevcut_anahtarlar:
                continue

            eklenecekler.append({
                "link": link,
                "kaynak": ilan["kaynak"],
                "baslik": ilan["baslik"],
                "sirket": ilan.get("sirket", ""),
                "konum": konum,
                "tarih": ilan.get("tarih", ""),
                "durum": "yeni",
                "eklenme_tarihi": simdi,
                "staj_tipi": staj_tipi,
                "ilan_anahtari": anahtar,
                "not_metni": "",
                "basvuru_tarihi": "",
                "aciklama": aciklama,
                "okundu": False,
                "ai_puan": ilan.get("ai_puan"),
                "ai_ozet": (ilan.get("ai_ozet") or "").strip(),
                "son_basvuru_tarihi": (ilan.get("son_basvuru_tarihi") or "").strip(),
            })
            mevcut_linkler.add(link)
            if anahtar:
                mevcut_anahtarlar.add(anahtar)

        if not eklenecekler:
            return 0

        kayit_resp = requests.post(
            _supabase_tablo_url("ilanlar"),
            params={"on_conflict": "link"},
            headers=_supabase_headers(
                {"Prefer": "resolution=ignore-duplicates,return=representation"}
            ),
            json=eklenecekler,
            timeout=20,
        )
        if _ai_sutun_eksik_mi(kayit_resp):
            print("Supabase'de AI sütunları henüz yok; AI alanları olmadan kaydediliyor.")
            temel_eklenecekler = [
                {
                    k: v
                    for k, v in satir.items()
                    if k not in ("ai_puan", "ai_ozet", "son_basvuru_tarihi")
                }
                for satir in eklenecekler
            ]
            kayit_resp = requests.post(
                _supabase_tablo_url("ilanlar"),
                params={"on_conflict": "link"},
                headers=_supabase_headers(
                    {"Prefer": "resolution=ignore-duplicates,return=representation"}
                ),
                json=temel_eklenecekler,
                timeout=20,
            )
        kayit_resp.raise_for_status()
        return len(kayit_resp.json())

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
            aciklama = html_temizle(ilan.get("aciklama", "") or "")
            staj_tipi = ilan.get("staj_tipi") or staj_tipi_tespit(
                ilan["baslik"], ilan.get("sirket", ""), aciklama
            )
            konum = sehirleri_birlestir(
                ilan.get("konum", "Türkiye / Genel"), ilan["baslik"], aciklama
            )
            anahtar = ilan_anahtari_uret(ilan.get("sirket", ""), ilan["baslik"])
            if anahtar and anahtar in mevcut_anahtarlar:
                continue

            cursor.execute(
                """
                INSERT OR IGNORE INTO ilanlar
                (link, kaynak, baslik, sirket, konum, tarih, durum, eklenme_tarihi, staj_tipi, ilan_anahtari, aciklama, okundu, ai_puan, ai_ozet, son_basvuru_tarihi)
                VALUES (?, ?, ?, ?, ?, ?, 'yeni', ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    ilan["link"], ilan["kaynak"], ilan["baslik"], ilan["sirket"],
                    konum, ilan["tarih"], simdi, staj_tipi, anahtar, aciklama,
                    ilan.get("ai_puan"),
                    (ilan.get("ai_ozet") or "").strip(),
                    (ilan.get("son_basvuru_tarihi") or "").strip(),
                ),
            )
            if cursor.rowcount > 0:
                yeni_sayisi += 1
                if anahtar:
                    mevcut_anahtarlar.add(anahtar)

        conn.commit()

    return yeni_sayisi


def ilan_durum_guncelle(ilan_id, yeni_durum):
    bugun = datetime.now(TR_SAAT_DILIMI).strftime("%d.%m.%Y") if yeni_durum == "basvuruldu" else ""

    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url("ilanlar"),
            params={"id": f"eq.{ilan_id}"},
            headers=_supabase_headers(),
            json={"durum": yeni_durum, "basvuru_tarihi": bugun, "okundu": True},
            timeout=15,
        )
        resp.raise_for_status()
        return

    with closing(_baglan()) as conn:
        conn.execute(
            "UPDATE ilanlar SET durum = ?, basvuru_tarihi = ?, okundu = 1 WHERE id = ?",
            (yeni_durum, bugun, ilan_id),
        )
        conn.commit()


def ilan_not_guncelle(ilan_id, not_metni):
    temiz_not = not_metni.strip()

    if bulut_aktif_mi():
        resp = requests.patch(
            _supabase_tablo_url("ilanlar"),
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
            _supabase_tablo_url("ilanlar"),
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


TEMEL_LISTE_SUTUNLARI = (
    "id,link,kaynak,baslik,sirket,konum,tarih,durum,"
    "eklenme_tarihi,staj_tipi,not_metni,basvuru_tarihi,okundu"
)
LISTE_SUTUNLARI = f"{TEMEL_LISTE_SUTUNLARI},ai_puan,ai_ozet,son_basvuru_tarihi"


def ilan_aciklama_getir(ilan_id):
    """Tek bir ilanın açıklamasını talep üzerine (lazy load) veritabanından çeker."""
    if bulut_aktif_mi():
        resp = requests.get(
            _supabase_tablo_url("ilanlar"),
            params={"id": f"eq.{ilan_id}", "select": "aciklama", "limit": 1},
            headers=_supabase_headers(),
            timeout=12,
        )
        resp.raise_for_status()
        satirlar = resp.json()
        ham = (satirlar[0].get("aciklama") or "") if satirlar else ""
    else:
        with closing(_baglan()) as conn:
            row = conn.execute(
                "SELECT aciklama FROM ilanlar WHERE id = ?", (ilan_id,)
            ).fetchone()
            ham = (row["aciklama"] or "") if row else ""

    kirli = html_kirli_mi(ham)
    temiz = html_temizle(ham) if kirli else ham
    return temiz, kirli


def tum_ham_ilanlari_getir(aciklama_dahil=False):
    secim = "*" if aciklama_dahil else LISTE_SUTUNLARI
    if bulut_aktif_mi():
        resp = requests.get(
            _supabase_tablo_url("ilanlar"),
            params={"select": secim, "order": "id.desc", "limit": 1500},
            headers=_supabase_headers(),
            timeout=15,
        )
        if not aciklama_dahil and _ai_sutun_eksik_mi(resp):
            resp = requests.get(
                _supabase_tablo_url("ilanlar"),
                params={"select": TEMEL_LISTE_SUTUNLARI, "order": "id.desc", "limit": 1500},
                headers=_supabase_headers(),
                timeout=15,
            )
        resp.raise_for_status()
        satirlar = resp.json()
    else:
        with closing(_baglan()) as conn:
            satirlar = [
                dict(r)
                for r in conn.execute(
                    f"SELECT {secim} FROM ilanlar ORDER BY id DESC"
                ).fetchall()
            ]

    for ilan in satirlar:
        ilan["okundu"] = bool(ilan.get("okundu", True))
        ham_puan = ilan.get("ai_puan")
        try:
            ilan["ai_puan"] = int(ham_puan) if ham_puan is not None else None
        except (TypeError, ValueError):
            ilan["ai_puan"] = None
        ilan["ai_ozet"] = (ilan.get("ai_ozet") or "").strip()
        ilan["son_basvuru_tarihi"] = (ilan.get("son_basvuru_tarihi") or "").strip()

        if aciklama_dahil:
            ham_aciklama = ilan.get("aciklama") or ""
            ilan["_html_kirli"] = html_kirli_mi(ham_aciklama)
            ilan["aciklama"] = html_temizle(ham_aciklama) if ilan["_html_kirli"] else ham_aciklama
            ilan["_aciklama_yuklendi"] = True
            if ilan["aciklama"]:
                ilan["konum"] = sehirleri_birlestir(
                    ilan.get("konum", "Türkiye / Genel"), ilan["baslik"], ilan["aciklama"]
                )
        else:
            ilan["aciklama"] = ""
            ilan["_html_kirli"] = False
            ilan["_aciklama_yuklendi"] = False
        ilan["staj_tipi"] = ilan.get("staj_tipi") or staj_tipi_tespit(
            ilan["baslik"], ilan.get("sirket", ""), ilan.get("aciklama", "")
        )
    return satirlar


def ilanlari_filtrele(
    ham_ilanlar,
    sehir="Tüm Türkiye",
    filtre_metni="",
    sekme="Tümü",
    kaynak="Tüm Kaynaklar",
    izinli_tipler=None,
):
    if izinli_tipler is not None and len(izinli_tipler) == 0 and sekme == "Tümü":
        return []

    sonuclar = []
    hedef_sehir = tr_kucult(sehir)
    aranan = tr_kucult(filtre_metni.strip())

    for ilan in ham_ilanlar:
        durum = ilan.get("durum", "yeni")
        if sekme == "Favoriler" and durum != "favori":
            continue
        elif sekme == "Başvurulanlar" and durum != "basvuruldu":
            continue
        elif sekme == "Gizlenenler" and durum != "gizli":
            continue
        elif sekme == "Tümü" and durum == "gizli":
            continue

        tip = ilan.get("staj_tipi") or staj_tipi_tespit(
            ilan["baslik"], ilan.get("sirket", ""), ilan.get("aciklama", "")
        )
        ilan["staj_tipi"] = tip

        if kaynak != "Tüm Kaynaklar" and ilan["kaynak"] != kaynak:
            continue

        if izinli_tipler is not None and sekme == "Tümü" and tip not in izinli_tipler:
            continue

        if aranan:
            birlesik = tr_kucult(
                f"{ilan['baslik']} {ilan['sirket']} {ilan['konum']} "
                f"{ilan.get('not_metni', '')} {ilan.get('ai_ozet', '')} {ilan.get('aciklama', '')}"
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
    sonuclar.sort(
        key=lambda x: (
            0 if not x.get("okundu", True) else 1,
            oncelik.get(x["staj_tipi"], 2),
            -(x.get("ai_puan") or 0),
            -x["id"],
        )
    )
    return sonuclar


def ilanlari_getir(
    sehir="Tüm Türkiye",
    filtre_metni="",
    sekme="Tümü",
    kaynak="Tüm Kaynaklar",
    izinli_tipler=None,
):
    ham = tum_ham_ilanlari_getir()
    return ilanlari_filtrele(ham, sehir, filtre_metni, sekme, kaynak, izinli_tipler)