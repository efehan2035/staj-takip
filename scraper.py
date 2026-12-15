import json
import random
import re
import threading
import time
from datetime import datetime
import requests
from urllib.parse import quote, urljoin, urlparse
from bs4 import BeautifulSoup
from database import tr_kucult, sehir_bul, sehirleri_birlestir, staj_tipi_tespit

try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_HAZIR = True
except ImportError:
    PLAYWRIGHT_HAZIR = False

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

SON_LINKEDIN_ISTEGI = 0
LINKEDIN_BEKLEME_SURESI = 25  # saniye
DETAY_PLAYWRIGHT_KILIT = threading.Lock()

KARA_LISTE_DESENLER = [
    r"\bbaro\w*", r"\bavukat\w*", r"\bhukuk\w*", r"\badliye\b", r"\bdurusma\b",
    r"\beyt\b", r"\bsgk\b", r"\bemeklilik\b",
    r"\bhemsire\w*", r"\beczane\w*", r"\bdis\s+hekim\w*", r"\bveteriner\w*",
    r"\btip\s+fakulte\w*", r"\bdoktor\b", r"\bpsikolog\b", r"\bdiyetisyen\b",
    r"\bfizyoterapi\w*", r"\bogretmen\w*", r"\banaokulu\b", r"\bmeslek\s+lise\w*",
    r"\bmuhasebe\w*", r"\bmali\s+musavir\w*", r"\bbookkeep\w*",
    r"\bgrafik\s+tasarim\w*", r"\bgraphic\s+design\w*", r"\bgorsel\s+tasarim\w*",
    r"\bweb\s+tasarim\w*", r"\bmoda\s+tasarim\w*", r"\bstilist\b",
    r"\billustrasyon\b", r"\banimasyon\b", r"\b3d\s+artist\b",
    r"\bsosyal\s+medya\b", r"\bsocial\s+media\b", r"\bicerik\s+ureti\w*",
    r"\bcontent\s+creator\b", r"\bcopywriter\b", r"\bmetin\s+yazar\w*",
    r"\bvideo\s+kurgu\b", r"\bfotografci\w*", r"\bmimarlik\b", r"\bic\s+mimar\w*",
    r"\bpeyzaj\s+mimar\w*",
    r"\bfront\s+desk\b", r"\bresepsiyon\w*", r"\basci\b", r"\bmutfak\b",
    r"\bgarson\b", r"\bbarista\b", r"\bkuafor\b", r"\bguzellik\s+uzman\w*",
    r"\bcagri\s+merkezi\b", r"\bcall\s+center\b", r"\bmusteri\s+temsilci\w*",
    r"\bguvenlik\s+gorevli\w*", r"\btemizlik\b", r"\bsofor\b",
]
KARA_LISTE_REGEX = [re.compile(desen) for desen in KARA_LISTE_DESENLER]

YASAKLI_TAM_BASLIKLAR = {
    "basvur", "hemen basvur", "incele", "detay", "tumunu gor", "ilanlari gor",
    "giris yap", "uye ol", "kayit ol", "is ilanlari", "staj ilanlari", "staj",
    "kategoriler", "sirketler", "hakkimizda", "iletisim", "dahasi", "devamini oku",
    "tum ilanlar", "yetenek programlari", "ucretsiz is ilani ver", "cv olustur",
    "yeni mezun", "part time", "part-time", "full time", "full-time",
    "tam zamanli", "yari zamanli", "freelance", "proje bazli", "sozlesmeli",
    "gonullu", "gonulluluk", "gonulluluk firsatlarini", "uzaktan", "hibrit",
    "donemsel", "stajyer", "online staj", "yaz staji", "uzun donem staj",
    "kisa donem staj",
}

YASAKLI_BASLIK_PARCALARI = (
    "youthall profilinle",
    "filtrele, kesfet",
    "ucretsiz basvur",
    "onde gelen sirketlerinin",
    "basvurusu acik stajyer ilanlari",
    "ilanlari burada",
    "firsatlarini kesfet",
)

YASAKLI_BASLIK_SONLARI = (
    "is ilanlari", "staj ilanlari", "ilanlari",
    "programlari", "firsatlarini", "firsatlari",
)

