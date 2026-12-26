-- Supabase SQL Editor'de bir kez çalıştırın:
-- İlanlar tablosuna Gemini AI analiz sütunlarını (puan, 2 cümlelik özet, kesin son başvuru tarihi) ekler.

ALTER TABLE ilanlar
  ADD COLUMN IF NOT EXISTS ai_puan INTEGER,
  ADD COLUMN IF NOT EXISTS ai_ozet TEXT DEFAULT '',
  ADD COLUMN IF NOT EXISTS son_basvuru_tarihi TEXT DEFAULT '';

CREATE INDEX IF NOT EXISTS idx_ilanlar_son_basvuru_tarihi
  ON ilanlar (son_basvuru_tarihi)
  WHERE son_basvuru_tarihi IS NOT NULL AND son_basvuru_tarihi <> '';
