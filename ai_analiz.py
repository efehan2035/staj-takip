import json
import os
import re
import time
from datetime import datetime
import requests
from database import (
    TR_SAAT_DILIMI,
    html_temizle,
    sehirleri_birlestir,
)

VARSAYILAN_MODEL = "gemini-flash-lite-latest"
YEDEK_MODELLER = (
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-3.1-flash-lite",
)
GECERLI_STAJ_TIPLERI = {"yaz", "kisa_donem", "uzun_donem", "belirsiz"}
TARIH_ISO_REGEX = re.compile(r"^20\d{2}-\d{2}-\d{2}$")

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "uygunluk_puani": {
            "type": "INTEGER",
            "description": "1 ile 10 arasında uygunluk puanı.",
        },
        "ozet": {
            "type": "STRING",
            "description": "Tam olarak 2 kısa, net Türkçe cümleden oluşan özet.",
        },
        "son_basvuru_tarihi": {
            "type": "STRING",
            "description": "Kesin son başvuru tarihi YYYY-MM-DD formatında; ilanda yoksa boş string.",
        },
        "staj_tipi": {
            "type": "STRING",
            "enum": ["yaz", "kisa_donem", "uzun_donem", "belirsiz"],
            "description": "İlanın staj dönemi tipi.",
        },
        "sehirler": {
            "type": "STRING",
            "description": "İlanda geçen Türkiye şehirleri (virgülle ayrılmış), belirtilmemişse boş string.",
        },
    },
    "required": [
        "uygunluk_puani",
        "ozet",
        "son_basvuru_tarihi",
        "staj_tipi",
        "sehirler",
    ],
}


def ai_aktif_mi():
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def _modelleri_hazirla():
    ozel = os.environ.get("GEMINI_MODEL", "").strip()
    modeller = []
    if ozel:
        modeller.append(ozel)
    for m in YEDEK_MODELLER:
        if m not in modeller:
            modeller.append(m)
    return modeller or [VARSAYILAN_MODEL]


def _tarih_dogrula(deger):
    metin = str(deger or "").strip()
    if not TARIH_ISO_REGEX.match(metin):
        return ""
    try:
        datetime.strptime(metin, "%Y-%m-%d")
        return metin
    except ValueError:
        return ""


def _ozet_temizle(deger):
    metin = " ".join(str(deger or "").split()).strip()
    if len(metin) > 340:
        metin = metin[:337].rsplit(" ", 1)[0] + "..."
    return metin


def _prompt_olustur(ilan):
    bugun = datetime.now(TR_SAAT_DILIMI).strftime("%Y-%m-%d")
    aciklama = html_temizle(ilan.get("aciklama") or "", max_uzunluk=3600)
    baslik = ilan.get("baslik", "")
    sirket = ilan.get("sirket", "")
    konum = ilan.get("konum", "")
    tarih_ham = ilan.get("tarih", "")
    kaynak = ilan.get("kaynak", "")

    return (
        f"Bugünün tarihi: {bugun}\n"
        "Aşağıdaki staj ilanını bir Endüstri Mühendisliği öğrencisi için analiz et ve yalnızca istenen JSON şemasına göre yanıt ver.\n\n"
        "Aday profili ve puanlama kriterleri (uygunluk_puani: 1-10):\n"
        "- Hedef alanlar: Endüstri mühendisliği, yönetim, planlama, tedarik zinciri, üretim, operasyon, proje yönetimi, süreç iyileştirme, lojistik, kalite, iş analitiği, finans/strateji.\n"
        "- Hedef dönem: Yaz stajı veya kısa dönem (zorunlu) staj.\n"
        "- 9-10: Hedef alanlardan biri + yaz veya kısa dönem staj (özellikle İzmir/Ege veya genel/kurumsal büyük program).\n"
        "- 7-8: Hedef alanlarla çok uyumlu ama dönemi net değil ya da kurumsal genel yetenek/yaz staj programı.\n"
        "- 4-6: Kısmen ilgili (satış/pazarlama/İK ağırlıklı veya ilgili alan ama uzun dönem).\n"
        "- 1-3: Alakasız meslek/departman veya adaya uymayan uzun dönem/part-time rol.\n\n"
        "Alan kuralları:\n"
        "1) ozet: İlan İngilizce olsa bile TAM OLARAK 2 kısa Türkçe cümle yaz. 1. cümle ne iş yapılacağını/departmanı, 2. cümle sınıf/bölüm/dil şartını veya staj süresini belirtsin.\n"
        "2) son_basvuru_tarihi: İlan metninde veya tarih bilgisinde açık bir son başvuru tarihi ya da 'son X gün' ifadesi varsa bugünün tarihine göre kesin YYYY-MM-DD üret. Belirtilmemişse boş string (\"\") döndür, asla tahmin etme.\n"
        "3) staj_tipi: 'yaz', 'kisa_donem', 'uzun_donem' veya 'belirsiz'.\n"
        "4) sehirler: İlanda açıkça geçen Türkiye illeri (ör. 'İzmir' veya 'İstanbul, Ankara'); yoksa boş string.\n\n"
        f"Kaynak: {kaynak}\n"
        f"Şirket: {sirket}\n"
        f"Başlık: {baslik}\n"
        f"Mevcut Konum Bilgisi: {konum}\n"
        f"İlan Tarih Etiketi: {tarih_ham}\n"
        f"Açıklama:\n{aciklama or '(Açıklama metni yok, sadece başlık ve şirket bilgisi mevcut)'}"
    )