YOUTHALL_KATEGORI_SLUGLARI = {
    "part-time", "yari-zamanli", "tam-zamanli", "full-time", "staj", "stajyer",
    "freelance", "proje-bazli", "sozlesmeli", "gonullu", "gonulluluk", "uzaktan",
    "remote", "hibrit", "hybrid", "yeni-mezun", "donemsel", "is-ilanlari",
    "yetenek-programlari", "staj-ilanlari", "etkinlikler", "sirketler", "blog",
    "egitimler", "online", "ofisten", "istanbul", "ankara", "izmir", "bursa",
    "kocaeli", "antalya", "adana", "manisa", "denizli", "tum-ilanlar",
}

TOPTALENT_YASAKLI_YOLLAR = (
    "is-ilanlari", "yetenek-programlari", "blog", "etkinlikler", "egitimler",
    "sirketler", "cv-", "giris", "uye-ol", "kayit", "ucretsiz-", "hakkimizda",
    "iletisim", "gizlilik", "kullanim", "cerez", "kariyer-", "test", "sertifika",
    "haftanin-", "turkiyenin-", "is-basvurusu", "staj-basvurusu", "maas",
    "kvkk", "sss", "yardim", "kurumsal", "reklam", "markalar",
)

GURULTU_SATIRLAR = {
    "basvur", "hemen basvur", "hizli basvuru", "kaydet", "yeni", "one cikan",
    "sponsorlu", "detay", "incele", "paylas", "son basvuru", "ilanlari gor",
    "score", "puan", "uyum", "match", "populer", "aktif", "acik", "kapali",
    "yetenek programi", "staj programi", "is ilani", "staj ilani",
}

SIRKET_OLMAYAN = {
    "score", "puan", "uyum", "match", "staj", "stajyer", "yeni", "hibrit",
    "uzaktan", "ofisten", "remote", "hybrid", "on-site", "tam zamanli",
    "yari zamanli", "tum turkiye", "turkiye", "istanbul", "istanbul avrupa",
    "istanbul anadolu", "izmir", "ankara", "manisa", "denizli", "bursa",
    "youthall", "toptalent", "logo", "company logo", "sirket logosu",
}


def eski_yil_mi(baslik):
    """Başlıkta geçmiş yıl (ör. 2024, 2025 veya geçmiş yaz dönemi) varsa True döner."""
    yillar = [int(y) for y in re.findall(r"\b(20\d{2})\b", baslik or "")]
    if not yillar:
        return False

    simdi = datetime.now()
    en_buyuk_yil = max(yillar)
    if en_buyuk_yil < simdi.year:
        return True

    if en_buyuk_yil == simdi.year and simdi.month >= 9:
        norm = tr_kucult(baslik)
        if any(w in norm for w in ("yaz", "summer")):
            return True

    return False


def ilan_uygun_mu(baslik, sirket="", link=""):
    baslik_temiz = " ".join((baslik or "").split()).strip()
    if len(baslik_temiz) < 5 or len(baslik_temiz) > 125:
        return False

    if baslik_temiz.count(". ") >= 1 or baslik_temiz.endswith("."):
        return False

    if eski_yil_mi(baslik_temiz):
        return False

    baslik_norm = tr_kucult(baslik_temiz)
    if baslik_norm in YASAKLI_TAM_BASLIKLAR:
        return False
    if baslik_norm.endswith(YASAKLI_BASLIK_SONLARI):
        return False
    if any(parca in baslik_norm for parca in YASAKLI_BASLIK_PARCALARI):
        return False

    sirket_norm = tr_kucult(sirket)
    if sirket_norm in {"is ilanlari", "staj ilanlari", "ilanlari gor", "staj"}:
        return False

    link_kucuk = (link or "").lower().split("?")[0].rstrip("/")
    if link_kucuk.endswith(("-is-ilanlari", "-staj-ilanlari", "/is-ilanlari", "/staj-ilanlari")):
        return False

    birlesik = tr_kucult(f"{baslik_temiz} {sirket}")
    return not any(rx.search(birlesik) for rx in KARA_LISTE_REGEX)


def _sirket_adi_sec(kart, satirlar, baslik, varsayilan):
    """Kart içinden 'Score' ve 'cover photo' gibi kalıntıları temizleyip şirket adını bulur."""
    baslik_norm = tr_kucult(baslik)

    for img in kart.find_all("img", alt=True):
        alt = " ".join(img["alt"].split()).strip()
        if " - " in alt:
            alt = alt.split(" - ")[0].strip()
        alt = re.sub(r"\s*(cover\s*photo|kapak\s*fotografi)\s*$", "", alt, flags=re.IGNORECASE).strip()
        alt_norm = tr_kucult(alt)
        if (
            2 <= len(alt) <= 65
            and alt_norm not in SIRKET_OLMAYAN
            and alt_norm != baslik_norm
            and not any(k in alt_norm for k in ("logo", "icon", "banner", "cover", "photo"))
        ):
            return alt

    for s in satirlar:
        s_norm = tr_kucult(s)
        if s_norm == baslik_norm or s_norm in SIRKET_OLMAYAN:
            continue
        if len(s) < 2 or len(s) > 65:
            continue
        if s_norm.startswith(("son ", "basvuru", "yayin", "score", "%")):
            continue
        if re.fullmatch(r"[\d.,%+\s/-]+", s):
            continue
        return s

    return varsayilan


