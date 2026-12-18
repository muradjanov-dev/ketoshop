"""🚚 «Buyurtmangiz yo'lda — N km qoldi» xabarlarining matnlari (yolda_km.py).

Egasi, 2026-12-18: "har 1km da xabardor qilib tura olamizmi? masalan buyurtmangiz yo'lda 6km qoldi,
keyin 5km qoldi va ruhlantiruvchi so'zlardan aytib tursak har statusda menga 200 xil shunday jumlalar
tuzib ber". Har xabar = holat jumlasi (LEADS[holat]) + ruhlantiruvchi jumla (TAILS):
o'zbekchada har holatga 20 × 60 = 1200, ruschada 10 × 40 = 400 xil. Bitta buyurtma ichida
ruhlantiruvchi jumla takrorlanmaydi (yolda_km.pick).

Holatlar: "km" — 2 km dan uzoq ({km} bilan), "one" — 1 km qoldi, "near" — ~300 m, eshik oldida.
Ruhlantiruvchi jumla holatga mos mavzudan (STATUS_GROUPS).
Bosim, va'da va aniq vaqt yo'q: masofa to'g'ri chiziq bo'yicha, shuning uchun «taxminan».
"""
from __future__ import annotations

LEADS = {
    "uz": {
        "km": (
            "🚚 #{oid} buyurtmangiz yo'lda — taxminan <b>{km} km</b> qoldi.",
            "🛵 Kuryerimiz sizga qarab kelyapti: yana ~<b>{km} km</b>.",
            "📍 Buyurtmangiz #{oid} yaqinlashyapti — ~<b>{km} km</b> qoldi.",
            "🚚 Yo'ldamiz! Manzilingizgacha taxminan <b>{km} km</b>.",
            "🧺 Keto savatingiz yo'lda, oramizda ~<b>{km} km</b> qoldi.",
            "🛣 #{oid}: kuryer harakatda, sizgacha ~<b>{km} km</b>.",
            "🚚 Yana bir qadam yaqinroq — ~<b>{km} km</b> qoldi.",
            "📦 Posilkangiz shoshilyapti: taxminan <b>{km} km</b> qoldi.",
            "🛵 Kuryer yo'lda, manzilingizgacha ~<b>{km} km</b>.",
            "🚚 #{oid} buyurtma kelyapti — ~<b>{km} km</b> masofada.",
            "🌿 Tabiiy mahsulotlaringiz yo'lda: ~<b>{km} km</b> qoldi.",
            "📍 Kuryer xaritada sizga yaqinlashyapti — ~<b>{km} km</b>.",
            "🚚 Buyurtmangiz sizdan taxminan <b>{km} km</b> uzoqlikda.",
            "🛵 Yo'l davom etyapti: yana ~<b>{km} km</b> va yetib kelamiz.",
            "🧭 #{oid}: manzilgacha ~<b>{km} km</b> qoldi.",
            "🚚 Sizga sog'lik olib kelyapmiz — ~<b>{km} km</b> qoldi.",
            "📦 Kuryerimiz yo'lda, oramiz ~<b>{km} km</b>.",
            "🛵 Har daqiqada yaqinroq: hozir ~<b>{km} km</b> qoldi.",
            "🚚 #{oid} buyurtmangiz harakatda — taxminan <b>{km} km</b>.",
            "🌱 Keto mahsulotlaringiz yaqinlashmoqda: ~<b>{km} km</b> qoldi.",
        ),
        "one": (
            "🏁 #{oid}: bor-yo'g'i <b>~1 km</b> qoldi!",
            "🛵 Kuryer juda yaqin — taxminan <b>1 km</b>.",
            "📍 Buyurtmangiz deyarli yetib keldi: ~<b>1 km</b>.",
            "🚚 Oxirgi kilometr! Tez orada eshigingiz oldida bo'lamiz.",
            "🔔 Tayyorlanib turing — kuryer ~<b>1 km</b> uzoqlikda.",
            "🧺 Keto savatingizgacha ~<b>1 km</b> qoldi.",
            "🛵 #{oid}: kuryer mahallangizga kirib kelyapti, ~<b>1 km</b>.",
            "📦 Yana ~<b>1 km</b> — va buyurtmangiz qo'lingizda.",
            "🏁 Marraga oz qoldi: ~<b>1 km</b>.",
            "🚚 Kuryerimiz sizdan ~<b>1 km</b> narida.",
            "📞 Telefoningiz yoningizda bo'lsin — ~<b>1 km</b> qoldi.",
            "🛵 Oxirgi burilishlar — taxminan <b>1 km</b>.",
            "🌿 Tabiiy mahsulotlaringiz deyarli yetdi: ~<b>1 km</b>.",
            "📍 #{oid}: manzilgacha ~<b>1 km</b>.",
            "🚚 Juda yaqinmiz — ~<b>1 km</b> qoldi.",
            "🔔 Kuryer kelyapti, ~<b>1 km</b> — eshikni ochishga tayyormisiz?",
            "🧭 Oramizda ~<b>1 km</b> qoldi.",
            "🛵 Kuryer ko'changizga yaqinlashyapti — ~<b>1 km</b>.",
            "📦 #{oid}: so'nggi ~<b>1 km</b>.",
            "🏁 Yetib kelishimizga ~<b>1 km</b> qoldi.",
        ),
        "near": (
            "🎉 #{oid}: kuryer manzilingizga yetib kelyapti — bir-ikki daqiqa!",
            "🔔 Kuryerimiz eshigingiz yonida — telefoningizni kuzatib turing.",
            "📍 Kuryer sizdan bir necha yuz metr narida.",
            "🛵 Yetib keldik deyarli! Kuryer manzil yonida.",
            "🎁 Buyurtmangiz #{oid} eshik oldida bo'ladi — hozir!",
            "🔔 Kutib oling: kuryer juda yaqin.",
            "🏁 Keldik! Kuryer manzilingizga kirib kelyapti.",
            "📞 Kuryer hozir qo'ng'iroq qilishi mumkin — telefoningiz yoningizdami?",
            "🧺 Keto savatingiz bir necha qadam narida.",
            "🎉 Marra! #{oid} buyurtmangiz yetib keldi deyarli.",
            "🛵 Kuryerimiz mahallangizda — bir-ikki daqiqa.",
            "📍 Kuryer eshigingiz tomon kelyapti.",
            "🔔 Buyurtmangiz deyarli qo'lingizda — kuryer yonginangizda.",
            "🏁 Yo'l tugadi — kuryer manzil yonida.",
            "🎁 Tayyor bo'ling: buyurtmangiz hozir topshiriladi.",
            "🛵 #{oid}: kuryer yetib keldi deyarli, kutib turing.",
            "📦 Posilkangiz eshik ortida bo'ladi — hozir!",
            "🔔 Kuryerimiz sizni izlayapti — juda yaqin.",
            "🎉 Bir-ikki daqiqa — va sog'lom mahsulotlaringiz sizda.",
            "📍 #{oid}: manzilingizga oxirgi qadamlar.",
        ),
    },
    "ru": {
        "km": (
            "🚚 Заказ #{oid} в пути — осталось примерно <b>{km} км</b>.",
            "🛵 Курьер едет к вам: ещё ~<b>{km} км</b>.",
            "📍 Заказ #{oid} приближается — ~<b>{km} км</b>.",
            "🚚 Мы в пути! До вас примерно <b>{km} км</b>.",
            "🧺 Ваша кето-корзина в пути, осталось ~<b>{km} км</b>.",
            "🛣 #{oid}: курьер в движении, до вас ~<b>{km} км</b>.",
            "📦 Посылка спешит к вам: примерно <b>{km} км</b>.",
            "🌿 Натуральные продукты в пути: ~<b>{km} км</b>.",
            "🛵 С каждой минутой ближе: сейчас ~<b>{km} км</b>.",
            "🚚 Везём вам здоровье — осталось ~<b>{km} км</b>.",
        ),
        "one": (
            "🏁 #{oid}: осталось всего <b>~1 км</b>!",
            "🛵 Курьер совсем рядом — примерно <b>1 км</b>.",
            "📍 Заказ почти у вас: ~<b>1 км</b>.",
            "🚚 Последний километр! Скоро будем у двери.",
            "🔔 Приготовьтесь — курьер в ~<b>1 км</b>.",
            "🧺 До вашей кето-корзины ~<b>1 км</b>.",
            "📞 Держите телефон рядом — осталось ~<b>1 км</b>.",
            "📦 Ещё ~<b>1 км</b> — и заказ у вас в руках.",
            "🛵 Последние повороты — примерно <b>1 км</b>.",
            "🏁 До финиша ~<b>1 км</b>.",
        ),
        "near": (
            "🎉 #{oid}: курьер подъезжает — пара минут!",
            "🔔 Курьер у вашего дома — следите за телефоном.",
            "📍 Курьер в нескольких сотнях метров.",
            "🛵 Почти приехали! Курьер рядом с адресом.",
            "🎁 Заказ #{oid} вот-вот будет у двери!",
            "🔔 Встречайте: курьер совсем близко.",
            "📞 Курьер может позвонить прямо сейчас — телефон рядом?",
            "🧺 Ваша кето-корзина в нескольких шагах.",
            "🏁 Дорога позади — курьер у адреса.",
            "🎉 Пара минут — и полезные продукты у вас.",
        ),
    },
}

