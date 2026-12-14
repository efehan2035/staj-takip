import os
import time
import requests
from database import (
    veritabani_hazirla,
    ilanlari_kaydet,
    bulut_aktif_mi,
    _supabase_tablo_url,
    _supabase_headers,
)
from scraper import tum_ilanlari_cek


def yeni_ilanlari_getir(adet):
    resp = requests.get(
        _supabase_tablo_url(),
        params={
            "select": "baslik,sirket,konum,kaynak,staj_tipi,link",
            "order": "id.desc",
            "limit": adet,
        },
        headers=_supabase_headers(),
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def bildirim_gonder(yeni_sayisi, yeni_ilanlar):
    oncelik = {"yaz": 0, "kisa_donem": 1, "belirsiz": 2, "uzun_donem": 3}
    sirali = sorted(
        yeni_ilanlar,
        key=lambda x: (
            0 if "izmir" in (x.get("konum") or "").lower() else 1,
            oncelik.get(x.get("staj_tipi"), 2),
        ),
    )

    satirlar = []
    for item in sirali[:6]:
        satirlar.append(
            f"• {item['sirket']} - {item['baslik']} ({item['konum']})\n  {item['link']}"
        )
    if yeni_sayisi > 6:
        satirlar.append(f"...ve {yeni_sayisi - 6} yeni ilan daha.")

    govde = "\n".join(satirlar)

    # 1) ntfy bildirimi (NTFY_TOPIC tanımlıysa çalışır)
    ntfy_topic = os.environ.get("NTFY_TOPIC", "").strip()
    if ntfy_topic:
        try:
            requests.post(
                f"https://ntfy.sh/{ntfy_topic}",
                data=govde.encode("utf-8"),
                headers={
                    "Title": f"Staj Takip: {yeni_sayisi} Yeni Ilan",
                    "Priority": "default",
                },
                timeout=15,
            )
            print("ntfy bildirimi gönderildi.")
        except Exception as e:
            print(f"ntfy bildirim hatası: {e}")

    # 2) Telegram bildirimi (TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID tanımlıysa çalışır)
    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tg_token and tg_chat:
        try:
            requests.post(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                json={
                    "chat_id": tg_chat,
                    "text": f"Yeni {yeni_sayisi} staj ilanı bulundu:\n\n{govde}",
                    "disable_web_page_preview": True,
                },
                timeout=15,
            )
            print("Telegram bildirimi gönderildi.")
        except Exception as e:
            print(f"Telegram bildirim hatası: {e}")


def calistir():
    if not bulut_aktif_mi():
        raise RuntimeError("SUPABASE_URL ve SUPABASE_KEY tanımlı değil!")

    veritabani_hazirla()

    # 1. Tarama: Tüm Türkiye (Yaz / Kısa Dönem odaklı)
    ilanlar_genel, hatalar_1, ozet_1 = tum_ilanlari_cek(
        ["yaz stajı", "kısa dönem staj", "summer intern"],
        "Tüm Türkiye",
        secili_kaynaklar=["Youthall", "Toptalent", "LinkedIn"],
    )
    print("Genel tarama özeti:", ozet_1)
    if hatalar_1:
        print("Genel tarama notları:", hatalar_1)

    # 2. Tarama: LinkedIn İzmir özel kontrolü (rate-limit için kısa bekleme)
    time.sleep(27)
    ilanlar_izmir, hatalar_2, ozet_2 = tum_ilanlari_cek(
        ["staj", "yaz stajı"],
        "İzmir",
        secili_kaynaklar=["LinkedIn"],
    )
    print("İzmir LinkedIn özeti:", ozet_2)
    if hatalar_2:
        print("İzmir LinkedIn notları:", hatalar_2)

    toplam_liste = ilanlar_genel + ilanlar_izmir
    yeni_sayisi = ilanlari_kaydet(toplam_liste)
    print(f"Toplam {len(toplam_liste)} ilan işlendi, {yeni_sayisi} YENİ ilan Supabase'e eklendi.")

    if yeni_sayisi > 0:
        yeni_ilanlar = yeni_ilanlari_getir(yeni_sayisi)
        bildirim_gonder(yeni_sayisi, yeni_ilanlar)


if __name__ == "__main__":
    calistir()