def _kucuk_kart_bul(a):
    kapsayici = a
    for ust in a.parents:
        if ust.name in ("article", "li", "div"):
            metin = ust.get_text(" ", strip=True)
            if 18 <= len(metin) <= 520:
                kapsayici = ust
                if ust.name in ("article", "li"):
                    break
            elif len(metin) > 520:
                break
    return kapsayici


def _menuleri_temizle(soup):
    for etiket in soup.find_all(["header", "footer", "nav", "script", "style", "noscript", "aside"]):
        etiket.decompose()
    return soup


def _satirlari_temizle(metin):
    satirlar = []
    for s in metin.splitlines():
        temiz = " ".join(s.split()).strip()
        if len(temiz) < 2:
            continue
        if tr_kucult(temiz) in GURULTU_SATIRLAR:
            continue
        if temiz not in satirlar:
            satirlar.append(temiz)
    return satirlar


def _aciklama_temizle(ham_metin, max_uzunluk=3500):
    if not ham_metin:
        return ""
    satirlar = []
    onceki = ""
    for s in ham_metin.splitlines():
        temiz = " ".join(s.split()).strip()
        if not temiz:
            if satirlar and satirlar[-1] != "":
                satirlar.append("")
            continue
        norm = tr_kucult(temiz)
        if norm in GURULTU_SATIRLAR or norm in {"daha fazla goster", "daha az goster", "show more", "show less"}:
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


def _html_icinden_aciklama_cikar(html):
    soup = BeautifulSoup(html, "html.parser")

    # 1. JSON-LD JobPosting description varsa en temiz kaynak budur
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            veri = json.loads(script.string or "")
            kuyruk = veri if isinstance(veri, list) else [veri]
            while kuyruk:
                oge = kuyruk.pop(0)
                if not isinstance(oge, dict):
                    continue
                if "@graph" in oge and isinstance(oge["@graph"], list):
                    kuyruk.extend(oge["@graph"])
                if oge.get("@type") == "JobPosting" and oge.get("description"):
                    desc_html = str(oge["description"])
                    temiz = _aciklama_temizle(
                        BeautifulSoup(desc_html, "html.parser").get_text("\n")
                    )
                    if len(temiz) >= 80:
                        return temiz
        except Exception:
            continue

    # 2. Bilinen ilan açıklaması seçicileri (LinkedIn, Youthall, Toptalent)
    seciciler = [
        ".show-more-less-html__markup",
        ".description__text",
        "[class*='job-description']",
        "[class*='jobDescription']",
        "[class*='description-content']",
        "[class*='program-detail']",
        "[class*='detail-content']",
        "article",
        "main",
    ]
    _menuleri_temizle(soup)
    for secici in seciciler:
        el = soup.select_one(secici)
        if el:
            metin = _aciklama_temizle(el.get_text("\n"))
            if len(metin) >= 120:
                return metin

    return ""