def _yanit_ayristir(ham_veri, ilan):
    if isinstance(ham_veri, str):
        metin = ham_veri.strip()
        if metin.startswith("```"):
            metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", metin, flags=re.IGNORECASE).strip()
        veri = json.loads(metin)
    elif isinstance(ham_veri, dict):
        veri = ham_veri
    else:
        return None

    try:
        puan = int(round(float(veri.get("uygunluk_puani"))))
    except (TypeError, ValueError):
        return None
    puan = max(1, min(10, puan))

    ozet = _ozet_temizle(veri.get("ozet", ""))
    son_basvuru = _tarih_dogrula(veri.get("son_basvuru_tarihi", ""))

    tip = str(veri.get("staj_tipi") or "").strip().lower()
    if tip not in GECERLI_STAJ_TIPLERI:
        tip = None

    sehir_ham = str(veri.get("sehirler") or "").strip()
    konum = None
    if sehir_ham:
        birlesik = sehirleri_birlestir(
            sehir_ham,
            ilan.get("baslik", ""),
            ilan.get("aciklama", ""),
            varsayilan=ilan.get("konum") or "Türkiye / Genel",
        )
        if birlesik:
            konum = birlesik

    return {
        "ai_puan": puan,
        "ai_ozet": ozet,
        "son_basvuru_tarihi": son_basvuru,
        "staj_tipi": tip,
        "konum": konum,
    }


def _gemini_istek_at(prompt, api_key, model, timeout=25):
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.15,
            "responseMimeType": "application/json",
            "responseSchema": RESPONSE_SCHEMA,
        },
    }
    resp = requests.post(
        url,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        },
        json=payload,
        timeout=timeout,
    )
    return resp


def ilan_ai_analiz_et(ilan, timeout=25):
    """Tek bir ilanı Gemini API ile analiz eder. Başarısızsa None döner."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    prompt = _prompt_olustur(ilan)
    modeller = _modelleri_hazirla()

    for model in modeller:
        for deneme in range(2):
            try:
                resp = _gemini_istek_at(prompt, api_key, model, timeout=timeout)
            except requests.RequestException as e:
                print(f"Gemini ağ hatası ({model}): {e}")
                break

            if resp.status_code == 200:
                try:
                    govde = resp.json()
                    parca = (
                        govde.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                    )
                    sonuc = _yanit_ayristir(parca, ilan)
                    if sonuc:
                        return sonuc
                except Exception as e:
                    print(f"Gemini JSON ayrıştırma hatası ({model}): {e}")
                break

            if resp.status_code == 429:
                if deneme == 0:
                    time.sleep(5)
                    continue
                print(f"Gemini hız/kota limiti ({model}, HTTP 429), yedek modele geçiliyor...")
                break

            if resp.status_code in (400, 401, 403):
                print(f"Gemini yetki/istek hatası ({model}, HTTP {resp.status_code}): {resp.text[:160]}")
                return None

            print(f"Gemini yanıt hatası ({model}, HTTP {resp.status_code}): {resp.text[:160]}")
            break

    return None


def ilanlari_ai_analiz_et(
    ilanlar,
    mevcut_linkler=None,
    max_analiz=15,
    bekleme_sn=1.5,
    ilerleme_callback=None,
):
    """Yeni (veritabanında olmayan) ilanları Gemini ile puanlar, özetler ve son başvuru tarihini çıkarır."""
    if not ai_aktif_mi() or not ilanlar:
        return 0

    mevcut_linkler = mevcut_linkler or set()
    adaylar = [
        i
        for i in ilanlar
        if i.get("link")
        and i["link"] not in mevcut_linkler
        and i.get("ai_puan") is None
    ][:max_analiz]

    if not adaylar:
        return 0

    basarili = 0
    toplam = len(adaylar)
    for idx, ilan in enumerate(adaylar, 1):
        if ilerleme_callback:
            ilerleme_callback(f"AI analiz yapılıyor ({idx}/{toplam})...")
        sonuc = ilan_ai_analiz_et(ilan)
        if sonuc:
            ilan["ai_puan"] = sonuc["ai_puan"]
            ilan["ai_ozet"] = sonuc["ai_ozet"]
            ilan["son_basvuru_tarihi"] = sonuc["son_basvuru_tarihi"]
            if sonuc.get("staj_tipi") and sonuc["staj_tipi"] != "belirsiz":
                ilan["staj_tipi"] = sonuc["staj_tipi"]
            if sonuc.get("konum"):
                ilan["konum"] = sonuc["konum"]
            basarili += 1
        if idx < toplam and bekleme_sn > 0:
            time.sleep(bekleme_sn)

    return basarili