TAILS = {
    "uz": (
        "💚 Sog'lom tanlovingiz uchun rahmat — bugun ham o'zingizga g'amxo'rlik qildingiz.",
        "🌿 Har bir to'g'ri tanlangan mahsulot — sog'lig'ingizga qo'yilgan sarmoya.",
        "💪 Siz zo'rsiz! Kichik qadamlar katta natija beradi.",
        "🥑 Keto yo'li — sabr va izchillik. Siz shu yo'ldasiz!",
        "✨ Tanangiz sizga rahmat aytadi.",
        "🌱 Shakarsiz hayot — yengillik va quvvat. Davom eting!",
        "💚 Siz o'zingizni sevganingiz uchun shu yerdasiz — bu ajoyib.",
        "🔥 Har kuni bir oz yaxshiroq — bu eng to'g'ri yo'l.",
        "🍃 Tabiiy ovqat — tabiiy kuch.",
        "😊 Bugun mazali va foydali taom tayyorlashingizga ishonamiz!",
        "💧 Bir stakan suv ichib oling — kuryer kelguncha tanangiz minnatdor bo'ladi.",
        "🌞 Sog'lom ovqat — yaxshi kayfiyatning siri.",
        "🧠 To'g'ri ovqatlanish — tiniq fikr va baquvvat kun.",
        "💚 Natija bir kunda kelmaydi, lekin har kun uni yaqinlashtiradi.",
        "🌿 Siz o'zingizga eng yaxshisini tanladingiz.",
        "💪 Intizomingiz bilan faxrlanamiz!",
        "🥗 Bugungi dasturxoningiz ham sog'lom bo'lsin.",
        "✨ Kichik o'zgarishlar — katta farq. Siz buni isbotlayapsiz.",
        "🙏 Bizni tanlaganingiz uchun minnatdormiz.",
        "🌸 Sog'lig'ingiz — eng katta boylik. Uni asrayotganingiz uchun rahmat.",
        # Egasi, 2026-12-18: "mazza qilib mazali taomlar va pishiriqlar pishirasiz, mehmonlarni ham
        # chaqira olasiz, oilangizni xursand qilasiz, qo'shnilarga ham chiqarishga ... natural taomlar".
        "🥧 Endi mazza qilib mazali taomlar va pishiriqlar pishirasiz!",
        "🍰 Bugun shakarsiz, lekin juda shirin pishiriq qilish vaqti!",
        "🏡 Endi oilangizni sog'lom va mazali taomlar bilan xursand qilasiz.",
        "👨‍👩‍👧 Bugungi dasturxon atrofida butun oila xursand bo'lsin!",
        "🍽 Endi mehmonlarni ham bemalol chaqira olasiz — dasturxoningiz to'kin va sog'lom bo'ladi.",
        "🫖 Choyga mehmon chaqiring — keto pishiriqlaringiz hammani hayratda qoldiradi.",
        "🤝 Qo'shnilarga ham chiqarib, ularni tabiiy taomlaringiz bilan xursand qilasiz.",
        "🥮 Shunday mazali pishiriq qilasizki, qo'shnilar retseptini so'rab kelishadi!",
        "👩‍🍳 Oshxonangiz bugun mazali hidlarga to'ladi.",
        "🍞 Uyda o'z qo'lingiz bilan yopilgan tabiiy non — bundan zo'ri yo'q!",
        "🧁 Bolalaringiz shakarsiz shirinlikni ham sevib yeyishadi — ko'rasiz!",
        "🍲 Tabiiy mahsulotdan tayyorlangan taomning ta'mi butunlay boshqacha bo'ladi.",
        "🎂 Bayramga ham, oddiy kunga ham — sog'lom va mazali dasturxon tayyorlaysiz.",
        "🥗 Mehmonlaringiz «buni qanday qildingiz?» deb so'rashadi — siz esa jilmayib qo'yasiz 😊",
        "🍪 Endi sog'lom pishiriqlar bilan yaqinlaringizni siylaysiz.",
        "❤️ Oilangiz uchun pishirilgan har bir sog'lom taom — mehringiz belgisi.",
        "🏠 Uyingizda bugun mazali va sog'lom kun bo'ladi!",
        "🍯 Shirin, lekin zararsiz — endi buni o'zingiz pishira olasiz.",
        "🌿 Natural taomlar — oilangiz sog'lig'iga eng chiroyli sovg'a.",
        "🥘 Qozoningiz to'lsin, dasturxoningiz fayzli bo'lsin!",
        # Egasi, 2026-12-18: "endi tanangiz, oshqozoningiz, aqlingiz ... sizga rahmat aytadi chunki ...".
        "💚 Endi tanangiz sizga rahmat aytadi — chunki unga shakar emas, tabiiy quvvat berasiz.",
        "🫶 Oshqozoningiz sizga rahmat aytadi — chunki og'irlik emas, yengillik his qiladi.",
        "🧠 Aqlingiz sizga rahmat aytadi — chunki shakarsiz ovqat fikrni tiniq qiladi.",
        "❤️ Yuragingiz sizga rahmat aytadi — chunki uni zararli yog' va shakardan asrayapsiz.",
        "✨ Teringiz sizga rahmat aytadi — chunki tabiiy ovqat ichdan go'zallik beradi.",
        "😴 Uyqungiz ham rahmat aytadi — chunki kechki shakarsiz dasturxon tinch uyqu beradi.",
        "⚡ Tanangiz rahmat aytadi — chunki kun bo'yi quvvat bir tekis bo'ladi, charchoq kamayadi.",
        "🦵 Bo'g'imlaringiz rahmat aytadi — chunki ortiqcha vazn yuki asta-sekin yengillashadi.",
        "🫁 Butun organizmingiz rahmat aytadi — chunki unga kerakli narsani berayapsiz.",
        "🙂 Kayfiyatingiz rahmat aytadi — chunki shakar sakrashlarisiz kun ham xotirjam o'tadi.",
        "🩺 Qondagi shakar rahmat aytadi — chunki keto uni barqaror ushlab turadi.",
        "💪 Mushaklaringiz rahmat aytadi — chunki sifatli oqsil va foydali yog' olasiz.",
        "🧘 Asablaringiz rahmat aytadi — chunki to'g'ri ovqat xotirjamlik beradi.",
        "🌿 Ichaklaringiz rahmat aytadi — chunki tolali tabiiy mahsulotlar ularga yoqadi.",
        "👀 Ko'zlaringiz ham quvonadi — chunki dasturxoningiz chiroyli va sog'lom bo'ladi.",
        "🧬 Har bir hujayrangiz rahmat aytadi — chunki unga toza, tabiiy oziq berasiz.",
        "🏃 Oyoqlaringiz rahmat aytadi — chunki yengil tana bilan yurish ham oson.",
        "🧠 Xotirangiz rahmat aytadi — chunki foydali yog'lar miya uchun eng yaxshi yoqilg'i.",
        "💚 Kelajakdagi o'zingiz bugungi o'zingizga rahmat aytadi — chunki bugun to'g'ri tanladingiz.",
        "🫶 Tanangiz, oshqozoningiz va aqlingiz — hammasi birga rahmat aytadi!",
    ),
    "ru": (
        "💚 Спасибо за здоровый выбор — сегодня вы снова позаботились о себе.",
        "🌿 Каждый правильный продукт — вклад в ваше здоровье.",
        "💪 Вы молодец! Маленькие шаги дают большой результат.",
        "🥑 Кето — это терпение и постоянство. Вы на верном пути!",
        "✨ Ваше тело скажет вам спасибо.",
        "🌱 Жизнь без сахара — лёгкость и энергия. Продолжайте!",
        "🔥 Каждый день чуть лучше — самый верный путь.",
        "🍃 Натуральная еда — натуральная сила.",
        "😊 Уверены, сегодня у вас получится вкусное и полезное блюдо!",
        "💧 Выпейте стакан воды, пока курьер в пути — тело будет благодарно.",
        "🌞 Здоровая еда — секрет хорошего настроения.",
        "🧠 Правильное питание — ясная голова и бодрый день.",
        "💚 Результат приходит не за день, но каждый день его приближает.",
        "🌿 Вы выбрали для себя лучшее.",
        "💪 Гордимся вашей дисциплиной!",
        "🥗 Пусть и сегодняшний стол будет полезным.",
        "✨ Маленькие перемены — большая разница. Вы это доказываете.",
        "🙏 Спасибо, что выбираете нас.",
        "🌸 Здоровье — главное богатство. Спасибо, что бережёте его.",
        "🤝 Мы рядом на каждом шаге вашего пути к здоровью.",
        "🥧 Теперь с удовольствием приготовите вкусные блюда и выпечку!",
        "🍰 Самое время испечь что-то без сахара, но очень вкусное!",
        "🏡 Теперь порадуете семью полезными и вкусными блюдами.",
        "🍽 Теперь можно смело звать гостей — стол будет щедрым и полезным.",
        "🫖 Позовите гостей на чай — ваша кето-выпечка всех удивит.",
        "🤝 Угостите и соседей — натуральная еда радует всех.",
        "👩‍🍳 Сегодня ваша кухня наполнится вкусными ароматами.",
        "🧁 Дети полюбят и сладости без сахара — вот увидите!",
        "🥗 Гости спросят «как вы это приготовили?» — а вы просто улыбнётесь 😊",
        "❤️ Каждое полезное блюдо для семьи — знак вашей заботы.",
        "💚 Ваше тело скажет спасибо — ведь вы даёте ему натуральную энергию, а не сахар.",
        "🫶 Желудок скажет спасибо — вместо тяжести придёт лёгкость.",
        "🧠 Ваш ум скажет спасибо — еда без сахара делает мысли ясными.",
        "❤️ Сердце скажет спасибо — вы бережёте его от сахара и вредных жиров.",
        "✨ Кожа скажет спасибо — натуральная еда дарит красоту изнутри.",
        "⚡ Тело скажет спасибо — энергия весь день ровная, усталости меньше.",
        "🙂 Настроение скажет спасибо — без сахарных скачков день спокойнее.",
        "🌿 Кишечник скажет спасибо — ему нравятся натуральные продукты с клетчаткой.",
        "💚 Вы будущий скажете спасибо себе сегодняшнему — за правильный выбор.",
        "🫶 Тело, желудок и ум — все вместе говорят вам спасибо!",
    ),
}