def ilan_detay_cek(link, page=None, playwright_izin=False):
    """Tek bir ilanın sayfasından açıklama metnini çeker (önce hızlı HTTP, gerekirse Playwright)."""
    if not link:
        return ""

    # 1. LinkedIn için hafif misafir detay ucu (tarayıcı açmadan çalışır)
    if "linkedin.com" in link.lower():
        m = re.search(r"(\d{7,12})(?:/?$)", link.split("?")[0].rstrip("/"))
        if m:
            job_id = m.group(1)
            try:
                resp = requests.get(
                    f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}",
                    headers=HEADERS,
                    timeout=12,
                )
                if resp.status_code == 200:
                    metin = _html_icinden_aciklama_cikar(resp.text)
                    if metin:
                        return metin
            except Exception:
                pass

    # 2. Doğrudan hızlı HTTP isteği (Youthall / Toptalent / diğerleri)
    try:
        resp = requests.get(link, headers=HEADERS, timeout=12)
        if resp.status_code == 200:
            metin = _html_icinden_aciklama_cikar(resp.text)
            if len(metin) >= 150:
                return metin
    except Exception:
        pass

    # 3. Açık bir Playwright sayfası varsa oradan oku
    if page is not None:
        try:
            page.goto(link, wait_until="domcontentloaded", timeout=22000)
            time.sleep(random.uniform(1.2, 2.0))
            return _html_icinden_aciklama_cikar(page.content())
        except Exception:
            return ""

    # 4. Tekil canlı çekim istendiyse (ör. kullanıcı eski karta tıkladığında) kısa headless aç
    if playwright_izin and PLAYWRIGHT_HAZIR:
        with DETAY_PLAYWRIGHT_KILIT:
            try:
                with sync_playwright() as p:
                    browser = p.chromium.launch(
                        headless=True,
                        args=["--disable-blink-features=AutomationControlled"],
                    )
                    try:
                        context = browser.new_context(
                            locale="tr-TR",
                            viewport={"width": 1366, "height": 900},
                            user_agent=HEADERS["User-Agent"],
                        )
                        p_sayfa = context.new_page()
                        p_sayfa.goto(link, wait_until="domcontentloaded", timeout=22000)
                        time.sleep(1.6)
                        return _html_icinden_aciklama_cikar(p_sayfa.content())
                    finally:
                        browser.close()
            except Exception:
                return ""

    return ""


def ilanlari_zenginlestir(ilanlar, mevcut_linkler=None, max_detay=25, ilerleme_callback=None):
    """Yalnızca veritabanında olmayan yeni ilanların detay metnini okuyup şehir ve dönemi günceller."""
    mevcut_linkler = mevcut_linkler or set()
    yeni_adaylar = [i for i in ilanlar if i.get("link") and i["link"] not in mevcut_linkler]
    if not yeni_adaylar:
        return ilanlar

    hedefler = yeni_adaylar[:max_detay]
    toplam = len(hedefler)
    playwright_gerekenler = []

    # Önce hızlı HTTP ile çekebildiklerimizi çek
    for idx, ilan in enumerate(hedefler, 1):
        if ilerleme_callback:
            ilerleme_callback(f"Yeni ilan açıklamaları okunuyor ({idx}/{toplam})...")
        aciklama = ilan_detay_cek(ilan["link"], page=None, playwright_izin=False)
        if aciklama:
            ilan["aciklama"] = aciklama
            ilan["konum"] = sehirleri_birlestir(ilan.get("konum", ""), ilan["baslik"], aciklama)
            ilan["staj_tipi"] = staj_tipi_tespit(ilan["baslik"], ilan.get("sirket", ""), aciklama)
            time.sleep(random.uniform(0.6, 1.2))
        else:
            playwright_gerekenler.append(ilan)

    # JS ile yüklenen sayfalar kaldıysa tek bir Playwright oturumunda oku
    if playwright_gerekenler and PLAYWRIGHT_HAZIR:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                try:
                    context = browser.new_context(
                        locale="tr-TR",
                        viewport={"width": 1366, "height": 900},
                        user_agent=HEADERS["User-Agent"],
                    )
                    page = context.new_page()
                    for idx, ilan in enumerate(playwright_gerekenler, 1):
                        if ilerleme_callback:
                            ilerleme_callback(
                                f"Detay sayfaları okunuyor ({idx}/{len(playwright_gerekenler)})..."
                            )
                        aciklama = ilan_detay_cek(ilan["link"], page=page)
                        if aciklama:
                            ilan["aciklama"] = aciklama
                            ilan["konum"] = sehirleri_birlestir(
                                ilan.get("konum", ""), ilan["baslik"], aciklama
                            )
                            ilan["staj_tipi"] = staj_tipi_tespit(
                                ilan["baslik"], ilan.get("sirket", ""), aciklama
                            )
                finally:
                    browser.close()
        except Exception:
            pass

    return ilanlar


