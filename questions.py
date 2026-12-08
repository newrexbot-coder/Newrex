# NEWREX — DO'STLIK TESTI (20 ta savol)

QUESTIONS = [
    ("Mening eng sevimli rangim qaysi?",
     ["Qora", "Oq", "Ko‘k", "Qizil"]),
    ("Qaysi faslni ko‘proq yoqtiraman?",
     ["Bahor", "Yoz", "Kuz", "Qish"]),
    ("Qaysi taomni ko‘proq yoqtiraman?",
     ["Milliy taomlar (osh, manti, lag‘mon)", "Fast food (burger, pizza, lavash)", "Sushi", "Boshqa"]),
    ("Qaysi ichimlikni ko‘proq yoqtiraman?",
     ["Gazli ichimliklar", "Energetik ichimliklar", "Choy", "Oddiy suv"]),
    ("Qaysi birini afzal ko‘raman?",
     ["Anime", "Kino", "Serial", "Multfilm"]),
    ("Men qanday insonman?",
     ["Jiddiy", "Hazilkash", "Tinch", "Aralash"]),
    ("Jahlim chiqqanda nima qilaman?",
     ["Jim bo‘laman", "Gaplashmay qo‘yaman", "Jahlimni ko‘rsataman", "Tez unutaman"]),
    ("Men ko‘proq qaysi biriman?",
     ["Introvert", "Ekstrovert", "Ambivert"]),
    ("Qaysi xususiyat menga ko‘proq mos?",
     ["Sabrli", "Qaysar", "Mehribon", "Talabchan"]),
    ("Men uchun qaysi birini qadrlash muhimroq?",
     ["Ishonch", "Hurmat", "Sadoqat", "Erkinlik"]),
    ("Kelajakda nimaga erishishni xohlayman?",
     ["Boy bo‘lish", "Mashhur bo‘lish", "Kuchli mutaxassis bo‘lish", "Baxtli hayot qurish"]),
    ("Qaysi davlatga borishni xohlayman?",
     ["AQSH", "Yaponiya", "Buyuk Britaniya (UK)", "Boshqa davlat"]),
    ("Qaysi kasb menga ko‘proq yoqadi?",
     ["Dasturchi", "Tadbirkor", "Shifokor", "Boshqa"]),
    ("Men uchun qaysi biri muhimroq?",
     ["Pul", "Vaqt", "Bilim", "Baxt"]),
    ("Men uchun haqiqiy do‘st qanday bo‘lishi kerak?",
     ["Sodiq", "Kulgili", "Ishonchli", "Hammasi"]),
    ("Men ko‘proq qayerda vaqt o‘tkazishni yoqtiraman?",
     ["Uyda", "Ko‘chada", "Do‘stlar bilan", "Internetda"]),
    ("Bo‘sh vaqtimda nima qilaman?",
     ["O‘yin o‘ynayman", "Video ko‘raman", "Kitob o‘qiyman", "Boshqa mashg‘ulot"]),
    ("Men ertalabmi yoki kechqurun faolroqman?",
     ["Ertalab", "Kunduzi", "Kechqurun", "Tunda"]),
    ("Agar katta pul yutib olsam, birinchi nima qilaman?",
     ["Uy sotib olaman", "Mashina olaman", "Biznes boshlayman", "Sayohat qilaman"]),
    ("Men qaysi superqobiliyatni tanlagan bo‘lardim?",
     ["Ko‘rinmas bo‘lish", "Vaqtni boshqarish", "Teleportatsiya", "Fikrlarni o‘qish"]),
]

POINTS_PER_QUESTION = 5  # 20 x 5 = 100%

# (minimal foiz, emoji, nom, izoh) — katta foizdan kichigiga
LEVELS = [
    (100, "💎", "Qadrdon do‘st", "Sizlar bir-biringizni mukammal bilasizlar!"),
    (90, "🔥", "Jonajon do‘st", "Deyarli hamma narsani bilasiz!"),
    (70, "🤝", "Yaqin do‘st", "Yaxshi do‘stsizlar, lekin bilmaydigan narsalar hali bor."),
    (50, "🙂", "Oddiy do‘st", "O‘rtacha do‘stlik. Ko‘proq gaplashing!"),
    (30, "👋", "Tanish", "Siz ko‘proq tanishsizlar."),
    (0, "😅", "Begona", "Bir-biringizni deyarli tanimaysizlar!"),
]


def level_for(percent: int):
    for lo, emoji, name, line in LEVELS:
        if percent >= lo:
            return emoji, name, line
    return LEVELS[-1][1:]