# Mavzular (TAILS dagi tartib bo'yicha): umumiy ruhlantirish, oshxona/oila/mehmon/qo'shnilar,
# «tanangiz rahmat aytadi». Holat sari hikoya: uzoqda — sog'lik va tana; 1 km da — tana va
# oshxona; eshik oldida — mazali taomlar, oila, mehmonlar (egasi, 2026-12-18).
GROUP_SIZES = {"uz": {"umumiy": 20, "oshxona": 20, "tana": 20}, "ru": {"umumiy": 20, "oshxona": 10, "tana": 10}}
GROUP_NAMES = {"umumiy": "Umumiy ruhlantirish", "oshxona": "Mazali taomlar, oila, mehmonlar, qo'shnilar",
               "tana": "«Tanangiz rahmat aytadi, chunki …»"}
STATUS_GROUPS = {"km": ("umumiy", "tana"), "one": ("tana", "oshxona"), "near": ("oshxona", "umumiy")}
STATUS_NAMES = {"km": "Yo'lda: 10 km … 2 km qoldi (har km da)", "one": "1 km qoldi",
                "near": "Eshik oldida (~300 m)"}


def groups(lang: str) -> dict[str, tuple[str, ...]]:
    lg = "ru" if lang == "ru" else "uz"
    out, i = {}, 0
    for name, n in GROUP_SIZES[lg].items():
        out[name] = TAILS[lg][i:i + n]
        i += n
    return out


def tails_for(lang: str, status: str) -> list[str]:
    g = groups(lang)
    return [t for name in STATUS_GROUPS[status] for t in g[name]]


def all_variants(lang: str, status: str) -> list[str]:
    lg = "ru" if lang == "ru" else "uz"
    return [f"{lead}\n\n{tail}" for lead in LEADS[lg][status] for tail in tails_for(lg, status)]