def eksik_aciklamalari_doldur(ilanlar, ilerleme_callback=None):
    """Mevcut veritabanında açıklaması boş kalmış ilanları parça parça doldurur."""
    guncellenenler = []
    if not ilanlar:
        return guncellenenler

    playwright_gerekenler = []
    for idx, ilan in enumerate(ilanlar, 1):
        if ilerleme_callback:
            ilerleme_callback(f"Eski ilan detayları tamamlanıyor ({idx}/{len(ilanlar)})...")
        aciklama = ilan_detay_cek(ilan["link"], page=None, playwright_izin=False)
        if aciklama:
            yeni_konum = sehirleri_birlestir(ilan.get("konum", ""), ilan["baslik"], aciklama)
            yeni_tip = staj_tipi_tespit(ilan["baslik"], ilan.get("sirket", ""), aciklama)
            guncellenenler.append((ilan["id"], aciklama, yeni_konum, yeni_tip))
            time.sleep(random.uniform(0.7, 1.3))
        else:
            playwright_gerekenler.append(ilan)

    if playwright_gerekenler and PLAYWRIGHT_HAZIR:
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--disable-blink-features=AutomationControlled"],
                )
                try:
                    context = browser.new_context(
                        locale="tr-TR",
                        viewport={"width": 1366, "height": 900},
                        user_agent=HEADERS["User-Agent"],
                    )
                    page = context.new_page()
                    for ilan in playwright_gerekenler:
                        aciklama = ilan_detay_cek(ilan["link"], page=page)
                        if aciklama:
                            yeni_konum = sehirleri_birlestir(
                                ilan.get("konum", ""), ilan["baslik"], aciklama
                            )
                            yeni_tip = staj_tipi_tespit(
                                ilan["baslik"], ilan.get("sirket", ""), aciklama
                            )
                            guncellenenler.append((ilan["id"], aciklama, yeni_konum, yeni_tip))
                        else:
                            guncellenenler.append((
                                ilan["id"],
                                "Açıklama metni kaynaktan otomatik okunamadı; detaylar için İlana Git butonunu kullanabilirsin.",
                                ilan.get("konum"),
                                ilan.get("staj_tipi"),
                            ))
                finally:
                    browser.close()
        except Exception:
            pass

    return guncellenenler


def _sayfa_ac_ve_icerik_al(page, url, bekleme_secici=None, bekleme_ms=10000):
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    if bekleme_secici:
        try:
            page.wait_for_selector(bekleme_secici, timeout=bekleme_ms)
        except Exception:
            pass
    time.sleep(random.uniform(1.6, 2.5))
    for _ in range(3):
        page.evaluate("window.scrollBy(0, 900)")
        time.sleep(0.45)
    return page.content()


def _json_ld_ilanlari_cikar(soup, kaynak_adi, varsayilan_konum):
    bulunanlar = []

    def isle(veri):
        if isinstance(veri, list):
            for oge in veri:
                isle(oge)
            return
        if not isinstance(veri, dict):
            return
        if "@graph" in veri:
            isle(veri["@graph"])
        if veri.get("@type") == "ItemList" and "itemListElement" in veri:
            for oge in veri["itemListElement"]:
                if isinstance(oge, dict):
                    isle(oge.get("item", oge))
        if veri.get("@type") == "JobPosting":
            baslik = str(veri.get("title", "")).strip()
            link = str(veri.get("url", "")).strip()
            sirket = "Bilinmiyor"
            org = veri.get("hiringOrganization")
            if isinstance(org, dict):
                sirket = str(org.get("name", "Bilinmiyor")).strip()
            konum = varsayilan_konum
            loc = veri.get("jobLocation")
            if isinstance(loc, list) and loc:
                loc = loc[0]
            if isinstance(loc, dict):
                addr = loc.get("address", {})
                if isinstance(addr, dict):
                    ham_konum = addr.get("addressRegion") or addr.get("addressLocality") or ""
                    konum = sehir_bul(ham_konum, str(ham_konum).strip() or varsayilan_konum)
            aciklama = ""
            if veri.get("description"):
                aciklama = _aciklama_temizle(
                    BeautifulSoup(str(veri["description"]), "html.parser").get_text("\n")
                )
            tarih = str(veri.get("datePosted", ""))[:10]
            if baslik and link and ilan_uygun_mu(baslik, sirket, link):
                bulunanlar.append({
                    "kaynak": kaynak_adi,
                    "baslik": baslik,
                    "sirket": sirket,
                    "konum": sehirleri_birlestir(konum, baslik, aciklama, varsayilan_konum),
                    "tarih": tarih,
                    "link": link.split("?")[0],
                    "aciklama": aciklama,
                    "staj_tipi": staj_tipi_tespit(baslik, sirket, aciklama),
                })

    for script in soup.find_all("script", type="application/ld+json"):
        try:
            veri = json.loads(script.string or "")
            isle(veri)
        except Exception:
            continue

    return bulunanlar


