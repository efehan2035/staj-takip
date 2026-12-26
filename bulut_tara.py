import json
import os
import time
import requests
from database import (
    veritabani_hazirla,
    mevcut_linkleri_getir,
    aciklamasiz_ilanlari_getir,
    ai_analizsiz_ilanlari_getir,
    ilan_detay_guncelle,
    ilan_ai_guncelle,
    ilanlari_kaydet,
    sistem_durumu_guncelle,
    bulut_aktif_mi,
    son_basvuru_formatla,
    _ai_sutun_eksik_mi,
    _supabase_tablo_url,
    _supabase_headers,
)
from scraper import tum_ilanlari_cek, ilanlari_zenginlestir, eksik_aciklamalari_doldur
from ai_analiz import ai_aktif_mi, ilan_ai_analiz_et, ilanlari_ai_analiz_et

try:
    from pywebpush import webpush, WebPushException
    WEBPUSH_HAZIR = True
except ImportError:
    WEBPUSH_HAZIR = False


def yeni_ilanlari_getir(adet):
    resp = requests.get(
        _supabase_tablo_url("ilanlar"),
        params={
            "select": "baslik,sirket,konum,kaynak,staj_tipi,link,ai_puan,ai_ozet,son_basvuru_tarihi",
            "order": "id.desc",
            "limit": adet,
        },
        headers=_supabase_headers(),
        timeout=15,
    )
    if _ai_sutun_eksik_mi(resp):
        resp = requests.get(
            _supabase_tablo_url("ilanlar"),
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


def push_aboneliklerini_getir():
    resp = requests.get(
        _supabase_tablo_url("push_abonelikler"),
        params={"select": "id,endpoint,p256dh,auth", "limit": 50},
        headers=_supabase_headers(),
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def push_abonelik_sil(abonelik_id):
    try:
        requests.delete(
            _supabase_tablo_url("push_abonelikler"),
            params={"id": f"eq.{abonelik_id}"},
            headers=_supabase_headers(),
            timeout=10,
        )
    except Exception:
        pass


def web_push_gonder(baslik, govde, url="./"):
    vapid_private = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if not WEBPUSH_HAZIR or not vapid_private:
        print("Web Push atlandı (pywebpush veya VAPID_PRIVATE_KEY eksik).")
        return 0

    try:
        abonelikler = push_aboneliklerini_getir()
    except Exception as e:
        print(f"Push abonelikleri okunamadı: {e}")
        return 0

    if not abonelikler:
        print("Kayıtlı telefon aboneliği yok (mobil uygulamadan bildirim açılmalı).")
        return 0

    payload = json.dumps(
        {"title": baslik, "body": govde, "url": url},
        ensure_ascii=False,
    )

    gonderilen = 0
    for ab in abonelikler:
        try:
            webpush(
                subscription_info={
                    "endpoint": ab["endpoint"],
                    "keys": {
                        "p256dh": ab["p256dh"],
                        "auth": ab["auth"],
                    },
                },
                data=payload,
                vapid_private_key=vapid_private,
                vapid_claims={"sub": "mailto:stajtakip@example.com"},
                ttl=86400,
            )
            gonderilen += 1
        except WebPushException as ex:
            durum = ex.response.status_code if ex.response is not None else None
            print(f"Web Push hatası (id={ab['id']}, HTTP {durum}): {ex}")
            if durum in (404, 410):
                push_abonelik_sil(ab["id"])
        except Exception as e:
            print(f"Web Push genel hatası (id={ab['id']}): {e}")

    print(f"Web Push: {gonderilen}/{len(abonelikler)} cihaza bildirim gönderildi.")
    return gonderilen


def bildirim_gonder(yeni_sayisi, yeni_ilanlar):
    oncelik = {"yaz": 0, "kisa_donem": 1, "belirsiz": 2, "uzun_donem": 3}
    sirali = sorted(
        yeni_ilanlar,
        key=lambda x: (
            0 if "izmir" in (x.get("konum") or "").lower() else 1,
            oncelik.get(x.get("staj_tipi"), 2),
            -(x.get("ai_puan") or 0),
        ),
    )

    def _puan_etiket(item):
        p = item.get("ai_puan")
        return f"[{p}/10] " if p is not None else ""

    def _son_tarih_etiket(item):
        t = son_basvuru_formatla(item.get("son_basvuru_tarihi"))
        return f" | Son: {t}" if t else ""

    # 1. Kendi bağımsız mobil uygulamana Web Push bildirimi
    kisa_satirlar = [
        f"• {_puan_etiket(item)}{item['sirket']} — {item['baslik']} ({item['konum']}){_son_tarih_etiket(item)}"
        for item in sirali[:3]
    ]
    if yeni_sayisi > 3:
        kisa_satirlar.append(f"+ {yeni_sayisi - 3} yeni ilan daha")
    web_push_gonder(
        f"Staj Takip: {yeni_sayisi} Yeni İlan",
        "\n".join(kisa_satirlar),
        url="./",
    )

    # 2. Opsiyonel yedek kanallar (tanımlıysa)
    detay_satirlar = []
    for item in sirali[:6]:
        satir = (
            f"• {_puan_etiket(item)}{item['sirket']} - {item['baslik']} "
            f"({item['konum']}){_son_tarih_etiket(item)}"
        )
        if item.get("ai_ozet"):
            satir += f"\n  {item['ai_ozet']}"
        satir += f"\n  {item['link']}"
        detay_satirlar.append(satir)
    if yeni_sayisi > 6:
        detay_satirlar.append(f"...ve {yeni_sayisi - 6} yeni ilan daha.")
    govde = "\n".join(detay_satirlar)

    ntfy_topic = os.environ.get("NTFY_TOPIC", "").strip()
    if ntfy_topic:
        try:
            requests.post(
                f"https://ntfy.sh/{ntfy_topic}",
                data=govde.encode("utf-8"),
                headers={"Title": f"Staj Takip: {yeni_sayisi} Yeni Ilan"},
                timeout=15,
            )
        except Exception as e:
            print(f"ntfy hatası: {e}")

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
        except Exception as e:
            print(f"Telegram hatası: {e}")


def calistir():
    if not bulut_aktif_mi():
        raise RuntimeError("SUPABASE_URL ve SUPABASE_KEY tanımlı değil!")

    veritabani_hazirla()

    # Sadece test bildirimi istendiyse tarama yapmadan hemen gönder ve çık
    if os.environ.get("TEST_BILDIRIM", "").strip().lower() == "evet":
        print("Test bildirimi modu aktif...")
        web_push_gonder(
            "Staj Takip Bildirimi Aktif!",
            "Bağımsız mobil uygulaman bulut sistemine başarıyla bağlandı.",
            url="./",
        )
        return

    mevcut_linkler = mevcut_linkleri_getir()

    # 1. Tarama: Tüm Türkiye (Yaz / Kısa Dönem odaklı)
    ilanlar_genel, hatalar_1, ozet_1 = tum_ilanlari_cek(
        ["yaz stajı", "kısa dönem staj", "summer intern"],
        "Tüm Türkiye",
        secili_kaynaklar=["Youthall", "Toptalent", "LinkedIn"],
    )
    print("Genel tarama özeti:", ozet_1)
    if hatalar_1:
        print("Genel tarama notları:", hatalar_1)

    # 2. Tarama: LinkedIn İzmir özel kontrolü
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
    ilanlari_zenginlestir(toplam_liste, mevcut_linkler=mevcut_linkler, max_detay=25)

    if ai_aktif_mi():
        ai_yeni = ilanlari_ai_analiz_et(
            toplam_liste, mevcut_linkler=mevcut_linkler, max_analiz=15
        )
        print(f"Gemini AI: {ai_yeni} yeni ilan analiz edildi.")
    else:
        print("GEMINI_API_KEY tanımlı değil, AI analizi atlandı.")

    yeni_sayisi = ilanlari_kaydet(toplam_liste)
    print(f"Toplam {len(toplam_liste)} ilan işlendi, {yeni_sayisi} YENİ ilan Supabase'e eklendi.")

    eksikler = aciklamasiz_ilanlari_getir(limit=15)
    if eksikler:
        guncellenenler = eksik_aciklamalari_doldur(eksikler)
        for ilan_id, aciklama, konum, tip in guncellenenler:
            try:
                ilan_detay_guncelle(ilan_id, aciklama, konum=konum, staj_tipi=tip)
            except Exception as e:
                print(f"Detay güncelleme hatası (id={ilan_id}): {e}")
        print(f"{len(guncellenenler)} eski ilanın açıklama/şehir/dönem bilgisi tamamlandı.")

    if ai_aktif_mi():
        ai_eksikler = ai_analizsiz_ilanlari_getir(limit=10)
        ai_tamamlanan = 0
        for idx, ilan in enumerate(ai_eksikler, 1):
            sonuc = ilan_ai_analiz_et(ilan)
            if sonuc:
                try:
                    kaydedildi = ilan_ai_guncelle(
                        ilan["id"],
                        sonuc["ai_puan"],
                        sonuc["ai_ozet"],
                        son_basvuru_tarihi=sonuc["son_basvuru_tarihi"],
                        konum=sonuc.get("konum"),
                        staj_tipi=sonuc.get("staj_tipi"),
                    )
                    if kaydedildi:
                        ai_tamamlanan += 1
                except Exception as e:
                    print(f"AI güncelleme hatası (id={ilan['id']}): {e}")
            if idx < len(ai_eksikler):
                time.sleep(1.5)
        if ai_eksikler:
            print(f"Gemini AI: {ai_tamamlanan}/{len(ai_eksikler)} eski ilan analiz edildi.")

    ozet_parcalari = [f"{k}: {v}" for k, v in ozet_1.items()]
    if ozet_2.get("LinkedIn"):
        ozet_parcalari.append(f"İzmir LI: {ozet_2['LinkedIn']}")
    try:
        sistem_durumu_guncelle(yeni_sayisi, " | ".join(ozet_parcalari))
    except Exception as e:
        print(f"Sistem durumu yazılamadı: {e}")

    if yeni_sayisi > 0:
        yeni_ilanlar = yeni_ilanlari_getir(yeni_sayisi)
        bildirim_gonder(yeni_sayisi, yeni_ilanlar)


if __name__ == "__main__":
    calistir()