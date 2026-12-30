"""Tests for the garbled-text OCR queue detector."""

from hydroindex_extract.ocr_queue import garbled_score


def test_garbled_score_flags_corrupt_turkish_page():
    text = (
        "incelenecektir. Arada srrada bu denizlerdeki oksijen mikdanna da "
        "bagr-urulacaktrr; giinkii bu gibi bitgiler denizlerdeki kangmalar "
        "hakkrnda bazen 0.68 1000rt iinitesine egit oldu$u."
    )
    assert garbled_score(text) > 0.1


def test_garbled_score_stays_low_on_clean_turkish():
    text = (
        "Bu çalışmada Akdeniz ve Karadeniz sularının tuzluluk değerleri "
        "karşılaştırılmıştır. Ortalama tuzluluk binde 0,68 olarak bulunmuştur."
    )
    assert garbled_score(text) < 0.05