def _youthall_gercek_ilan_linki_mi(yol):
    parcalar = [p for p in yol.strip("/").lower().split("/") if p]
    if len(parcalar) < 3 or parcalar[0] != "tr":
        return False

    son = parcalar[-1]
    if son in YOUTHALL_KATEGORI_SLUGLARI:
        return False
    if any(y in parcalar for y in ("login", "register", "giris", "uye-ol", "blog", "etkinlikler", "egitimler", "sirketler")):
        return False

    if parcalar[1] in ("yetenek-programlari", "talent-programs"):
        return len(parcalar) >= 4 or (len(parcalar) == 3 and son.count("-") >= 2)

    if parcalar[1] in ("is-ilanlari", "jobs", "staj-ilanlari"):
        if len(parcalar) >= 4:
            return True
        return son.count("-") >= 2 and len(son) >= 16

    if parcalar[1] == "job" and len(parcalar) >= 3:
        return True

    if len(parcalar) >= 4 and parcalar[2] in ("is-ilanlari", "jobs", "yetenek-programlari", "job"):
        return True

    return False


def youthall_tara(page, anahtar_kelimeler, sehir):
    ilanlar = []
    gorulen_linkler = set()

    hedefler = ["https://www.youthall.com/tr/yetenek-programlari/"]
    for kw in anahtar_kelimeler[:3]:
        hedefler.append(f"https://www.youthall.com/tr/is-ilanlari/?search={quote(kw)}")

    try:
        for url in hedefler:
            html = _sayfa_ac_ve_icerik_al(page, url, "main, article, .job", bekleme_ms=10000)
            soup = BeautifulSoup(html, "html.parser")

            for item in _json_ld_ilanlari_cikar(soup, "Youthall", "Türkiye / Genel"):
                if item["link"] not in gorulen_linkler:
                    gorulen_linkler.add(item["link"])
                    ilanlar.append(item)

            _menuleri_temizle(soup)
            for a in soup.find_all("a", href=True):
                if a.find_parent("p") is not None:
                    continue

                href = a["href"].split("?")[0].rstrip("/")
                if not href or href.startswith("#"):
                    continue

                tam_link = urljoin("https://www.youthall.com", href)
                parsed = urlparse(tam_link)
                if "youthall.com" not in parsed.netloc:
                    continue

                yol = parsed.path.rstrip("/").lower()
                if not _youthall_gercek_ilan_linki_mi(yol) or tam_link in gorulen_linkler:
                    continue

                kart = _kucuk_kart_bul(a)
                satirlar = _satirlari_temizle(kart.get_text("\n"))
                a_satirlar = _satirlari_temizle(a.get_text("\n"))
                if not satirlar and not a_satirlar:
                    continue

                baslik_el = kart.find(["h2", "h3", "h4"])
                baslik = baslik_el.get_text(" ", strip=True) if baslik_el else ""
                if not baslik:
                    for aday in (a_satirlar + satirlar):
                        if len(aday) >= 5 and not aday.lower().startswith("son "):
                            baslik = aday
                            break
                if not baslik:
                    continue

                varsayilan_sirket = "Youthall Programı" if "yetenek" in yol else "Youthall İlanı"
                sirket = _sirket_adi_sec(kart, satirlar, baslik, varsayilan_sirket)

                if not ilan_uygun_mu(baslik, sirket, tam_link):
                    continue

                kart_metin = " ".join(satirlar)
                tarih = next((s for s in satirlar if "son " in s.lower() or "gün" in s.lower()), "")
                konum = sehir_bul(kart_metin, "Türkiye / Genel")
                gorulen_linkler.add(tam_link)
                ilanlar.append({
                    "kaynak": "Youthall",
                    "baslik": baslik,
                    "sirket": sirket,
                    "konum": konum,
                    "tarih": tarih,
                    "link": tam_link,
                    "aciklama": "",
                    "staj_tipi": staj_tipi_tespit(baslik, kart_metin),
                })
                if len(ilanlar) >= 40:
                    break

        return ilanlar, None
    except Exception as e:
        return [], f"Youthall hatası: {e}"


