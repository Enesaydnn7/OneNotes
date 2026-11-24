"""Hedef sistem alan haritası: görüşmeden çıkan her alan COMED'de nereye yazılır.

Doktor panelindeki "COMED taslağı" tablosu bu listeden kurulur (comed_view.rows).
Hedef sistem değişirse (başka bir HBYS) yalnız bu dosya değişir: alan anahtarı
bizim taslağımızdaki yerdir, bölüm ve uç hedef sistemdeki karşılığıdır.

ZORUNLU: COMED formunun boş bırakılamayan alanları. Bugünkü liste koddaki
REQUIRED_FIELDS ile kayıt sırasında varsayılan yazılan ve COMED'in reddettiği
alanlardan derlendi; kesin liste doktor/COMED ekibiyle netleşince burası güncellenir.
"""

from __future__ import annotations

import comed_integration

MUAYENE = "forms/document/saveDocumentProcesses"

# (anahtar, alan adı, COMED'deki bölüm, COMED API ucu)
FORM_ALANLARI = (
    ("patient_complaint", "Şikâyet", "Muayene formu", MUAYENE),
    ("complaint_start_date", "Şikâyet başlangıcı", "Muayene formu", MUAYENE),
    ("patient_story", "Öykü", "Muayene formu", MUAYENE),
    ("review_of_system", "Sistem sorgusu", "Muayene formu · Sistem sorgulama", MUAYENE),
    ("psychological_status", "Psikolojik durum", "Muayene formu", MUAYENE),
    ("pain", "Ağrı", "Muayene formu · Ağrı", MUAYENE),
    ("vitals.pulse", "Nabız", "Muayene formu · Vital bulgular", MUAYENE),
    ("vitals.pressure", "Tansiyon", "Muayene formu · Vital bulgular", MUAYENE),
    ("vitals.temperature_v2", "Ateş", "Muayene formu · Vital bulgular", MUAYENE),
    ("vitals.spo2", "SpO2", "Muayene formu · Vital bulgular", MUAYENE),
    ("vitals.weight", "Kilo", "Muayene formu · Vital bulgular", MUAYENE),
    ("vitals.height", "Boy", "Muayene formu · Vital bulgular", MUAYENE),
    ("exam_simple_textarea", "Fizik muayene notu", "Muayene formu", MUAYENE),
    ("treatment_plan_label", "Tedavi planı", "Muayene formu · Tedavi", MUAYENE),
    ("treatment_note_v2", "Tedavi notu", "Muayene formu · Tedavi", MUAYENE),
    ("is_surgery_will_planned", "Ameliyat planı", "Muayene formu · Tedavi", MUAYENE),
    ("is_control_suggested", "Kontrol önerisi", "Muayene formu · Kontrol", MUAYENE),
    ("control_note", "Kontrol notu", "Muayene formu · Kontrol", MUAYENE),
    ("fall_risk", "Düşme riski", "Düşme riski formu", MUAYENE),
)

# (taslaktaki liste, alan adı, COMED'deki bölüm, COMED API ucu, rapordaki bölüm adları)
LISTE_ALANLARI = (
    ("profile.diseases", "Kronik hastalık", "Özgeçmiş", "medical/examination/saveProfileDiseases", ("Özgeçmiş",)),
    ("profile.operations", "Ameliyat", "Özgeçmiş", "medical/examination/saveProfileOperations", ("Özgeçmiş",)),
    ("profile.pharmacy_products", "Kullandığı ilaç", "Özgeçmiş", "medical/examination/saveProfile", ("Özgeçmiş",)),
    ("profile.allergies", "Alerji", "Özgeçmiş", "medical/examination/saveProfileAllergies", ("Özgeçmiş",)),
    ("profile.addictions", "Alışkanlık", "Özgeçmiş", "medical/examination/saveProfileAddictions", ("Özgeçmiş",)),
    ("profile.family_history", "Soygeçmiş", "Soygeçmiş", "medical/examination/saveProfileDiseases", ("Soygeçmiş",)),
    ("diagnoses", "Tanı", "Tanılar", "medical/treatment/savevisitdiagnoses", ("Tanı",)),
    ("requested_services", "Tetkik / hizmet", "İstem", "laboratory | radiology | medical/procedure/saveOrders",
     ("Laboratuvar", "Radyoloji", "Hizmet", "Tetkik")),
    ("requested_drugs", "İlaç", "İlaç istemi", "pharmacy/medication/saveOrders", ("İlaç",)),
)

# Tetkik/hizmet istemi hangi COMED ekranına gitti (rapordaki bölüm adına göre).
ISTEM_UCLARI = {
    "Laboratuvar": ("Laboratuvar istemi", "laboratory/saveOrders"),
    "Radyoloji": ("Radyoloji istemi", "radiology/saveOrders"),
    "Hizmet": ("Hizmet istemi", "medical/procedure/saveOrders"),
}

ZORUNLU = set(comed_integration.REQUIRED_FIELDS) | {
    "vitals.pulse",            # boşsa form kaydedilmiyor; varsayılan 100 yazılıyor
    "pain",                    # ağrı skoru COMED'de doktor tarafından girilmeli
    "fall_risk",               # düşme riski formu zorunlu
    "profile.family_history",  # soygeçmiş boş bırakılamıyor
    "diagnoses",               # COMED muayene kaydı için en az bir tanı istiyor
}