def toptalent_tara(page, anahtar_kelimeler, sehir):
    ilanlar = []
    gorulen_linkler = set()
    hedefler = [
        "https://toptalent.co/is-ilanlari/staj-ilanlari",
        "https://toptalent.co/yetenek-programlari",
    ]

    try:
        for url in hedefler:
            html = _sayfa_ac_ve_icerik_al(page, url, "main, article, .job", bekleme_ms=10000)
            soup = BeautifulSoup(html, "html.parser")

            for item in _json_ld_ilanlari_cikar(soup, "Toptalent", "Türkiye / Genel"):
                if item["link"] not in gorulen_linkler:
                    gorulen_linkler.add(item["link"])
                    ilanlar.append(item)

            _menuleri_temizle(soup)
            for a in soup.find_all("a", href=True):
                if a.find_parent("p") is not None:
                    continue

                tam_link = urljoin("https://toptalent.co", a["href"]).split("?")[0].rstrip("/")
                parsed = urlparse(tam_link)
                if "toptalent.co" not in parsed.netloc:
                    continue

                yol = parsed.path.strip("/")
                if not yol or "-" not in yol:
                    continue
                if "/" in yol and not yol.startswith("yetenek-programlari/"):
                    continue
                if any(yol.startswith(y) for y in TOPTALENT_YASAKLI_YOLLAR if y != "yetenek-programlari"):
                    continue
                if yol == "yetenek-programlari" or tam_link in gorulen_linkler:
                    continue

                kart = _kucuk_kart_bul(a)
                kart_ham = tr_kucult(kart.get_text(" ", strip=True))
                sinyaller = (
                    "basvur", "son ", "turkiye", "istanbul", "izmir", "ankara",
                    "staj", "intern", "program", "uzaktan", "hibrit", "talent",
                )
                if not any(sig in kart_ham for sig in sinyaller):
                    continue

                satirlar = _satirlari_temizle(kart.get_text("\n"))
                a_satirlar = _satirlari_temizle(a.get_text("\n"))
                if not satirlar:
                    continue

                baslik = ""
                for aday in (a_satirlar + satirlar):
                    if len(aday) >= 5 and not aday.lower().startswith("son "):
                        baslik = aday
                        break
                if not baslik:
                    continue

                sirket = _sirket_adi_sec(kart, satirlar, baslik, "Toptalent İlanı")
                if not ilan_uygun_mu(baslik, sirket, tam_link):
                    continue

                kart_metin = " ".join(satirlar)
                tarih = next((s for s in satirlar if s.lower().startswith("son ")), "")
                konum = sehir_bul(kart_metin, "Türkiye / Genel")
                gorulen_linkler.add(tam_link)
                ilanlar.append({
                    "kaynak": "Toptalent",
                    "baslik": baslik,
                    "sirket": sirket,
                    "konum": konum,
                    "tarih": tarih,
                    "link": tam_link,
                    "aciklama": "",
                    "staj_tipi": staj_tipi_tespit(baslik, kart_metin),
                })
                if len(ilanlar) >= 35:
                    break

        return ilanlar, None
    except Exception as e:
        return [], f"Toptalent hatası: {e}"


def _linkedin_kartlari_ayristir(html, varsayilan_konum):
    ilanlar = []
    soup = BeautifulSoup(html, "html.parser")
    kartlar = soup.select("ul.jobs-search__results-list li") or soup.find_all("li")

    for kart in kartlar:
        baslik_el = kart.find("h3", class_="base-search-card__title")
        sirket_el = kart.find("h4", class_="base-search-card__subtitle")
        konum_el = kart.find("span", class_="job-search-card__location")
        link_el = kart.find("a", class_="base-card__full-link") or kart.find("a", href=True)
        tarih_el = kart.find("time")

        if not baslik_el or not link_el:
            continue

        baslik = baslik_el.get_text(strip=True)
        sirket = sirket_el.get_text(strip=True) if sirket_el else "Bilinmiyor"
        tam_link = link_el["href"].split("?")[0]

        if not ilan_uygun_mu(baslik, sirket, tam_link):
            continue

        ham_konum = konum_el.get_text(strip=True) if konum_el else varsayilan_konum
        konum = sehir_bul(ham_konum, ham_konum)

        ilanlar.append({
            "kaynak": "LinkedIn",
            "baslik": baslik,
            "sirket": sirket,
            "konum": konum,
            "tarih": tarih_el.get_text(strip=True) if tarih_el else "",
            "link": tam_link,
            "aciklama": "",
            "staj_tipi": staj_tipi_tespit(baslik, sirket),
        })
        if len(ilanlar) >= 25:
            break

    return ilanlar


def linkedin_gizli_tara(browser, anahtar_kelimeler, sehir):
    global SON_LINKEDIN_ISTEGI
    gecen_sure = time.time() - SON_LINKEDIN_ISTEGI
    if gecen_sure < LINKEDIN_BEKLEME_SURESI:
        kalan = int(LINKEDIN_BEKLEME_SURESI - gecen_sure) + 1
        return [], f"LinkedIn {kalan} sn beklemede."

    SON_LINKEDIN_ISTEGI = time.time()

    if len(anahtar_kelimeler) == 1:
        sorgu = anahtar_kelimeler[0]
    else:
        sorgu = " OR ".join(f'"{k}"' for k in anahtar_kelimeler[:3])

    konum = "Türkiye" if sehir in ("Tüm Türkiye", "Genel / Belirsiz") else f"{sehir}, Türkiye"
    url = (
        f"https://www.linkedin.com/jobs/search/?keywords={quote(sorgu)}"
        f"&location={quote(konum)}&f_TPR=r2592000"
    )
    if sehir not in ("Tüm Türkiye", "Genel / Belirsiz"):
        url += "&distance=25"

    try:
        context = browser.new_context(
            locale="tr-TR",
            viewport={"width": 1366, "height": 900},
            user_agent=HEADERS["User-Agent"],
        )
        try:
            page = context.new_page()
            html = _sayfa_ac_ve_icerik_al(page, url, ".base-card", bekleme_ms=10000)
            ilanlar = _linkedin_kartlari_ayristir(html, konum)
            if ilanlar:
                return ilanlar, None
        finally:
            context.close()
    except Exception:
        pass

    try:
        params = {"keywords": sorgu, "location": konum, "f_TPR": "r2592000", "start": 0}
        if sehir not in ("Tüm Türkiye", "Genel / Belirsiz"):
            params["distance"] = 25
        cevap = requests.get(
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
            params=params,
            headers=HEADERS,
            timeout=12,
        )
        if cevap.status_code == 200:
            return _linkedin_kartlari_ayristir(cevap.text, konum), None
        if cevap.status_code == 429:
            return [], "LinkedIn geçici limit koydu (birkaç dakika sonra tekrar dene)."
    except Exception as e:
        return [], f"LinkedIn hatası: {e}"

    return [], "LinkedIn şu an ilan döndürmedi."


def tum_ilanlari_cek(
    anahtar_kelimeler,
    sehir,
    secili_kaynaklar=None,
    ilerleme_callback=None,
):
    if not PLAYWRIGHT_HAZIR:
        return [], ["Playwright kurulu değil!"], {}

    if isinstance(anahtar_kelimeler, str):
        anahtar_kelimeler = [anahtar_kelimeler.strip() or "yaz stajı"]
    else:
        anahtar_kelimeler = [k.strip() for k in anahtar_kelimeler if k.strip()]
        if not anahtar_kelimeler:
            anahtar_kelimeler = ["yaz stajı"]

    if not secili_kaynaklar:
        secili_kaynaklar = ["Youthall", "Toptalent", "LinkedIn"]

    tarayici_haritasi = {
        "Youthall": youthall_tara,
        "Toptalent": toptalent_tara,
    }

    tum_ilanlar = []
    hatalar = []
    kaynak_ozeti = {}
    toplam = len(secili_kaynaklar)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        try:
            diger_siteler = [k for k in secili_kaynaklar if k != "LinkedIn"]
            adim = 0

            if diger_siteler:
                context = browser.new_context(
                    locale="tr-TR",
                    viewport={"width": 1366, "height": 900},
                    user_agent=HEADERS["User-Agent"],
                )
                try:
                    page = context.new_page()
                    for kaynak in diger_siteler:
                        adim += 1
                        if ilerleme_callback:
                            ilerleme_callback(f"{kaynak} taranıyor ({adim}/{toplam})...")
                        fonk = tarayici_haritasi.get(kaynak)
                        if not fonk:
                            continue
                        sonuc, hata = fonk(page, anahtar_kelimeler, sehir)
                        kaynak_ozeti[kaynak] = len(sonuc)
                        tum_ilanlar.extend(sonuc)
                        if hata:
                            hatalar.append(hata)
                finally:
                    context.close()

            if "LinkedIn" in secili_kaynaklar:
                adim += 1
                if ilerleme_callback:
                    ilerleme_callback(f"LinkedIn taranıyor ({adim}/{toplam})...")
                sonuc, hata = linkedin_gizli_tara(browser, anahtar_kelimeler, sehir)
                kaynak_ozeti["LinkedIn"] = len(sonuc)
                tum_ilanlar.extend(sonuc)
                if hata:
                    hatalar.append(hata)
        finally:
            browser.close()

    return tum_ilanlar, hatalar, kaynak_ozeti