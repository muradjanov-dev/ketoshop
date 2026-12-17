"""
Localization strings for Uzbek and Russian
"""

TEXTS = {
    # ===== START & LANGUAGE =====
    "choose_language": {
        "uz": "🇺🇿 Tilni tanlang / 🇷🇺 Выберите язык",
        "ru": "🇺🇿 Tilni tanlang / 🇷🇺 Выберите язык",
    },
    "language_set": {
        "uz": "✅ Til o'zbek tiliga o'zgartirildi",
        "ru": "✅ Язык изменён на русский",
    },

    # ===== MAIN MENU =====
    "welcome": {
        "uz": "🌿 <b>KETO shop - sog'lom hayot tanlovi!</b>\n\n"
              "🥗 <b>SIZ tabiiy, keto va dietik mahsulotlarning katta assortimentini "
              "hamyonbop narxda bir joyda jamlagan universal manzildasiz❗️😎</b>\n\n"
              "💚 Organizmingiz uchun zararsiz va sifatli tanlov.\n"
              "📦 Unlar, yog'lar, urug'lar va superfudlar.\n"
              "🎯 Maqsad - sog'lom turmushni oson qilish.\n"
              "👇 Menyuni tanlang va xaridni boshlang.\n\n"
              "🚚 Yetkazib berish butun O'zbekiston bo'ylab\n"
              "📞 +998993641343",
        "ru": "🌿 <b>KETO shop - выбор здоровой жизни!</b>\n\n"
              "🥗 <b>ВЫ находитесь в универсальном месте, где собран большой "
              "ассортимент натуральных, кето и диетических продуктов "
              "по доступным ценам❗️😎</b>\n\n"
              "💚 Безопасный и качественный выбор для вашего организма.\n"
              "📦 Мука, масла, семена и суперфуды.\n"
              "🎯 Цель — сделать здоровую жизнь проще.\n"
              "👇 Выберите меню и начните покупки.\n\n"
              "🚚 Доставка по всему Узбекистану\n"
              "📞 +998993641343",
    },
    "main_menu": {
        "uz": "📋 Asosiy menyu:",
        "ru": "📋 Главное меню:",
    },

    # ===== MENU BUTTONS =====
    "btn_store": {"uz": "🌿 Do'kon", "ru": "🌿 Магазин"},
    "btn_catalog": {"uz": "🛒 Katalog", "ru": "🛒 Каталог"},
    "btn_discounts": {"uz": "🔥 Chegirmalar", "ru": "🔥 Скидки"},
    "btn_cart": {"uz": "🛍 Savat", "ru": "🛍 Корзина"},
    "btn_my_orders": {"uz": "📦 Buyurtmalarim", "ru": "📦 Мои заказы"},
    "btn_kabinetim": {"uz": "👤 Kabinetim", "ru": "👤 Кабинет"},
    "btn_achievements": {"uz": "🏆 Yutuqlarim", "ru": "🏆 Мои достижения"},
    "btn_seller_panel": {"uz": "📊 Sotuvchi paneli", "ru": "📊 Панель продавца"},
    "btn_language": {"uz": "🌐 Tilni o'zgartirish", "ru": "🌐 Сменить язык"},
    "btn_help": {"uz": "📖 Qo'llanma", "ru": "📖 Руководство"},
    "btn_back": {"uz": "◀️ Orqaga", "ru": "◀️ Назад"},
    "btn_contact_admin": {"uz": "📞 Admin bilan bog'lanish", "ru": "📞 Связаться с админом"},
    "btn_back_to_menu": {"uz": "🏠 Asosiy menyu", "ru": "🏠 Главное меню"},
    # Aksiya (2026-08-31) — only rendered into the main menu while a campaign
    # is actually running; see keyboards.main_menu_keyboard.
    "btn_promo": {"uz": "🎁 Aksiya", "ru": "🎁 Акция"},

    # Persistent reply-keyboard buttons (2026-08-31). These sit under the text
    # input forever, so a buyer who doesn't know to type /start always has a
    # visible way back into the bot — see keyboards.persistent_menu_keyboard.
    "btn_kb_menu": {"uz": "🏠 Bosh menyu", "ru": "🏠 Главное меню"},
    "btn_kb_cart": {"uz": "🛒 Savat", "ru": "🛒 Корзина"},
    "persistent_kb_hint": {
        "uz": "👇 Pastdagi <b>🏠 Bosh menyu</b> tugmasi doim shu yerda turadi — istalgan payt bosib, boshiga qaytishingiz mumkin. Hech narsa yozish shart emas.",
        "ru": "👇 Кнопка <b>🏠 Главное меню</b> внизу всегда на месте — нажмите в любой момент, чтобы вернуться в начало. Ничего печатать не нужно.",
    },
    "promo_none": {
        "uz": "🎁 Hozircha faol aksiya yo'q.\n\nYangi aksiyalar haqida birinchi bo'lib xabar olish uchun kanalimizga obuna bo'ling.",
        "ru": "🎁 Сейчас нет активных акций.\n\nПодпишитесь на наш канал, чтобы узнавать о новых первыми.",
    },

    # ===== CATEGORIES =====
    "categories_title": {
        "uz": "📂 Kategoriyani tanlang:",
        "ru": "📂 Выберите категорию:",
    },
    "cat_keto_flour": {"uz": "🥣 Keto & glyutensiz unlar", "ru": "🥣 Кето и безглютеновые муки"},
    "cat_coconut": {"uz": "🥥 Kokos mahsulotlari", "ru": "🥥 Кокосовые продукты"},
    "cat_pp_flour": {"uz": "🥗 PP unlar", "ru": "🥗 ПП мука"},
    "cat_supplements": {"uz": "💊 Oziq-ovqat qo'shimchalari", "ru": "💊 Пищевые добавки"},
    "cat_oils": {"uz": "🛢 Yog'lar", "ru": "🛢 Масла"},
    "cat_vinegar": {"uz": "🍎 Sirkalar", "ru": "🍎 Уксусы"},
    "cat_seeds": {"uz": "🌱 Don & urug'lar", "ru": "🌱 Семена и зёрна"},
    "cat_sweeteners": {"uz": "🍬 Shirinlashtirgichlar", "ru": "🍬 Подсластители"},
    "cat_salt": {"uz": "🧂 Tuz", "ru": "🧂 Соль"},
    "cat_fish": {"uz": "🐟 Baliq mahsulotlari", "ru": "🐟 Рыба"},
    "cat_pastes": {"uz": "🥫 Pastalar", "ru": "🥫 Пасты"},
    "cat_sourdough": {"uz": "🫙 Xamirturush — Zakvaska", "ru": "🫙 Закваска"},
    "cat_ready_made": {"uz": "🍽 Tayyor mahsulotlar", "ru": "🍽 Готовые продукты"},
    "cat_diet_rice": {"uz": "🍚 Parhezbop guruchlar", "ru": "🍚 Диетический рис"},
    "cat_honey": {"uz": "🍯 Asal mahsulotlari", "ru": "🍯 Медовые продукты"},

    # ===== CATALOG & PRODUCTS =====
    "products_list_title": {
        "uz": "📋 Mahsulotlarni tanlang:",
        "ru": "📋 Выберите товар:",
    },
    "no_products": {
        "uz": "😔 Bu kategoriyada hozircha mahsulotlar yo'q",
        "ru": "😔 В этой категории пока нет товаров",
    },
    "discounts_title": {
        "uz": "🔥 <b>Chegirmadagi mahsulotlar</b>",
        "ru": "🔥 <b>Товары со скидкой</b>",
    },
    "no_discounts": {
        "uz": "😔 Hozircha chegirmadagi mahsulotlar yo'q",
        "ru": "😔 Пока нет товаров со скидкой",
    },
    "product_card": {
        "uz": "📦 <b>{name}</b>\n\n"
              "📝 {description}\n\n"
              "💰 Narxi: {price} so'm\n"
              "📏 Birlik: {unit}\n"
              "✅ Mavjud: {available}",
        "ru": "📦 <b>{name}</b>\n\n"
              "📝 {description}\n\n"
              "💰 Цена: {price} сум\n"
              "📏 Единица: {unit}\n"
              "✅ В наличии: {available}",
    },
    "product_discount_short": {
        "uz": "🔥 <b>−{percent}%</b> · 💚 <b>{saved} so'm tejaysiz</b>",
        "ru": "🔥 <b>−{percent}%</b> · 💚 <b>экономия {saved} сум</b>",
    },
    "product_discount_line": {
        "uz": "🔥 <b>−{percent}%</b> · 💚 <b>{saved} so'm tejaysiz</b>\n"
              "<s>{old}</s> → <b>{new} so'm</b>",
        "ru": "🔥 <b>−{percent}%</b> · 💚 <b>экономия {saved} сум</b>\n"
              "<s>{old}</s> → <b>{new} сум</b>",
    },
    "btn_add_to_cart": {"uz": "🛒 Savatga qo'shish", "ru": "🛒 В корзину"},
    "btn_in_cart_qty": {"uz": "✓ Savatda: {n} ta", "ru": "✓ В корзине: {n} шт"},
    "btn_coming_soon": {"uz": "⏳ Tez orada qaytadi", "ru": "⏳ Скоро вернётся"},
    # Sold out, said warmly (owner, 2026-10-14: "kreativroq va samimiyroq").
    # The same five notes as the Mini App's detail sheet (soonTitle0..4),
    # picked by product id — see product_card.SOLD_OUT_NOTES.
    "product_out_of_stock_0": {
        "uz": "🤍 <b>Siz yolg'iz emassiz</b>\nBu mahsulotni siz kabi ko'pchilik yaxshi ko'radi — "
              "shuning uchun javonda bittasi ham qolmadi. Yangisini olib kelyapmiz, ko'p kuttirmaymiz.",
        "ru": "🤍 <b>Вы не одни</b>\nЭтот товар любят многие — как и вы. Поэтому на полке не осталось "
              "ни одного. Мы уже везём новый и долго ждать не заставим.",
    },
    "product_out_of_stock_1": {
        "uz": "🌿 <b>Qisqa ta'tilga chiqdi</b>\nBu mahsulot shuncha dasturxonni bezadiki, ozgina dam olishga "
              "haqli. Kuch to'plab, tez orada javonga qaytadi — biz ham uni intiqlik bilan kutyapmiz.",
        "ru": "🌿 <b>Ушёл в короткий отпуск</b>\nЭтот товар украсил столько столов, что заслужил немного "
              "отдыха. Наберётся сил и скоро вернётся на полку — мы ждём его вместе с вами.",
    },
    "product_out_of_stock_2": {
        "uz": "🙏 <b>Kechirasiz, biz ulgurmadik</b>\nBu mahsulot biz kutgandan ham tezroq tarqalib ketdi. Aybni "
              "bo'ynimizga olamiz va yangisini shoshilib olib kelyapmiz — tez orada shu yerda bo'ladi.",
        "ru": "🙏 <b>Простите, не успели</b>\nЭтот товар разлетелся быстрее, чем мы ожидали. Это наша "
              "недоработка — уже спешим привезти новый, совсем скоро он будет здесь.",
    },
    "product_out_of_stock_3": {
        "uz": "🧺 <b>Javon bo'shadi, savatlar to'ldi</b>\nKeto oilamiz bu mahsulotni bir zumda olib ketdi. "
              "Yangi partiya yo'lda — tez orada yana sizning dasturxoningizda bo'ladi.",
        "ru": "🧺 <b>Полка пуста — корзины полны</b>\nНаша кето-семья разобрала этот товар в один миг. "
              "Новая партия в пути — скоро он снова будет на вашем столе.",
    },
    "product_out_of_stock_4": {
        "uz": "💛 <b>Biz ham uni sog'indik</b>\nMahsulot hozircha javonda yo'q, lekin xayrlashganimiz yo'q. Yangisi "
              "allaqachon yo'lda — sal sabr qiling, tez orada yana uchrashamiz.",
        "ru": "💛 <b>Мы тоже по нему скучаем</b>\nТовар ненадолго ушёл с полки, но мы не прощаемся. Новая партия уже "
              "в пути — ещё немного терпения, и скоро снова встретимся.",
    },
    # "Kelganda xabar bering" (owner, 2026-10-14) — restock_notify.py.
    "btn_restock_wait": {"uz": "🔔 Kelganda menga xabar bering", "ru": "🔔 Сообщите, когда появится"},
    "btn_restock_waiting": {"uz": "✅ Qaytishi bilan xabar beramiz", "ru": "✅ Сообщим, как только вернётся"},
    "btn_held_out": {"uz": "⏳ Hozircha band", "ru": "⏳ Сейчас забронировано"},
    # Band (another buyer's cart holds the last pieces): wait for it to free up
    # (owner, 2026-10-16: "so'ragan odamga push borsin siz so'ragan mahsulot qaytdi deb").
    "btn_held_wait": {"uz": "⏳ Band · 🔔 Bo'shasa xabar bering", "ru": "⏳ Занято · 🔔 Сообщите, когда освободится"},
    "btn_held_waiting": {"uz": "✅ Bo'shashi bilan xabar beramiz", "ru": "✅ Сообщим, как только освободится"},
    # Told when a band product is free again — the hold ran out, its holder let
    # it go, or the admin added stock (owner, 2026-10-16: "admin tomonidan
    # bo'lsa ham ... 6 soatdan avval unda ham mijozga xabar beraver").
    "restock_held_lead": {
        "uz": "🔔 <b>Siz so'ragan mahsulot sotuvga qaytdi!</b>\n"
              "Hozir savatga qo'shsangiz, {hours} soat siz uchun band turadi 🤍",
        "ru": "🔔 <b>Товар, который вы просили, снова в продаже!</b>\n"
              "Добавьте его в корзину сейчас — он будет закреплён за вами на {hours} ч 🤍",
    },
    "restock_wait_added": {
        "uz": "🔔 Yozib qo'ydik! Mahsulot qaytishi bilan sizga birinchilardan bo'lib xabar beramiz 🤍",
        "ru": "🔔 Записали! Как только товар вернётся, вы узнаете об этом одним из первых 🤍",
    },
    "restock_wait_already": {
        "uz": "✅ Siz ro'yxatdasiz — mahsulot qaytishi bilan xabar beramiz 🤍",
        "ru": "✅ Вы уже в списке — сообщим, как только товар вернётся 🤍",
    },
    "restock_wait_in_stock": {
        "uz": "🎉 Xushxabar — mahsulot allaqachon qaytdi! Savatga qo'shishingiz mumkin.",
        "ru": "🎉 Хорошая новость — товар уже вернулся! Можно добавить в корзину.",
    },
    "restock_back_lead": {
        "uz": "🎉 <b>Siz qiziqqan mahsulot do'konimizga qaytdi!</b>\n"
              "Siz so'ragan edingiz — biz unutmadik 🤍 Bu safar ham tez tugashi mumkin, ulgurib qoling!",
        "ru": "🎉 <b>Товар, которым вы интересовались, снова в магазине!</b>\n"
              "Вы просили — мы не забыли 🤍 Он может снова быстро закончиться — успейте!",
    },
    "btn_prev": {"uz": "⬅️", "ru": "⬅️"},
    "btn_next": {"uz": "➡️", "ru": "➡️"},
    "page_info": {"uz": "{current}/{total}", "ru": "{current}/{total}"},
    "choose_quantity": {
        "uz": "Miqdorni tanlang:",
        "ru": "Выберите количество:",
    },
    "added_to_cart": {
        "uz": "✅ <b>{name}</b> savatga qo'shildi ({quantity} {unit})",
        "ru": "✅ <b>{name}</b> добавлен в корзину ({quantity} {unit})",
    },
    "btn_view_cart": {"uz": "🛍 Savatga o'tish", "ru": "🛍 Перейти в корзину"},
    # Cart shortcut with a live badge — a buyer who can see "3 ta · 245 000
    # so'm" on the button knows there is something waiting and what it costs,
    # which the bare "Savatga o'tish" never told them.
    "btn_view_cart_badge": {
        "uz": "🛒 Savat · {n} ta · {total} so'm",
        "ru": "🛒 Корзина · {n} шт · {total} сум",
    },
    # Egasi, 2026-12-04: "savat broni necha soatga ushlab turilishini ham avval ogohlantir" —
    # bron tugashidan oldin emas, savatga qo'shilgan zahoti aytiladi (database.RESERVE_HOURS).
    "cart_hold_note": {
        "uz": "😊 Savatdagi mahsulotlar {hours} soat siz uchun saqlanadi, keyin sotuvga qaytadi.",
        "ru": "😊 Товары в корзине закреплены за вами на {hours} ч, потом вернутся в продажу.",
    },
    # Egasi, 2026-12-17: "savatga qo'shishni buyurtma deb o'ylashyapti — doim ogohlantir,
    # nima bosish kerakligini ayt" (handlers/cart.hold_note — savat va har qo'shishda).
    "cart_not_order": {
        "uz": "⚠️ <b>Bu hali buyurtma emas!</b> Mahsulotlar faqat savatingizda turibdi. "
              "Buyurtma berish uchun 🛒 Savat → <b>«✅ Buyurtma berish»</b> tugmasini bosing, "
              "manzil va to'lovni tanlang. «Buyurtma qabul qilindi» degan xabar kelgandagina buyurtma berilgan bo'ladi.",
        "ru": "⚠️ <b>Это ещё не заказ!</b> Товары просто лежат в корзине. "
              "Чтобы заказать, нажмите 🛒 Корзина → <b>«✅ Оформить заказ»</b>, выберите адрес и оплату. "
              "Заказ оформлен, только когда придёт сообщение «Заказ принят».",
    },
    "added_to_cart_toast": {
        "uz": "✅ Savatda: {n} ta · {total} so'm",
        "ru": "✅ В корзине: {n} шт · {total} сум",
    },
    "btn_continue_shopping": {"uz": "🔙 Xaridni davom ettirish", "ru": "🔙 Продолжить покупки"},
    "btn_custom_qty": {"uz": "✏️ Boshqa miqdor", "ru": "✏️ Другое количество"},
    "enter_custom_qty": {
        "uz": "Miqdorni kiriting (masalan: 1.5, 4, 7.5):",
        "ru": "Введите количество (например: 1.5, 4, 7.5):",
    },
    "invalid_qty": {
        "uz": "❌ Noto'g'ri miqdor. Iltimos, raqam kiriting (masalan: 2.5)",
        "ru": "❌ Неверное количество. Введите число (например: 2.5)",
    },
    "qty_exceeds_stock": {
        "uz": "❌ Omborda faqat <b>{available} {unit}</b> mavjud.\nIltimos, mos miqdorni kiriting:",
        "ru": "❌ В наличии только <b>{available} {unit}</b>.\nПожалуйста, введите подходящее количество:",
    },
    "checkout_stock_gone": {
        "uz": "🏃‍♀️ Voy, ulgurmay qoldik! Savatingizdagi bir mahsulotni boshqa keto-ixlosmand sizdan bir qadam oldin olib ketdi. Savatingizga bir ko'z tashlab, qayta urinib ko'ring 🛒",
        "ru": "🏃‍♀️ Ой, не успели! Один товар из вашей корзины только что забрал другой любитель кето. Загляните в корзину и попробуйте ещё раз 🛒",
    },
    "checkout_stock_gone_out": {
        "uz": "🏃‍♀️ Voy! <b>«{name}»</b> shunchalik mashhurki, oxirgisini boshqa xaridor sizdan bir qadam oldin olib ketdi. Uni savatdan olib tashlang — qolgan mahsulotlaringiz sizni kutyapti 🛒",
        "ru": "🏃‍♀️ Ой! <b>«{name}»</b> настолько популярен, что последний экземпляр только что забрал другой покупатель. Уберите его из корзины — остальные товары вас ждут 🛒",
    },
    "checkout_stock_gone_low": {
        "uz": "😅 <b>«{name}»</b> dan omborda atigi <b>{available}</b> ta qoldi, siz esa {requested} ta tanlagansiz. Sonini {available} taga tushiring va buyurtmani bemalol yakunlang ✨",
        "ru": "😅 <b>«{name}»</b> на складе осталось всего <b>{available}</b> шт., а у вас в корзине {requested}. Уменьшите количество до {available} — и спокойно оформляйте заказ ✨",
    },
    "btn_admin_bulk_discount": {"uz": "🔥 To'plam chegirma", "ru": "🔥 Массовая скидка"},
    "btn_admin_keto": {"uz": "🎁 Keto boshqaruvi", "ru": "🎁 Управление Keto"},
    "btn_admin_promo": {"uz": "🎁 Aksiya / Bonus", "ru": "🎁 Акция / Бонус"},
    "btn_keto_toggle_on": {"uz": "🚀 Yoqish", "ru": "🚀 Включить"},
    "btn_keto_toggle_off": {"uz": "⏹ O'chirish", "ru": "⏹ Выключить"},
    "btn_admin_manual_order": {"uz": "📝 Qo'lda buyurtma kiritish", "ru": "📝 Добавить заказ вручную"},
    "btn_admin_website": {"uz": "🌐 Admin sayti (Dashboard)", "ru": "🌐 Сайт администратора (Dashboard)"},
    # Same site, but opened from the products menu — the label says what you
    # go there to do, because bulk text/photo work only exists on the site.
    "btn_admin_website_products": {
        "uz": "🌐 Saytda boshqarish (tavsif, rasm)",
        "ru": "🌐 Управлять на сайте (описания, фото)",
    },
    "btn_admin_b2b_order": {"uz": "🏢 B2B savdo kiritish", "ru": "🏢 Добавить B2B продажу"},
    "btn_admin_list_quote": {"uz": "🧾 Ro'yxatdan hisob", "ru": "🧾 Расчёт по списку"},
    "list_quote_prompt": {
        "uz": "🧾 <b>Ro'yxatdan hisob</b>\n\nMijozning ro'yxatini bitta xabar qilib yuboring — har bir mahsulot yangi qatorda.\n\nMisol:\n<code>Bodom uni 500gr\nZigir uni 1kg\nHimalay tuz 1kg</code>\n\n💡 Har bir qator katalogdan eng yaqin mahsulotga moslanadi, miqdor 1 dona deb olinadi (keyin savatda o'zgartirasiz).",
        "ru": "🧾 <b>Расчёт по списку</b>\n\nОтправьте список клиента одним сообщением — каждый товар с новой строки.\n\nПример:\n<code>Миндальная мука 500г\nЛьняная мука 1кг\nГималайская соль 1кг</code>\n\n💡 Каждая строка сопоставляется с ближайшим товаром, количество берётся как 1 шт (потом измените в корзине).",
    },
    "list_quote_total": {
        "uz": "\n💰 <b>Jami (topilganlar): {total} so'm</b>",
        "ru": "\n💰 <b>Итого (найдено): {total} сум</b>",
    },
    "list_quote_not_found_hdr": {
        "uz": "\n⚠️ <b>Topilmadi:</b>",
        "ru": "\n⚠️ <b>Не найдено:</b>",
    },
    "list_quote_empty": {
        "uz": "😔 Hech qanday mahsulot topilmadi. Nomlarni tekshirib qayta yuboring.",
        "ru": "😔 Ничего не найдено. Проверьте названия и отправьте снова.",
    },
    "list_quote_add_btn": {"uz": "🛒 Topilganlarni savatga qo'shish", "ru": "🛒 Добавить найденное в корзину"},
    "list_quote_added": {
        "uz": "✅ {n} ta mahsulot savatga qo'shildi.",
        "ru": "✅ {n} товаров добавлено в корзину.",
    },
    "list_quote_manual_hdr": {
        "uz": "⚠️ <b>Quyidagilar topilmadi — qo'lda qidirib qo'shing:</b>",
        "ru": "⚠️ <b>Не найдено — добавьте вручную через поиск:</b>",
    },
    "list_quote_search_btn": {"uz": "🔍 Qidirib qo'shish", "ru": "🔍 Найти и добавить"},
    # Cart-only label — "add another product" (opens search). Kept separate from
    # list_quote_search_btn so the admin list-quote screen keeps its own wording.
    "cart_add_more_btn": {"uz": "➕ Yana mahsulot qo'shish", "ru": "➕ Добавить ещё товар"},
    "btn_admin_excel": {"uz": "📊 Excel hisobot", "ru": "📊 Excel отчёт"},
    "excel_pick_period": {
        "uz": "📊 Qaysi davr uchun hisobot kerak?",
        "ru": "📊 За какой период сформировать отчёт?",
    },
    "excel_generating": {
        "uz": "⏳ Hisobot tayyorlanmoqda...",
        "ru": "⏳ Формируется отчёт...",
    },
    "excel_caption": {
        "uz": "📊 Buyurtmalar hisoboti — {period}\n\n• Buyurtmalar varag'i: har bir mahsulot alohida qatorda\n• Xulosa varag'i: jami, yetkazilganlar, daromad, holatlar bo'yicha taqsimot",
        "ru": "📊 Отчёт по заказам — {period}\n\n• Лист «Заказы»: каждый товар отдельной строкой\n• Лист «Сводка»: итоги, доставленные, выручка, разбивка по статусам",
    },
    "excel_empty": {
        "uz": "ℹ️ Bu davrda buyurtmalar yo'q ekan.",
        "ru": "ℹ️ За этот период заказов нет.",
    },
    "excel_failed": {
        "uz": "❌ Hisobot tayyorlashda xatolik yuz berdi.",
        "ru": "❌ Не удалось сформировать отчёт.",
    },
    "manual_order_intro": {
        "uz": (
            "📝 <b>Qo'lda buyurtma kiritish</b>\n\n"
            "Telefon yoki shaxsiy aloqa orqali olingan buyurtmalarni shu yerga kiriting — "
            "barcha buyurtmalar va statistika bir joyda saqlanadi.\n\n"
            "🎤 Hammasini bitta <b>ovozli xabarda</b> aytsangiz ham bo'ladi.\n\n"
            "Mijoz ismini kiriting:"
        ),
        "ru": (
            "📝 <b>Добавить заказ вручную</b>\n\n"
            "Заказы, полученные по телефону или лично, фиксируйте здесь — "
            "вся история и статистика будут в одном месте.\n\n"
            "Введите имя клиента:"
        ),
    },
    "manual_enter_phone": {
        "uz": "📱 Mijoz telefon raqamini kiriting (+998901234567):",
        "ru": "📱 Введите телефон клиента (+998901234567):",
    },
    "manual_enter_address": {
        "uz": ("📍 Yetkazib berish manzilini yozing yoki lokatsiya yuboring "
               "(mijozdan kelgan lokatsiyani shu yerga uzatsangiz ham bo'ladi).\n"
               "Yandex / Google / 2GIS havolasi (qisqasi ham) yoki koordinata "
               "(41.311, 69.279) ham bo'ladi — kuryer narxi shundan hisoblanadi:"),
        "ru": ("📍 Напишите адрес доставки или отправьте локацию "
               "(можно переслать локацию, которую прислал клиент).\n"
               "Подойдёт и ссылка Яндекс / Google / 2GIS (в том числе короткая) или "
               "координаты (41.311, 69.279) — по ним считается курьер:"),
    },
    "manual_location_saved": {
        "uz": "✅ Lokatsiya qabul qilindi:\n{address}",
        "ru": "✅ Локация принята:\n{address}",
    },
    # Products picked so far, above every later step of a manual order.
    "manual_cart_summary": {
        "uz": "<b>📦 Mahsulotlar ({count} ta):</b>\n{items}\n💰 <b>Jami: {total} so'm</b>",
        "ru": "<b>📦 Товары ({count}):</b>\n{items}\n💰 <b>Итого: {total} сум</b>",
    },
    "manual_pick_category": {
        "uz": "📦 Mahsulot qo'shish uchun kategoriyani tanlang:",
        "ru": "📦 Выберите категорию для добавления товара:",
    },
    "manual_pick_product": {
        "uz": "🛒 Mahsulotni tanlang:",
        "ru": "🛒 Выберите товар:",
    },
    "manual_no_products_in_cat": {
        "uz": "😔 Bu kategoriyada faol mahsulot yo'q. Boshqasini tanlang:",
        "ru": "😔 В этой категории нет активных товаров. Выберите другую:",
    },
    "manual_enter_quantity": {
        "uz": "🔢 <b>{name}</b> — necha {unit}? (raqam kiriting)\nNarx: <b>{price} so'm</b> / {unit}",
        "ru": "🔢 <b>{name}</b> — сколько {unit}? (введите число)\nЦена: <b>{price} сум</b> / {unit}",
    },
    "manual_invalid_quantity": {
        "uz": "❌ Noto'g'ri miqdor. Musbat raqam kiriting (masalan: 2 yoki 1.5):",
        "ru": "❌ Неверное количество. Введите положительное число (например: 2 или 1.5):",
    },
    "manual_item_added": {
        "uz": "✅ Qo'shildi: {name} — {qty} {unit} × {price} = <b>{line_total} so'm</b>",
        "ru": "✅ Добавлено: {name} — {qty} {unit} × {price} = <b>{line_total} сум</b>",
    },
    "manual_item_added_discount": {
        "uz": "✅ Qo'shildi: {name} — {qty} {unit} × <s>{old}</s> {price} 🔥-{percent}% = <b>{line_total} so'm</b>",
        "ru": "✅ Добавлено: {name} — {qty} {unit} × <s>{old}</s> {price} 🔥-{percent}% = <b>{line_total} сум</b>",
    },
    "manual_enter_discount": {
        "uz": "💡 <b>{name}</b> uchun shu buyurtmaga chegirma.\n"
              "Asl narx: {price} so'm.\n\n"
              "• Foiz kiriting (masalan: 8) — 8% chegirma\n"
              "• Yoki yakuniy narxni so'mda kiriting (masalan: 92000) — {price} o'rniga 92 000 so'mga sotildi deb hisoblanadi\n"
              "Chegirmasiz qoldirish: 0 yoki /skip",
        "ru": "💡 Скидка для <b>{name}</b> только в этом заказе.\n"
              "Цена: {price} сум.\n\n"
              "• Введите процент (например: 8) — скидка 8%\n"
              "• Или введите итоговую цену в сумах (например: 92000) — вместо {price} будет учтено 92 000 сум\n"
              "Без скидки: 0 или /skip",
    },
    "manual_invalid_discount": {
        "uz": "❌ Chegirma foizi (0–100) yoki yakuniy narxni so'mda kiriting (yoki /skip).",
        "ru": "❌ Введите процент скидки (0–100) или итоговую цену в сумах (или /skip).",
    },
    "manual_discount_price_too_high": {
        "uz": "❌ Kiritilgan narx ({entered} so'm) asl narxdan ({base} so'm) yuqori bo'lishi mumkin emas.",
        "ru": "❌ Введённая цена ({entered} сум) не может быть выше исходной ({base} сум).",
    },
    "btn_manual_finish": {
        "uz": "✅ Yakunlash ({count} ta — {total} so'm)",
        "ru": "✅ Завершить ({count} шт. — {total} сум)",
    },
    "btn_manual_remove_last": {
        "uz": "↩️ Oxirgisini olib tashlash",
        "ru": "↩️ Убрать последний",
    },
    "btn_manual_add_more": {
        "uz": "➕ Yana mahsulot qo'shish",
        "ru": "➕ Добавить ещё товар",
    },
    "manual_no_items_yet": {
        "uz": "⚠️ Hech qanday mahsulot qo'shilmagan. Avval mahsulotni tanlang.",
        "ru": "⚠️ Ни один товар не добавлен. Сначала выберите товар.",
    },
    "manual_last_removed": {
        "uz": "↩️ Oxirgi mahsulot olib tashlandi.",
        "ru": "↩️ Последний товар удалён.",
    },
    "manual_choose_status": {
        "uz": "📊 Buyurtma holatini tanlang:",
        "ru": "📊 Выберите статус заказа:",
    },
    "manual_confirm": {
        "uz": (
            "📋 <b>Buyurtma tafsilotlari</b>\n\n"
            "👤 {name}\n"
            "📱 {phone}\n"
            "📍 {address}\n\n"
            "<b>📦 Mahsulotlar:</b>\n{items}\n"
            "💰 <b>Jami: {total} so'm</b>\n"
            "💳 {payment}\n"
            "🚚 {delivery}\n"
            "📊 {status}\n\n"
            "Saqlaysizmi?"
        ),
        "ru": (
            "📋 <b>Детали заказа</b>\n\n"
            "👤 {name}\n"
            "📱 {phone}\n"
            "📍 {address}\n\n"
            "<b>📦 Товары:</b>\n{items}\n"
            "💰 <b>Итого: {total} сум</b>\n"
            "💳 {payment}\n"
            "🚚 {delivery}\n"
            "📊 {status}\n\n"
            "Сохранить?"
        ),
    },
    "manual_saved": {
        "uz": "✅ Buyurtma #{order_id} saqlandi va statistikaga qo'shildi.",
        "ru": "✅ Заказ #{order_id} сохранён и учтён в статистике.",
    },
    # Wholesale is quoted per kilogram and sold in any amount, so these two
    # prompts deliberately spell out the "500 gr = 0.5" convention every time
    # rather than assuming it is remembered (owner request 2026-09-02).
    "b2b_enter_quantity": {
        "uz": (
            "📦 <b>{name}</b>\n"
            "💰 Optom narx: <b>{price} so'm / 1 kg</b>\n\n"
            "Necha <b>kg</b> sotildi?\n"
            "<i>500 gr uchun 0.5 · 1 kg 200 gr uchun 1.2 deb yozing.</i>"
        ),
        "ru": (
            "📦 <b>{name}</b>\n"
            "💰 Оптовая цена: <b>{price} сум / 1 кг</b>\n\n"
            "Сколько <b>кг</b> продано?\n"
            "<i>Для 500 г напишите 0.5 · для 1 кг 200 г — 1.2.</i>"
        ),
    },
    # B2B line whose price and quantity look swapped (2026-11-06, order #889).
    "b2b_swap_question": {
        "uz": ("⚠️ <b>Miqdor va narx almashib qolmadimi?</b>\n\n"
               "📦 {name}\n"
               "Siz kiritdingiz: <b>{qty} kg × {price} so'm</b> = {total} so'm\n"
               "Bu mahsulotning odatdagi narxi: {base} so'm / 1 kg.\n\n"
               "To'g'risi <b>{s_qty} kg × {s_price} so'm</b> (= {s_total} so'm) bo'lishi mumkin."),
        "ru": ("⚠️ <b>Не перепутаны количество и цена?</b>\n\n"
               "📦 {name}\n"
               "Вы ввели: <b>{qty} кг × {price} сум</b> = {total} сум\n"
               "Обычная цена этого товара: {base} сум / 1 кг.\n\n"
               "Возможно, правильно <b>{s_qty} кг × {s_price} сум</b> (= {s_total} сум)."),
    },
    "btn_b2b_swap_fix": {"uz": "🔄 {qty} kg × {price} so'm", "ru": "🔄 {qty} кг × {price} сум"},
    "btn_b2b_swap_keep": {"uz": "✅ Kiritganim to'g'ri", "ru": "✅ Введено верно"},
    "b2b_enter_price": {
        "uz": (
            "💰 <b>{name}</b> — 1 kg narxi\n\n"
            "Kelishilgan narxni so'mda yuboring (masalan: 42000).\n"
            "<i>O'zgartirmasangiz /skip — {price} so'm qoladi.</i>"
        ),
        "ru": (
            "💰 <b>{name}</b> — цена за 1 кг\n\n"
            "Отправьте согласованную цену в сумах (например: 42000).\n"
            "<i>Оставить {price} сум — /skip.</i>"
        ),
    },
    "b2b_invalid_price": {
        "uz": "⚠️ Narxni son bilan yuboring, masalan: 42000",
        "ru": "⚠️ Отправьте цену числом, например: 42000",
    },
    "b2b_order_intro": {
        "uz": (
            "🏢 <b>B2B savdo kiritish</b>\n\n"
            "Kompaniya/optom xaridorlarga qilingan savdolarni shu yerga kiriting — "
            "alohida B2B statistikasiga qo'shiladi.\n\n"
            "Kompaniya nomini kiriting:"
        ),
        "ru": (
            "🏢 <b>Добавить B2B продажу</b>\n\n"
            "Заказы для компаний/оптовых покупателей фиксируйте здесь — "
            "они учитываются в отдельной B2B статистике.\n\n"
            "Введите название компании:"
        ),
    },
    "b2b_confirm": {
        "uz": (
            "📋 <b>B2B savdo tafsilotlari</b>\n\n"
            "🏢 {company}\n\n"
            "<b>📦 Mahsulotlar:</b>\n{items}\n"
            "💰 <b>Jami: {total} so'm</b>\n\n"
            "Saqlaysizmi?"
        ),
        "ru": (
            "📋 <b>Детали B2B продажи</b>\n\n"
            "🏢 {company}\n\n"
            "<b>📦 Товары:</b>\n{items}\n"
            "💰 <b>Итого: {total} сум</b>\n\n"
            "Сохранить?"
        ),
    },
    "b2b_pick_customer": {
        "uz": ("🏢 <b>{title}</b>\n\n"
               "Mijozni tanlang yoki «➕ Yangi mijoz» bilan qo'shing — keyingi safar ismi shu ro'yxatda turadi."),
        "ru": ("🏢 <b>{title}</b>\n\n"
               "Выберите клиента или добавьте через «➕ Новый клиент» — в следующий раз он будет в этом списке."),
    },
    "b2b_no_customers": {
        "uz": "Hozircha saqlangan mijoz yo'q.",
        "ru": "Сохранённых клиентов пока нет.",
    },
    "btn_b2b_new_customer": {"uz": "➕ Yangi mijoz", "ru": "➕ Новый клиент"},
    "b2b_new_name": {
        "uz": "👤 <b>Yangi mijoz</b>\n\nIsmi yoki kompaniya nomini kiriting:",
        "ru": "👤 <b>Новый клиент</b>\n\nВведите имя или название компании:",
    },
    "b2b_new_phone": {
        "uz": "📞 <b>{name}</b> telefon raqamini kiriting (masalan: 90 123 45 67):",
        "ru": "📞 Введите номер телефона <b>{name}</b> (например: 90 123 45 67):",
    },
    "b2b_bad_phone": {
        "uz": "❌ Raqam noto'g'ri. O'zbekiston raqamini kiriting, masalan: 90 123 45 67",
        "ru": "❌ Неверный номер. Введите узбекский номер, например: 90 123 45 67",
    },
    "b2b_customer_line": {
        "uz": "👤 {name} · 📞 {phone}",
        "ru": "👤 {name} · 📞 {phone}",
    },
    "b2b_saved": {
        "uz": "✅ B2B savdo #{order_id} saqlandi va statistikaga qo'shildi.",
        "ru": "✅ B2B продажа #{order_id} сохранена и учтена в статистике.",
    },
    "btn_admin_b2b_eritritol": {
        "uz": "🏢 B2B Eritritol",
        "ru": "🏢 B2B Эритрит"
    },
    "b2b_eritritol_address": {
        "uz": "🏢 <b>B2B Eritritol</b>\n\nXaridor manzilini kiriting:",
        "ru": "🏢 <b>B2B Эритрит</b>\n\nВведите адрес покупателя:",
    },
    "b2b_eritritol_phone": {
        "uz": "Xaridor raqamini kiriting:",
        "ru": "Введите номер телефона:",
    },
    "b2b_eritritol_quantity": {
        "uz": "Eritritol miqdorini kiriting (kg):",
        "ru": "Введите количество эритрита (кг):",
    },
    "b2b_eritritol_total": {
        "uz": "Nech pulga berilganini kiriting (jami so'm):",
        "ru": "За какую общую сумму отдали (в сумах):",
    },
    "b2b_eritritol_cost": {
        "uz": ("1 kg tannarxini kiriting (so'm) — foyda shundan hisoblanadi.\n\n"
               "Bilmasangiz <b>0</b> yozing, lekin u holda bu savdo foydani "
               "oshirib ko'rsatadi."),
        "ru": ("Введите себестоимость 1 кг (сум) — из неё считается прибыль.\n\n"
               "Если не знаете, напишите <b>0</b>, но тогда эта продажа завысит прибыль."),
    },
    "b2b_eritritol_confirm": {
        "uz": (
            "📋 <b>B2B Eritritol tafsilotlari</b>\n\n"
            "📍 Manzil: {address}\n"
            "📞 Raqam: {phone}\n"
            "📦 Miqdor: {quantity} kg\n"
            "💰 Jami: {total} so'm\n"
            "💼 Tannarx: {cost} so'm/kg\n"
            "📈 Foyda: {profit} so'm\n\n"
            "Saqlaysizmi?"
        ),
        "ru": (
            "📋 <b>Детали B2B Эритрит</b>\n\n"
            "📍 Адрес: {address}\n"
            "📞 Номер: {phone}\n"
            "📦 Кол-во: {quantity} кг\n"
            "💰 Итого: {total} сум\n"
            "💼 Себестоимость: {cost} сум/кг\n"
            "📈 Прибыль: {profit} сум\n\n"
            "Сохранить?"
        ),
    },
    "low_stock_alert": {
        "uz": "⚠️ <b>Mahsulot kam qoldi!</b>\n\n📦 {name}\n🔢 Qolgan: <b>{quantity}</b>\n\nIltimos, omborni to'ldiring.",
        "ru": "⚠️ <b>Заканчивается товар!</b>\n\n📦 {name}\n🔢 Осталось: <b>{quantity}</b>\n\nПожалуйста, пополните склад.",
    },
    "out_of_stock_alert": {
        "uz": "🚫 <b>Mahsulot tugadi!</b>\n\n📦 {name}\n\nOmborni to'ldirmaguncha xaridorlar bu mahsulotni sotib ololmaydi.",
        "ru": "🚫 <b>Товар закончился!</b>\n\n📦 {name}\n\nПока склад не пополнен, покупатели не смогут оформить этот товар.",
    },
    "bulk_discount_pick_category": {
        "uz": "🔥 Chegirma qo'llanadigan kategoriyani tanlang:",
        "ru": "🔥 Выберите категорию для скидки:",
    },
    "bulk_discount_enter_percent": {
        "uz": "🔥 <b>{category}</b> ({count} ta mahsulot)\n\nChegirma foizini kiriting (0-100). 0 — chegirmani olib tashlash:",
        "ru": "🔥 <b>{category}</b> ({count} товаров)\n\nВведите процент скидки (0-100). 0 — снять скидку:",
    },
    "bulk_discount_confirm": {
        "uz": "❓ <b>{category}</b> kategoriyasidagi <b>{count}</b> ta mahsulotga <b>{percent}%</b> chegirma qo'llashni tasdiqlaysizmi?\n\n{validity}",
        "ru": "❓ Применить <b>{percent}%</b> скидку к <b>{count}</b> товарам в категории <b>{category}</b>?\n\n{validity}",
    },
    "bulk_discount_clear_confirm": {
        "uz": "❓ <b>{category}</b> kategoriyasidagi <b>{count}</b> ta mahsulotdan chegirmani olib tashlashni tasdiqlaysizmi?",
        "ru": "❓ Снять скидку со всех <b>{count}</b> товаров в категории <b>{category}</b>?",
    },
    "bulk_discount_validity_until": {
        "uz": "⏳ Amal qilish muddati: {date}",
        "ru": "⏳ Действует до: {date}",
    },
    "bulk_discount_validity_forever": {
        "uz": "♾ Muddatsiz",
        "ru": "♾ Без срока",
    },
    "bulk_discount_done": {
        "uz": "✅ {count} ta mahsulot yangilandi.",
        "ru": "✅ Обновлено товаров: {count}.",
    },
    "bulk_discount_no_products": {
        "uz": "❌ Bu kategoriyada faol mahsulot yo'q.",
        "ru": "❌ В этой категории нет активных товаров.",
    },
    "btn_buyer_cancel_order": {"uz": "❌ Buyurtmani bekor qilish", "ru": "❌ Отменить заказ"},
    "buyer_cancel_confirm": {
        "uz": "❓ Buyurtma #{order_id} ni rostdan ham bekor qilmoqchimisiz?",
        "ru": "❓ Вы действительно хотите отменить заказ #{order_id}?",
    },
    "buyer_cancel_too_late": {
        "uz": "❌ Bu buyurtma allaqachon yetkazilgan yoki bekor qilingan — uni bekor qilib bo'lmaydi.",
        "ru": "❌ Этот заказ уже доставлен или отменён — отменить его нельзя.",
    },
    "buyer_cancel_done": {
        "uz": "✅ <b>Buyurtma #{order_id} bekor qilindi.</b>\n\nSavollar bo'lsa, qo'llab-quvvatlash xizmatiga murojaat qiling.",
        "ru": "✅ <b>Заказ #{order_id} отменён.</b>\n\nПо вопросам обратитесь в поддержку.",
    },
    "buyer_cancelled_by_user_admin": {
        "uz": "🔔 <b>Buyurtma #{order_id} mijoz tomonidan bekor qilindi</b>\n\n👤 {name}\n📱 {phone}",
        "ru": "🔔 <b>Заказ #{order_id} отменён покупателем</b>\n\n👤 {name}\n📱 {phone}",
    },
    "qty_whole_packs": {
        "uz": "Mahsulotlarimiz butun qadoqda sotiladi — 1, 2, 3 ... dona tanlang 😊",
        "ru": "Товары продаются целыми упаковками — выберите 1, 2, 3 ... шт 😊",
    },
    "qty_whole_only": {
        "uz": "❌ Bu mahsulot uchun butun son kiriting (masalan: 1, 2, 5):",
        "ru": "❌ Для этого товара введите целое число (например: 1, 2, 5):",
    },

    # ===== CART =====
    "cart_empty": {
        "uz": "🛍 Savatingiz bo'sh.\nKatalogdan mahsulotlarni qo'shing!",
        "ru": "🛍 Ваша корзина пуста.\nДобавьте товары из каталога!",
    },
    "cart_title": {
        "uz": "🛍 <b>Savatingiz:</b>\n\n",
        "ru": "🛍 <b>Ваша корзина:</b>\n\n",
    },
    "cart_item": {
        "uz": "{i}. {name} — {quantity} {unit} × {price} = <b>{total} so'm</b>\n",
        "ru": "{i}. {name} — {quantity} {unit} × {price} = <b>{total} сум</b>\n",
    },
    "cart_item_discount": {
        "uz": "{i}. {name} — {quantity} {unit} × <s>{old}</s> <b>{price}</b> 🔥-{percent}% = <b>{total} so'm</b>\n",
        "ru": "{i}. {name} — {quantity} {unit} × <s>{old}</s> <b>{price}</b> 🔥-{percent}% = <b>{total} сум</b>\n",
    },
    "cart_total": {
        "uz": "\n💰 <b>Jami: {total} so'm</b>",
        "ru": "\n💰 <b>Итого: {total} сум</b>",
    },
    "cart_saved": {
        "uz": "\n💚 <b>Chegirmalardan {amount} so'm tejadingiz!</b>",
        "ru": "\n💚 <b>Вы сэкономили {amount} сум на скидках!</b>",
    },
    "cart_stock_limit": {
        "uz": "Omborda bundan ko'p yo'q",
        "ru": "Больше нет в наличии",
    },
    # Savat broni (cart_reservations.py, 2026-10-13): the rest sits in other
    # buyers' carts — it may come back within the hold ({hours} h). The buyer
    # is put on the product's waitlist and told when it frees up (2026-10-16).
    "cart_held_limit": {
        "uz": "⏳ Qolgan donalar boshqa mijoz savatida band — {hours} soat ichida bo'shashi mumkin. "
              "Bo'shashi bilan sizga xabar beramiz 🔔",
        "ru": "⏳ Остальное в корзине другого покупателя — может освободиться в течение {hours} ч. "
              "Как только освободится, сообщим вам 🔔",
    },
    # The same for a set: no per-set waitlist, so no promise.
    "cart_held_limit_set": {
        "uz": "⏳ Setdagi mahsulotning qolgan donalari boshqa mijoz savatida band — {hours} soat ichida bo'shashi mumkin",
        "ru": "⏳ Часть товаров набора в корзине другого покупателя — может освободиться в течение {hours} ч",
    },
    "cart_added_partly": {
        "uz": "Faqat {n} ta qo'shildi — qolganlari boshqa mijoz savatida band",
        "ru": "Добавлено только {n} — остальное в корзине другого покупателя",
    },
    # Paid by card, cheque sent, then stock ran short (handlers/cart._paid_but_short).
    "paid_stock_gone_note": {
        "uz": "💳 To'lovingiz va chekingiz bizda — admin tez orada siz bilan bog'lanib, "
              "pulni qaytaradi yoki boshqa mahsulot taklif qiladi.",
        "ru": "💳 Ваша оплата и чек у нас — администратор скоро свяжется с вами, "
              "вернёт деньги или предложит другой товар.",
    },
    "product_held_out": {
        "uz": "⏳ <b>Hozircha band</b> — oxirgi donalar boshqa mijoz savatida. {hours} soat ichida "
              "bo'shashi mumkin — 🔔 tugmasini bossangiz, bo'shashi bilan xabar beramiz.",
        "ru": "⏳ <b>Сейчас забронировано</b> — последние штуки в корзине другого покупателя. "
              "Может освободиться в течение {hours} ч — нажмите 🔔, и мы сообщим, как только освободится.",
    },
    "btn_add_to_cart": {"uz": "🛒 Savatga qo'shish", "ru": "🛒 В корзину"},
    "btn_sets": {"uz": "🎁 To'plamlar", "ru": "🎁 Наборы"},
    "btn_clear_cart": {"uz": "🗑 Savatni tozalash", "ru": "🗑 Очистить корзину"},
    "btn_checkout": {"uz": "✅ Buyurtma berish", "ru": "✅ Оформить заказ"},
    # One-tap repeat checkout: saved phone + address + last order's delivery
    # and payment choices, straight to the confirm screen.
    "btn_quick_order": {
        "uz": "⚡ Tezkor buyurtma (1 bosishda)",
        "ru": "⚡ Быстрый заказ (в 1 нажатие)",
    },
    "btn_skip_step": {"uz": "⏭ O'tkazib yuborish", "ru": "⏭ Пропустить"},
    "btn_share_phone": {"uz": "📱 Raqamimni yuborish", "ru": "📱 Отправить мой номер"},
    "quick_order_unavailable": {
        "uz": ("⚡ Tezkor buyurtma uchun avval bitta oddiy buyurtma berishingiz kerak "
               "— manzil va to'lov usulingiz saqlanadi, keyingi safar bir bosishda bo'ladi."),
        "ru": ("⚡ Для быстрого заказа сначала оформите один обычный заказ — "
               "адрес и способ оплаты сохранятся, и в следующий раз хватит одного нажатия."),
    },
    # "Qadam 2/4" — a buyer who can see the flow ends in four steps finishes
    # it; one who can't assumes it goes on forever and drops out.
    # Egasi, 2026-12-05: "buyurtma qilish jarayonida ham savat bron qilish vaqti bor ekanini ko'rsat
    # tabassum smaylik bilan" — checkout boshida bron yangilanadi, shuning uchun {hours} soat to'g'ri.
    "checkout_step": {"uz": "<i>Qadam {n}/{total}</i> · 😊 <i>savatingiz {hours} soat siz uchun band</i>\n\n",
                      "ru": "<i>Шаг {n}/{total}</i> · 😊 <i>корзина закреплена за вами на {hours} ч</i>\n\n"},
    "checkout_hold_until": {
        "uz": "😊 Savatingiz <b>{until}</b> gacha siz uchun band — shoshilmasdan rasmiylashtirsangiz bo'ladi.",
        "ru": "😊 Ваша корзина закреплена за вами до <b>{until}</b> — можно оформить без спешки.",
    },
    "btn_remove_item": {"uz": "❌ O'chirish", "ru": "❌ Удалить"},
    "cart_cleared": {
        "uz": "🗑 Savat tozalandi",
        "ru": "🗑 Корзина очищена",
    },
    "item_removed": {
        "uz": "❌ Mahsulot savatdan o'chirildi",
        "ru": "❌ Товар удалён из корзины",
    },

    # ===== CHECKOUT & ORDERS =====
    "enter_name": {
        "uz": "👤 Ismingizni kiriting:",
        "ru": "👤 Введите ваше имя:",
    },
    "enter_phone": {
        "uz": ("📱 <b>Telefon raqamingiz</b>\n\n"
               "Pastdagi <b>📱 Raqamimni yuborish</b> tugmasini bosing — "
               "yozib o'tirish shart emas.\n"
               "Yoki qo'lda kiriting: +998901234567"),
        "ru": ("📱 <b>Ваш номер телефона</b>\n\n"
               "Нажмите кнопку <b>📱 Отправить мой номер</b> ниже — "
               "набирать не нужно.\n"
               "Или введите вручную: +998901234567"),
    },
    "enter_address": {
        "uz": "📍 Yetkazib berish manzilini kiriting:",
        "ru": "📍 Введите адрес доставки:",
    },
    "enter_location": {
        "uz": (
            "📍 Yetkazib berish joyini yuboring.\n\n"
            "• Hozirgi joyingizni yuborish uchun pastdagi tugmani bosing.\n"
            "• Boshqa manzilni tanlash uchun: 📎 → <b>Joylashuv</b> → "
            "xaritada kerakli nuqtaga bosing va yuboring."
        ),
        "ru": (
            "📍 Отправьте место доставки.\n\n"
            "• Чтобы отправить текущую геопозицию — нажмите кнопку ниже.\n"
            "• Чтобы выбрать другой адрес: 📎 → <b>Геопозиция</b> → "
            "укажите точку на карте и отправьте."
        ),
    },
    "confirm_location_prompt": {
        "uz": (
            "📍 <b>Manzilingiz aniqlandi:</b>\n\n"
            "🏠 {address}\n\n"
            "Bu manzil to'g'rimi?"
        ),
        "ru": (
            "📍 <b>Адрес определён:</b>\n\n"
            "🏠 {address}\n\n"
            "Этот адрес верный?"
        ),
    },
    "btn_loc_confirm_yes": {"uz": "✅ Ha, to'g'ri", "ru": "✅ Да, верно"},
    "btn_loc_confirm_no":  {"uz": "🔄 Boshqa joy yuborish", "ru": "🔄 Отправить другую"},
    "loc_resend": {
        "uz": "📍 Iltimos, to'g'ri joylashuvni qaytadan yuboring:",
        "ru": "📍 Пожалуйста, отправьте правильную геолокацию заново:",
    },
    "enter_address_note": {
        "uz": (
            "📝 <b>Manzil bo'yicha qo'shimcha izoh</b>\n\n"
            "Kuryer telefoni bog'lana olmasa ham sizni topishi uchun yozing:\n"
            "uy/xonadon raqami, qavat, kirish, mo'ljal va h.k.\n\n"
            "Kerak bo'lmasa — pastdagi <b>⏭ O'tkazib yuborish</b> tugmasini bosing."
        ),
        "ru": (
            "📝 <b>Дополнительный комментарий к адресу</b>\n\n"
            "Чтобы курьер нашёл вас даже при недоступном телефоне, укажите:\n"
            "номер дома/квартиры, этаж, подъезд, ориентир и т.п.\n\n"
            "Если не нужно — нажмите <b>⏭ Пропустить</b> ниже."
        ),
    },
    "address_note_too_long": {
        "uz": "❌ Izoh juda uzun. 500 belgidan kam bo'lsin:",
        "ru": "❌ Комментарий слишком длинный. До 500 символов:",
    },
    "enter_secondary_phone": {
        "uz": (
            "📞 <b>Qo'shimcha telefon raqami</b>\n\n"
            "Asosiy telefoningiz bog'lanmasa, kuryer shu raqamga qo'ng'iroq qiladi.\n\n"
            "Raqamni +998901234567 ko'rinishida kiriting yoki <b>⏭ O'tkazib yuborish</b> tugmasini bosing."
        ),
        "ru": (
            "📞 <b>Дополнительный номер телефона</b>\n\n"
            "Если основной телефон недоступен, курьер позвонит на этот номер.\n\n"
            "Введите номер в формате +998901234567 или нажмите <b>⏭ Пропустить</b>."
        ),
    },
    "btn_share_location": {
        "uz": "📍 Joylashuvni yuborish",
        "ru": "📍 Отправить геолокацию",
    },
    "invalid_phone": {
        "uz": "❌ Noto'g'ri telefon raqam. Qaytadan kiriting (masalan: +998901234567):",
        "ru": "❌ Неверный номер телефона. Введите снова (например: +998901234567):",
    },
    "order_summary": {
        "uz": "📋 <b>Buyurtma tafsilotlari:</b>\n\n"
              "📱 Telefon: {phone}{secondary_block}\n"
              "📍 Joylashuv: {address}{note_block}{pickup_block}\n"
              "🚚 Yetkazib berish: {delivery}\n"
              "💳 To'lov: {payment}\n\n"
              "{items}"
              "{delivery_fee_block}"
              "{keto_block}\n"
              "💰 <b>Jami: {total} so'm</b>",
        "ru": "📋 <b>Детали заказа:</b>\n\n"
              "📱 Телефон: {phone}{secondary_block}\n"
              "📍 Геолокация: {address}{note_block}{pickup_block}\n"
              "🚚 Доставка: {delivery}\n"
              "💳 Оплата: {payment}\n\n"
              "{items}"
              "{delivery_fee_block}"
              "{keto_block}\n"
              "💰 <b>Итого: {total} сум</b>",
    },
    "choose_fulfillment": {"uz": "Buyurtmani qanday olasiz?", "ru": "Как вы хотите получить заказ?"},
    "fulfillment_delivery": {"uz": "🚚 Yetkazib berish", "ru": "🚚 Доставка"},
    "fulfillment_pickup": {"uz": "🏪 Olib ketish", "ru": "🏪 Самовывоз"},
    "pickup_enter_phone": {"uz": "Olib ketish uchun bog'lanish telefon raqamingizni kiriting:", "ru": "Введите контактный номер телефона для самовывоза:"},
    "pickup_unavailable": {"uz": "Olib ketish hozircha mavjud emas. Iltimos, yetkazib berishni tanlang.", "ru": "Самовывоз сейчас недоступен. Пожалуйста, выберите доставку."},
    "checkout_step_expired": {"uz": "Bu checkout bosqichi eskirgan. Buyurtmani qaytadan boshlang.", "ru": "Этот шаг оформления устарел. Начните оформление заново."},
    "pickup_instructions": {"uz": "🏪 <b>Olib ketish manzili:</b> {address}\n🗺 <a href=\"{map_url}\">Xaritada ochish</a>", "ru": "🏪 <b>Адрес самовывоза:</b> {address}\n🗺 <a href=\"{map_url}\">Открыть карту</a>"},
    "delivery_fee_line": {
        "uz": "🚚 Yetkazib berish narxi: {fee} so'm\n",
        "ru": "🚚 Стоимость доставки: {fee} сум\n",
    },
    "delivery_free_line": {
        "uz": "🚚 Yetkazib berish: <b>BEPUL</b> ({amount} so'mdan yuqori buyurtma)\n",
        "ru": "🚚 Доставка: <b>БЕСПЛАТНО</b> (заказ от {amount} сум)\n",
    },
    "free_delivery_hint": {
        "uz": "🚚 Yana <b>{left} so'm</b>lik mahsulot qo'shsangiz — Toshkent bo'ylab yetkazib berish <b>bepul</b>!",
        "ru": "🚚 Добавьте товаров ещё на <b>{left} сум</b> — и доставка по Ташкенту <b>бесплатно</b>!",
    },
    "free_delivery_reached": {
        "uz": "🚚 Toshkent bo'ylab yetkazib berish <b>bepul</b> — buyurtmangiz {amount} so'mdan yuqori.",
        "ru": "🚚 Доставка по Ташкенту <b>бесплатно</b> — ваш заказ от {amount} сум.",
    },
    # ── Sirli sovg'a (mystery_gift.py) ──────────────────────────────────────
    # The copy never says what the gift is: the surprise is the offer. Every
    # line teases and points at the same next step — add a bit more.
    "mystery_card_line": {
        "uz": "🎁 <b>{amount} so'mdan</b> — Ketoshop jamoasidan <b>SIRLI SOVG'A</b> 🤫",
        "ru": "🎁 <b>От {amount} сум</b> — <b>ТАИНСТВЕННЫЙ ПОДАРОК</b> от команды Ketoshop 🤫",
    },
    "mystery_reached": {
        "uz": "🎁 <b>Sirli sovg'a Sizniki!</b> Buyurtmangizga Ketoshop jamoasidan "
              "sirli sovg'a qo'shiladi — ichida nima borligini qutini ochganda bilasiz 🤫",
        "ru": "🎁 <b>Таинственный подарок ваш!</b> К заказу добавится сюрприз от команды "
              "Ketoshop — что внутри, узнаете, когда откроете коробку 🤫",
    },
    "mystery_hint": {
        "uz": "🎁 Yana <b>{left} so'm</b> — va qutingizda <b>sirli sovg'a</b> bo'ladi 🤫 "
              "Uni hech kim oldindan ko'rmaydi.",
        "ru": "🎁 Ещё <b>{left} сум</b> — и в коробке окажется <b>таинственный подарок</b> 🤫 "
              "Его никто не видит заранее.",
    },
    "mystery_order_line": {
        "uz": "🎁 <b>Sirli sovg'a</b> buyurtmangizga qo'shildi — qutini ochganda ko'rasiz 🤫",
        "ru": "🎁 <b>Таинственный подарок</b> добавлен к заказу — увидите, когда откроете 🤫",
    },
    "mystery_admin_note": {
        "uz": "🎁 <b>SIRLI SOVG'A</b> — buyurtma {amount} so'mdan yuqori, qutiga sovg'a soling!",
        "ru": "🎁 <b>ТАИНСТВЕННЫЙ ПОДАРОК</b> — заказ от {amount} сум, положите подарок в коробку!",
    },
    "free_delivery_card_line": {
        "uz": "🚚 <b>{amount} so'mdan</b> — Toshkent bo'ylab yetkazib berish <b>bepul</b>",
        "ru": "🚚 <b>От {amount} сум</b> — доставка по Ташкенту <b>бесплатно</b>",
    },
    # Admins see the total AFTER the Keto discount, so without this line the
    # payment looks short and the first question is "why did they pay less?".
    "admin_order_keto_line": {
        "uz": "🎁 <b>−{amount} so'm</b> Keto tangachalari bilan to'langan "
              "(mahsulotlar summasi {full} so'm edi)",
        "ru": "🎁 <b>−{amount} сум</b> оплачено монетками Keto "
              "(сумма товаров была {full} сум)",
    },
    "keto_redeemed_line": {
        "uz": "🎁 Keto chegirmasi (-{amount} Keto): -{amount} so'm\n",
        "ru": "🎁 Скидка Keto (-{amount} Keto): -{amount} сум\n",
    },
    "btn_keto_redeem_start": {
        "uz": "🔘 Ketochalarni ishlatish ({balance} ta)",
        "ru": "🔘 Использовать Ketочки ({balance})",
    },
    "btn_keto_redeem_clear": {
        "uz": "🟢 Keto ishlatilmoqda: −{amount} so'm · o'chirish",
        "ru": "🟢 Keto применены: −{amount} сум · выключить",
    },
    "keto_redeem_applied": {
        "uz": "🎁 {amount} ta tangacha ishlatildi — summa qayta hisoblandi",
        "ru": "🎁 Применено монеток: {amount} — сумма пересчитана",
    },
    "keto_redeem_none": {
        "uz": "Bu buyurtmaga tangacha ishlatib bo'lmadi.",
        "ru": "К этому заказу монетки применить не удалось.",
    },
    "keto_redeem_prompt": {
        "uz": "🎁 Nechta Ketocha ishlatmoqchisiz?\n\nBalansingiz: {balance} Keto\nUshbu buyurtma uchun maksimum: {max} Keto\n\n0 dan {max} gacha son kiriting (1 Keto = 1 so'm chegirma).",
        "ru": "🎁 Сколько Ketочек хотите использовать?\n\nВаш баланс: {balance} Keto\nМаксимум для этого заказа: {max} Keto\n\nВведите число от 0 до {max} (1 Keto = 1 сум скидки).",
    },
    "keto_redeem_invalid": {
        "uz": "⚠️ Iltimos, 0 dan {max} gacha to'g'ri son kiriting.",
        "ru": "⚠️ Пожалуйста, введите корректное число от 0 до {max}.",
    },
    "keto_redeem_race": {
        "uz": "⚠️ Keto balansingiz o'zgardi, chegirma bekor qilindi. Buyurtmani qayta tekshiring.",
        "ru": "⚠️ Ваш баланс Keto изменился, скидка отменена. Проверьте заказ ещё раз.",
    },
    "btn_confirm_order": {"uz": "✅ Tasdiqlash", "ru": "✅ Подтвердить"},
    "btn_cancel": {"uz": "❌ Bekor qilish", "ru": "❌ Отмена"},
    "btn_pay_online": {"uz": "💳 Onlayn to'lash", "ru": "💳 Оплатить онлайн"},
    "btn_pay_cash": {"uz": "💵 Naqd to'lash", "ru": "💵 Оплата наличными"},
    # AI ochgan buyurtma kartasidagi to'lov almashtirgich (handlers/cart.py).
    "btn_ai_pay_card": {"uz": "💳 Karta orqali to'layman", "ru": "💳 Оплачу картой"},
    "btn_ai_pay_cash": {"uz": "💵 Naqd to'layman", "ru": "💵 Оплачу наличными"},
    "btn_change_payment": {"uz": "💳 To'lov usulini o'zgartirish", "ru": "💳 Изменить способ оплаты"},
    "btn_add_more_before_order": {"uz": "🛍 Yana mahsulot qo'shish", "ru": "🛍 Добавить ещё товар"},
    "btn_finish_adding": {"uz": "✅ Buyurtmani yakunlash", "ru": "✅ Завершить заказ"},
    "add_more_before_order_hint": {
        "uz": "Kerakli mahsulotlarni tanlang. Qo'shib bo'lgach, pastdagi \"✅ Buyurtmani yakunlash\" tugmasini bosing.",
        "ru": "Выберите нужные товары. Когда закончите, нажмите кнопку «✅ Завершить заказ» ниже.",
    },
    "outside_tashkent_online_only": {
        "uz": "📍 Sizning joylashuvingiz Toshkent tashqarisida. Faqat onlayn to'lov mavjud.",
        "ru": "📍 Ваша локация за пределами Ташкента. Доступна только онлайн-оплата.",
    },
    "post_online_only": {
        "uz": "📦 Pochta (UzPost / BTS) orqali yuborishda to'lov <b>faqat karta orqali oldindan</b> — pochtada naqd pul qabul qilinmaydi.",
        "ru": "📦 При отправке почтой (UzPost / BTS) оплата <b>только картой заранее</b> — почта не принимает наличные.",
    },
    "yandex_taxi_online_only": {
        "uz": "🚖 Yandex Taxi orqali yetkazib berishda <b>faqat onlayn to'lov</b> qabul qilinadi (haydovchi naqd qabul qilmaydi).",
        "ru": "🚖 При доставке через Yandex Taxi принимается <b>только онлайн-оплата</b> (водитель не принимает наличные).",
    },
    "choose_delivery": {
        "uz": "🚚 Yetkazib berish usulini tanlang:",
        "ru": "🚚 Выберите способ доставки:",
    },
    "btn_delivery_self": {"uz": "🚚 Ketoshop kuryer", "ru": "🚚 Курьер Ketoshop"},
    "btn_delivery_self_fee": {"uz": "🚚 Ketoshop kuryer — shahardan {km} km, ~{fee} so'm",
                              "ru": "🚚 Курьер Ketoshop — {km} км от города, ~{fee} сум"},
    "btn_delivery_pickup": {"uz": "🏪 Olib ketish", "ru": "🏪 Самовывоз"},
    "btn_delivery_yandex_taxi": {"uz": "🚖 Yandex Taxi", "ru": "🚖 Yandex Taxi"},
    "btn_delivery_yandex_market": {"uz": "📦 Yandex Market", "ru": "📦 Yandex Market"},
    "btn_delivery_bts": {"uz": "📦 BTS", "ru": "📦 BTS"},
    "btn_delivery_emu": {"uz": "📦 EMU", "ru": "📦 EMU"},
    # 📮 UzPost «Bir Qadam» (uzpost.py, 2026-10-24)
    "btn_delivery_uzpost": {"uz": "📮 UzPost (1 kunda)", "ru": "📮 UzPost (за 1 день)"},
    "btn_delivery_uzpost_fee": {"uz": "📮 UzPost — 1 kunda, ~{fee} so'm",
                                "ru": "📮 UzPost — за 1 день, ~{fee} сум"},
    "uzpost_office_block": {
        "uz": ("📮 <b>Posilkangiz shu pochta bo'limiga boradi:</b>\n"
               "<b>{index}</b> — {name}\n"
               "📍 {address}\n"
               "🕘 {hours}\n"
               "🗺 <a href=\"{map_url}\">Xaritada ko'rish</a>\n"
               "⚖️ Taxminiy og'irligi: ~{kg} kg · odatda 1 ish kunida yetib boradi.\n"
               "Posilkani pasport yoki ID karta bilan borib olasiz."),
        "ru": ("📮 <b>Посылка придёт в это почтовое отделение:</b>\n"
               "<b>{index}</b> — {name}\n"
               "📍 {address}\n"
               "🕘 {hours}\n"
               "🗺 <a href=\"{map_url}\">Открыть на карте</a>\n"
               "⚖️ Примерный вес: ~{kg} кг · обычно доходит за 1 рабочий день.\n"
               "Забрать можно с паспортом или ID-картой."),
    },
    # Manual order (handlers/admin.py, 2026-11-05): the UzPost fee on the confirm screen.
    "manual_uzpost_line": {
        "uz": "📮 ~{kg} kg · yetkazish {fee} so'm (jamiga qo'shildi)",
        "ru": "📮 ~{kg} кг · доставка {fee} сум (включена в итог)",
    },
    # Manual order, Ketoshop courier (2026-11-27): the fee on the confirm screen.
    "manual_courier_line": {
        "uz": "🚚 Kuryer: {fee} so'm (jamiga qo'shildi)",
        "ru": "🚚 Курьер: {fee} сум (включено в итог)",
    },
    "manual_courier_no_location": {
        "uz": "ℹ️ Lokatsiya yo'q — shahar ichi deb hisoblandi",
        "ru": "ℹ️ Локации нет — посчитано как по городу",
    },
    "manual_courier_far": {
        "uz": "⚠️ Shahardan 40 km dan uzoq — kuryer bormasligi mumkin",
        "ru": "⚠️ Дальше 40 км от города — курьер может не поехать",
    },
    # The three air regions pay more (owner, 2026-12-05).
    "uzpost_far_note": {
        "uz": ("✈️ Qoraqalpog'iston, Xorazm va Surxondaryoga posilka samolyotda boradi, shuning uchun "
               "narxi biroz yuqori: birinchi kg {first} so'm, har keyingi kg +{next} so'm."),
        "ru": ("✈️ В Каракалпакстан, Хорезм и Сурхандарью посылка летит самолётом, поэтому немного "
               "дороже: первый кг {first} сум, каждый следующий +{next} сум."),
    },
    "uzpost_office_unknown": {
        "uz": "📮 Eng yaqin pochta bo'limini admin aniqlab, sizga yozadi.",
        "ru": "📮 Ближайшее почтовое отделение уточнит администратор и напишет вам.",
    },
    "uzpost_office_admin_picks": {"uz": "bo'limni admin aniqlaydi",
                                  "ru": "отделение уточнит администратор"},
    "uzpost_summary_line": {
        "uz": "📮 Pochta bo'limi: {office}\n⚖️ Taxminiy og'irligi: ~{kg} kg\n",
        "ru": "📮 Почтовое отделение: {office}\n⚖️ Примерный вес: ~{kg} кг\n",
    },
    "uzpost_admin_line": {
        "uz": "📮 UzPost «Bir Qadam» → {office}\n⚖️ ~{kg} kg (taxmin)\n",
        "ru": "📮 UzPost «Bir Qadam» → {office}\n⚖️ ~{kg} кг (оценка)\n",
    },
    "order_thanks_uzpost": {
        "uz": ("📮 Posilkangiz UzPost «Bir Qadam» orqali jo'natiladi va odatda 1 ish kunida "
               "pochta bo'limiga yetib boradi. Olishda pasport yoki ID karta kerak bo'ladi."),
        "ru": ("📮 Посылка уйдёт через UzPost «Bir Qadam» и обычно за 1 рабочий день приходит "
               "в почтовое отделение. Для получения понадобится паспорт или ID-карта."),
    },
    "location_outside_uzbekistan": {
        "uz": "❌ <b>Sizning joylashuvingiz O'zbekistondan tashqarida.</b>\n\nBiz faqat O'zbekiston hududida yetkazib beramiz. Iltimos, O'zbekiston ichidagi joylashuvni yuboring:",
        "ru": "❌ <b>Ваша локация за пределами Узбекистана.</b>\n\nМы доставляем только по территории Узбекистана. Пожалуйста, отправьте локацию в пределах Узбекистана:",
    },
    "send_payment_cheque": {
        "uz": (
            "💳 <b>Karta raqami:</b>\n"
            "<code>{card}</code>\n"
            "👤 <b>Qabul qiluvchi:</b> {recipient}\n"
            "💰 <b>To'lov summasi:</b> {total} so'm\n\n"
            "📸 Iltimos, ko'rsatilgan kartaga to'lovni amalga oshiring va to'lov chekini (rasm yoki fayl) yuboring.\n\n"
            "⚠️ <b>Chek yuborilmaguncha buyurtma rasmiylashtirilmaydi.</b>"
        ),
        "ru": (
            "💳 <b>Номер карты:</b>\n"
            "<code>{card}</code>\n"
            "👤 <b>Получатель:</b> {recipient}\n"
            "💰 <b>Сумма к оплате:</b> {total} сум\n\n"
            "📸 Пожалуйста, переведите сумму на указанную карту и отправьте чек оплаты (фото или файл).\n\n"
            "⚠️ <b>Заказ не будет оформлен, пока не получен чек.</b>"
        ),
    },
    "pending_cheque_reminder": {
        "uz": "⏳ <b>Buyurtmangiz to'lovni kutmoqda.</b>",
        "ru": "⏳ <b>Ваш заказ ждёт оплаты.</b>",
    },
    "cheque_must_be_photo_or_doc": {
        "uz": "📸 Iltimos, to'lov chekini <b>rasm</b> yoki <b>fayl</b> sifatida yuboring.",
        "ru": "📸 Пожалуйста, отправьте чек оплаты как <b>фото</b> или <b>файл</b>.",
    },
    "btn_cancel_checkout": {
        "uz": "❌ Buyurtmani bekor qilish",
        "ru": "❌ Отменить заказ",
    },
    "checkout_cancelled": {
        "uz": "❌ Buyurtma bekor qilindi. Mahsulotlar savatda saqlanib qoldi.",
        "ru": "❌ Заказ отменён. Товары остались в корзине.",
    },
    "cheque_received": {
        "uz": "✅ Chek qabul qilindi! Buyurtma #{order_id} tekshirilmoqda.",
        "ru": "✅ Чек получен! Заказ #{order_id} проверяется.",
    },
    # cheque_confirm.py — rasm o'z-o'zidan chek emas, avval so'raladi (2026-11-06)
    "cheque_confirm_question": {
        "uz": "🧾 <b>Bu rasm to'lov chekimi?</b>\n\n«Ha» desangiz — buyurtmangizga biriktiramiz "
              "va operatorimiz to'lovni tekshiradi.",
        "ru": "🧾 <b>Это чек об оплате?</b>\n\nЕсли «Да» — прикрепим к заказу, и оператор "
              "проверит оплату.",
    },
    "btn_cheque_yes": {
        "uz": "✅ Ha, to'lov cheki",
        "ru": "✅ Да, это чек",
    },
    "btn_cheque_no": {
        "uz": "❌ Yo'q, boshqa rasm",
        "ru": "❌ Нет, другое фото",
    },
    "cheque_confirm_yes_done": {
        "uz": "🧾 To'lov cheki — qabul qilinmoqda…",
        "ru": "🧾 Чек об оплате — принимаем…",
    },
    "cheque_confirm_no_done": {
        "uz": "🖼 Bu rasm chek emas — operatorimizga yubordik.",
        "ru": "🖼 Это не чек — передали оператору.",
    },
    "cheque_still_waiting": {
        "uz": "⏳ Buyurtmangiz hali <b>to'lov chekini</b> kutyapti. To'lovni qilgach, chek rasmini "
              "shu yerga yuboring.",
        "ru": "⏳ Ваш заказ всё ещё ждёт <b>чек об оплате</b>. После оплаты отправьте фото чека сюда.",
    },
    "cheque_not_cheque_relayed": {
        "uz": "✅ Rasmingizni operatorimizga yubordik — tez orada javob beradi. Savolingiz bo'lsa, "
              "yozib qoldiring 🙂",
        "ru": "✅ Передали ваше фото оператору — скоро ответит. Если есть вопрос, напишите его 🙂",
    },
    "cheque_confirm_expired": {
        "uz": "Bu savol endi amal qilmaydi.",
        "ru": "Этот вопрос уже неактуален.",
    },
    "cheque_confirm_busy": {
        "uz": "⏳ Chek qabul qilinmoqda…",
        "ru": "⏳ Чек принимается…",
    },
    "btn_delete_order": {
        "uz": "🗑 Buyurtmani o'chirish",
        "ru": "🗑 Удалить заказ",
    },
    "confirm_delete_order": {
        "uz": "⚠️ Buyurtma #{order_id} bazadan butunlay o'chiriladi va mahsulot zaxirasi tiklanadi. Davom etamizmi?",
        "ru": "⚠️ Заказ #{order_id} будет полностью удалён из базы, остатки товара восстановятся. Продолжить?",
    },
    # --- Admin order editor (handlers/order_edit.py) ---
    "btn_edit_order": {
        "uz": "✏️ Tarkibni o'zgartirish",
        "ru": "✏️ Изменить состав",
    },
    "oe_title": {
        "uz": "✏️ <b>Buyurtma #{order_id} — tarkibni o'zgartirish</b>\n\n"
              "➖/➕ sonini o'zgartiradi, nomiga bossangiz aniq sonini yozasiz, 🗑 olib tashlaydi.\n"
              "O'zgarishlar faqat «💾 Saqlash» bosilganda kuchga kiradi.",
        "ru": "✏️ <b>Заказ #{order_id} — изменение состава</b>\n\n"
              "➖/➕ меняют количество, нажмите на название, чтобы ввести точное число, 🗑 удаляет.\n"
              "Изменения применяются только после «💾 Сохранить».",
    },
    "oe_bonus_note": {
        "uz": "🎁 Bonus/sovg'a qatorlari o'zgarmaydi:",
        "ru": "🎁 Бонусные/подарочные позиции не меняются:",
    },
    "oe_totals": {
        "uz": "Mahsulotlar: <b>{goods}</b> so'm (avval {old_goods})\nJami to'lov: <b>{total}</b> so'm (avval {old_total})",
        "ru": "Товары: <b>{goods}</b> сум (было {old_goods})\nИтого к оплате: <b>{total}</b> сум (было {old_total})",
    },
    "oe_btn_add": {"uz": "➕ Mahsulot qo'shish", "ru": "➕ Добавить товар"},
    "oe_btn_price": {"uz": "💰 {name}: {price} so'm — narxini o'zgartirish",
                     "ru": "💰 {name}: {price} сум — изменить цену"},
    "oe_ask_price": {
        "uz": ("💰 <b>{name}</b> — yangi narx (1 dona uchun).\n\n"
               "Hozir: {price} so'm · katalogda: {base} so'm\n\n"
               "Narxni yozing (masalan <code>92000</code>) yoki chegirma foizini "
               "(masalan <code>10%</code>). <code>0</code> — chegirmasiz narx."),
        "ru": ("💰 <b>{name}</b> — новая цена (за 1 шт.).\n\n"
               "Сейчас: {price} сум · в каталоге: {base} сум\n\n"
               "Напишите цену (например <code>92000</code>) или процент скидки "
               "(например <code>10%</code>). <code>0</code> — цена без скидки."),
    },
    "oe_bad_price": {
        "uz": "Narxni tushunmadim. Masalan: 92000 yoki 10%",
        "ru": "Не понял цену. Например: 92000 или 10%",
    },
    "oe_btn_save": {"uz": "💾 Saqlash", "ru": "💾 Сохранить"},
    "oe_btn_cancel": {"uz": "✖️ Bekor qilish", "ru": "✖️ Отмена"},
    "oe_not_editable": {
        "uz": "Bu buyurtmani endi o'zgartirib bo'lmaydi (holati: {status}).",
        "ru": "Этот заказ уже нельзя изменить (статус: {status}).",
    },
    "oe_session_lost": {
        "uz": "Tahrirlash sessiyasi tugagan — buyurtmani qayta oching.",
        "ru": "Сессия редактирования истекла — откройте заказ заново.",
    },
    "oe_last_line": {
        "uz": "Oxirgi mahsulotni olib tashlab bo'lmaydi. Kerak bo'lsa buyurtmani bekor qiling.",
        "ru": "Нельзя удалить последний товар. При необходимости отмените заказ.",
    },
    "oe_ask_qty": {
        "uz": "«{name}» uchun yangi sonni yozing (butun son, 0 — olib tashlash). /cancel — orqaga.",
        "ru": "Введите новое количество для «{name}» (целое число, 0 — удалить). /cancel — назад.",
    },
    "oe_bad_qty": {
        "uz": "Butun son yozing, masalan 2.",
        "ru": "Введите целое число, например 2.",
    },
    "oe_ask_decimal_qty": {
        "uz": "«{name}» uchun yangi miqdorni yozing, masalan 0.5 (0 — olib tashlash). /cancel — orqaga.",
        "ru": "Введите новое количество для «{name}», например 0.5 (0 — удалить). /cancel — назад.",
    },
    "oe_bad_decimal_qty": {
        "uz": "Musbat son yozing, masalan 0.5. 0 — olib tashlash.",
        "ru": "Введите положительное число, например 0.5. 0 — удалить.",
    },
    "oe_ask_search": {
        "uz": "Qo'shiladigan mahsulot nomini yozing (uz yoki ru). /cancel — orqaga.",
        "ru": "Введите название товара для добавления (uz или ru). /cancel — назад.",
    },
    "oe_no_results": {
        "uz": "Hech narsa topilmadi. Boshqa nom yozing yoki /cancel.",
        "ru": "Ничего не найдено. Введите другое название или /cancel.",
    },
    "oe_pick": {
        "uz": "Mahsulotni tanlang (1 dona qo'shiladi, keyin sonini o'zgartirasiz):",
        "ru": "Выберите товар (добавится 1 шт., количество можно изменить):",
    },
    "oe_out_of_stock": {
        "uz": "⚠️ «{name}» omborda yetarli emas: kerak {need}, bor {available}.",
        "ru": "⚠️ «{name}» недостаточно на складе: нужно {need}, есть {available}.",
    },
    "oe_changed": {
        "uz": "Buyurtma siz tahrirlayotgan paytda o'zgargan (boshqa admin yoki holat o'zgardi). Qayta oching.",
        "ru": "Заказ изменился, пока вы его редактировали (другой админ или статус). Откройте заново.",
    },
    "oe_no_changes": {"uz": "Hech narsa o'zgarmadi.", "ru": "Ничего не изменилось."},
    "oe_saved": {
        "uz": "✅ Buyurtma #{order_id} o'zgartirildi.\nJami: {old_total} → <b>{new_total}</b> so'm.{paid_note}",
        "ru": "✅ Заказ #{order_id} изменён.\nИтого: {old_total} → <b>{new_total}</b> сум.{paid_note}",
    },
    "oe_paid_note": {
        "uz": "\n⚠️ Bu buyurtma onlayn to'langan — farqni mijoz bilan alohida hal qiling.",
        "ru": "\n⚠️ Заказ оплачен онлайн — разницу решите с клиентом отдельно.",
    },
    "oe_btn_notify": {"uz": "📨 Mijozga xabar berish", "ru": "📨 Уведомить клиента"},
    "oe_btn_back_order": {"uz": "📦 Buyurtmaga qaytish", "ru": "📦 К заказу"},
    "oe_notified": {"uz": "Mijozga yuborildi ✅", "ru": "Клиенту отправлено ✅"},
    "oe_notify_failed": {"uz": "Mijozga yuborib bo'lmadi.", "ru": "Не удалось отправить клиенту."},
    "buyer_order_edited": {
        "uz": "✏️ <b>Buyurtmangiz #{order_id} yangilandi</b>\n\n{items}\n💰 Jami: <b>{total}</b> so'm\n\n"
              "Savollar bo'lsa, shu yerga yozing.",
        "ru": "✏️ <b>Ваш заказ #{order_id} обновлён</b>\n\n{items}\n💰 Итого: <b>{total}</b> сум\n\n"
              "Если есть вопросы, напишите сюда.",
    },
    "order_deleted": {
        "uz": "🗑 Buyurtma #{order_id} bazadan o'chirildi.",
        "ru": "🗑 Заказ #{order_id} удалён из базы.",
    },
    "btn_reactivate_order": {
        "uz": "♻️ Qayta faollashtirish",
        "ru": "♻️ Восстановить заказ",
    },
    "confirm_reactivate_order": {
        "uz": "♻️ Buyurtma #{order_id} qayta faollashtiriladi va avvalgi holatiga qaytadi: <b>{status}</b>.\nMahsulotlar zaxiradan qayta ayiriladi. Mijozga xabar yuborilmaydi. Davom etamizmi?",
        "ru": "♻️ Заказ #{order_id} будет восстановлен в прежнем статусе: <b>{status}</b>.\nТовары снова спишутся со склада. Клиенту сообщение не отправляется. Продолжить?",
    },
    "order_reactivated": {
        "uz": "♻️ Buyurtma #{order_id} qayta faollashtirildi: {status}",
        "ru": "♻️ Заказ #{order_id} восстановлен: {status}",
    },
    "order_not_cancelled": {
        "uz": "Buyurtma #{order_id} bekor qilinmagan — holati: {status}",
        "ru": "Заказ #{order_id} не отменён — статус: {status}",
    },
    "btn_open_order": {
        "uz": "📦 Buyurtmani ochish",
        "ru": "📦 Открыть заказ",
    },
    "order_not_found": {
        "uz": "❌ Buyurtma topilmadi.",
        "ru": "❌ Заказ не найден.",
    },
    # A button on the card of an order an admin already deleted (🗑) —
    # shown as an alert, so it stays under Telegram's 200 characters.
    "order_gone_alert": {
        "uz": "🗑 Buyurtma #{order_id} o'chirilgan — u bazada yo'q, bu kartadagi tugmalar endi ishlamaydi.",
        "ru": "🗑 Заказ #{order_id} удалён — его нет в базе, кнопки этой карточки больше не работают.",
    },
    "cheque_from_customer": {
        "uz": "🧾 Buyurtma #{order_id} uchun to'lov cheki\nMijoz: {name}",
        "ru": "🧾 Чек оплаты для заказа #{order_id}\nКлиент: {name}",
    },
    "choose_payment": {
        "uz": "💳 To'lov turini tanlang:",
        "ru": "💳 Выберите способ оплаты:",
    },
    "order_created": {
        "uz": "✅ Buyurtma #{order_id} yaratildi!\n\n"
              "Tez orada siz bilan bog'lanamiz.\n"
              "Buyurtma holati: ⏳ Kutilmoqda",
        "ru": "✅ Заказ #{order_id} создан!\n\n"
              "Мы свяжемся с вами в ближайшее время.\n"
              "Статус заказа: ⏳ Ожидает",
    },
    # Sent to the buyer right after the order is placed (handlers/cart.py
    # send_order_thanks) — owner request 2026-09-30.
    "order_thanks": {
        "uz": "🙏 Xaridingiz uchun katta rahmat! Buyurtmangiz #{order_id} qabul qilindi.",
        "ru": "🙏 Большое спасибо за покупку! Ваш заказ #{order_id} принят.",
    },
    "order_thanks_self": {
        "uz": "🚚 Buyurtmangiz Toshkent bo'ylab Ketoshop kuryeri orqali <b>24 soat ichida</b> yetkazib beriladi.",
        "ru": "🚚 Ваш заказ будет доставлен курьером Ketoshop по Ташкенту <b>в течение 24 часов</b>.",
    },
    "order_thanks_yandex": {
        "uz": "🚖 Buyurtmangiz Yandex orqali yuboriladi. Yetkazib berish vaqti yoki boshqa savollar "
              "bo'yicha adminimiz bilan bemalol bog'lanishingiz mumkin:\n"
              "💬 @{support_username}\n📞 {support_phone}\n\nSizga yordam berishdan doim xursandmiz! 😊",
        "ru": "🚖 Ваш заказ будет отправлен через Яндекс. По вопросам времени доставки или любым другим "
              "вопросам вы можете связаться с нашим администратором:\n"
              "💬 @{support_username}\n📞 {support_phone}\n\nМы всегда рады вам помочь! 😊",
    },
    "order_cancelled": {
        "uz": "❌ Buyurtma bekor qilindi",
        "ru": "❌ Заказ отменён",
    },
    "btn_use_saved_info": {
        "uz": "📋 Saqlangan ma'lumotlarni ishlatish",
        "ru": "📋 Использовать сохранённые данные",
    },
    "btn_enter_new_info": {
        "uz": "✏️ Yangi ma'lumotlar kiritish",
        "ru": "✏️ Ввести новые данные",
    },
    "saved_info_prompt": {
        "uz": "Sizda saqlangan ma'lumotlar bor:\n📱 {phone}\n📍 {address}\n\nUlarni ishlatishni xohlaysizmi?",
        "ru": "У вас есть сохранённые данные:\n📱 {phone}\n📍 {address}\n\nХотите использовать их?",
    },

    # ===== ORDER STATUS =====
    "no_orders": {
        "uz": "📦 Sizda hali buyurtmalar yo'q",
        "ru": "📦 У вас пока нет заказов",
    },
    "my_orders_title": {
        "uz": "📦 <b>Buyurtmalaringiz:</b>\n\n",
        "ru": "📦 <b>Ваши заказы:</b>\n\n",
    },
    "order_item": {
        "uz": "🔹 Buyurtma #{id} — {date}\n   {status} | 💰 {total} so'm\n\n",
        "ru": "🔹 Заказ #{id} — {date}\n   {status} | 💰 {total} сум\n\n",
    },
    "reorder_success": {
        "uz": "✅ {count} ta mahsulot savatga qo'shildi!",
        "ru": "✅ {count} товар(ов) добавлено в корзину!",
    },
    "reorder_empty": {
        "uz": "😔 Buyurtmadagi mahsulotlar hozir mavjud emas",
        "ru": "😔 Товары из заказа сейчас недоступны",
    },
    "order_status_pending": {"uz": "⏳ Kutilmoqda", "ru": "⏳ Ожидает"},
    "order_status_confirmed": {"uz": "✅ Tasdiqlangan", "ru": "✅ Подтверждён"},
    "order_status_preparing": {"uz": "👨‍🍳 Tayyorlanmoqda", "ru": "👨‍🍳 Готовится"},
    "order_status_ready": {"uz": "📦 Tayyor", "ru": "📦 Готов"},
    "order_status_shipped": {"uz": "🚚 Yo'lda", "ru": "🚚 В пути"},
    "order_status_delivering": {"uz": "🚚 Yetkazilmoqda", "ru": "🚚 Доставляется"},
    "order_status_delivered": {"uz": "📦 Yetkazildi", "ru": "📦 Доставлен"},
    "order_status_pickup_collected": {"uz": "✅ Olib ketildi", "ru": "✅ Забран из магазина"},
    "order_status_cancelled": {"uz": "❌ Bekor qilingan", "ru": "❌ Отменён"},

    # ===== SELLER PANEL =====
    "seller_panel": {
        "uz": "👑 <b>Boshqaruv paneli</b>\n\n"
              "Mahsulotlar, buyurtmalar va sozlamalar — bir joyda.",
        "ru": "👑 <b>Панель управления</b>\n\n"
              "Товары, заказы и настройки — в одном месте.",
    },
    "btn_add_product": {"uz": "➕ Mahsulot qo'shish", "ru": "➕ Добавить товар"},
    "btn_my_products": {"uz": "📋 Mening mahsulotlarim", "ru": "📋 Мои товары"},
    "btn_seller_orders": {"uz": "📦 Buyurtmalar", "ru": "📦 Заказы"},
    "btn_seller_stats": {"uz": "📈 Statistika", "ru": "📈 Статистика"},

    "enter_product_name": {
        "uz": "📝 Mahsulot nomini kiriting:\n\n"
              "💡 <i>Iltimos, <b>lotin alifbosida</b> yozing — bot Кирилл va Rus "
              "tillariga avtomatik o'giradi.</i>",
        "ru": "📝 Введите название товара:\n\n"
              "💡 <i>Пожалуйста, пишите <b>латиницей</b> — бот сам сконвертирует "
              "в Кирилл и переведёт на русский.</i>",
    },
    "enter_product_desc": {
        "uz": "📝 Mahsulot tavsifini kiriting:\n\n"
              "💡 <i>Lotin alifbosida yozing — boshqa tillarga avtomatik moslashtiriladi.</i>\n"
              "📷 <i>Uzun tavsif ham to'liq chiqadi: kerak bo'lsa rasm va matn alohida yuboriladi.</i>",
        "ru": "📝 Введите описание товара:\n\n"
              "💡 <i>Пишите латиницей — на другие языки преобразуется автоматически.</i>\n"
              "📷 <i>Длинное описание тоже будет показано целиком: при необходимости фото и текст отправятся отдельно.</i>",
    },
    "desc_too_long_warn": {
        "uz": "✅ Tavsif saqlandi ({n} belgi). Rasm ostiga sig'masa, "
              "to'liq matn alohida xabarda chiqadi. Qisqartirish shart emas.",
        "ru": "✅ Описание сохранено ({n} символов). Если оно не поместится под фото, "
              "полный текст придёт отдельным сообщением. Сокращать не нужно.",
    },
    "enter_product_price": {
        "uz": "💰 Narxini kiriting (so'mda):",
        "ru": "💰 Введите цену (в сумах):",
    },
    "enter_product_unit": {
        "uz": "📏 Birligini tanlang:",
        "ru": "📏 Выберите единицу измерения:",
    },
    "enter_product_quantity": {
        "uz": "📦 Mavjud miqdorni kiriting (qadog'i 1 kg'dan katta bo'lsa, masalan 5kg — kg'da):",
        "ru": "📦 Введите доступное количество (если упаковка больше 1 кг, например 5кг — в кг):",
    },
    "enter_product_photo": {
        "uz": "📸 Mahsulot rasmini yuboring (yoki /skip bosing):",
        "ru": "📸 Отправьте фото товара (или нажмите /skip):",
    },
    "enter_product_photo_edit": {
        "uz": "📸 Yangi rasmni yuboring:",
        "ru": "📸 Отправьте новое фото:",
    },
    "enter_extra_media": {
        "uz": "📸🎬 Qo'shimcha rasm yoki video yuboring.\nTugatish uchun /done bosing.",
        "ru": "📸🎬 Отправьте дополнительные фото или видео.\nДля завершения нажмите /done.",
    },
    "extra_media_saved": {
        "uz": "✅ Saqlandi! Yana yuboring yoki /done bosing.",
        "ru": "✅ Сохранено! Отправьте ещё или нажмите /done.",
    },
    "media_list": {
        "uz": "🖼 Qo'shimcha media: {count} ta\nO'chirish uchun bosing yoki yangi qo'shing:",
        "ru": "🖼 Дополнительные медиа: {count} шт.\nНажмите для удаления или добавьте новые:",
    },
    "select_product_category": {
        "uz": "📂 Kategoriyani tanlang:",
        "ru": "📂 Выберите категорию:",
    },
    "product_added": {
        "uz": "✅ Mahsulot muvaffaqiyatli qo'shildi!",
        "ru": "✅ Товар успешно добавлен!",
    },
    "invalid_price": {
        "uz": "❌ Noto'g'ri narx. Faqat raqam kiriting:",
        "ru": "❌ Неверная цена. Введите только число:",
    },
    "invalid_quantity": {
        "uz": "❌ Noto'g'ri miqdor. Faqat raqam kiriting:",
        "ru": "❌ Неверное количество. Введите только число:",
    },
    "no_seller_products": {
        "uz": "📋 Sizda hali mahsulotlar yo'q",
        "ru": "📋 У вас пока нет товаров",
    },
    "btn_edit_product": {"uz": "✏️ Tahrirlash", "ru": "✏️ Редактировать"},
    "btn_delete_product": {"uz": "🗑 O'chirish", "ru": "🗑 Удалить"},
    "btn_edit_name": {"uz": "📝 Nomi", "ru": "📝 Название"},
    "btn_edit_price": {"uz": "💰 Narxi", "ru": "💰 Цена"},
    "btn_edit_discount": {"uz": "🔥 Chegirma %", "ru": "🔥 Скидка %"},
    "btn_edit_low_stock": {"uz": "⚠️ Kam qoldiq chegarasi", "ru": "⚠️ Порог низкого остатка"},
    "btn_edit_cost_price": {"uz": "💼 Asl narx (tannarx)", "ru": "💼 Себестоимость"},
    "btn_edit_name_ru": {"uz": "🇷🇺 Nomi (rus)", "ru": "🇷🇺 Название (рус)"},
    "btn_edit_desc_ru": {"uz": "🇷🇺 Tavsif (rus)", "ru": "🇷🇺 Описание (рус)"},
    # 🧾 Tarkibi (product_composition.py, 2026-10-28)
    "product_composition": {"uz": "Tarkibi", "ru": "Состав"},
    "btn_edit_composition": {"uz": "🧾 Tarkib", "ru": "🧾 Состав"},
    "btn_edit_composition_ru": {"uz": "🇷🇺 Tarkib (rus)", "ru": "🇷🇺 Состав (рус)"},
    "enter_product_composition": {
        "uz": ("🧾 <b>Mahsulot tarkibi</b>\n\n"
               "Tarkibni qadoqdagi yorliqdan ko'chirib yozing, masalan: «Bodom uni — 100%» yoki "
               "«Kakao massasi, eritritol, kakao yog'i, fundiq».\n"
               "Ruschasi avtomatik tarjima qilinadi (keyin «🇷🇺 Tarkib (rus)» bilan tuzatsa bo'ladi).\n\n"
               "Hozirgi tarkib: {current}\n\n"
               "<i>O'chirish uchun «-» yuboring.</i>"),
        "ru": ("🧾 <b>Состав товара</b>\n\n"
               "Перепишите состав с этикетки, например: «Миндальная мука — 100%» или "
               "«Какао тёртое, эритритол, какао-масло, фундук».\n"
               "Русский вариант переведётся автоматически (потом можно поправить кнопкой «🇷🇺 Состав (рус)»).\n\n"
               "Сейчас: {current}\n\n"
               "<i>Чтобы удалить, отправьте «-».</i>"),
    },
    "enter_product_composition_ru": {
        "uz": ("🇷🇺 <b>Ruscha tarkib</b>\n\nRus tilidagi mijozlar shuni ko'radi.\n\n"
               "Hozirgi: {current}\n\n<i>Yangi matnni yozing yoki o'chirish uchun «-» yuboring.</i>"),
        "ru": ("🇷🇺 <b>Состав на русском</b>\n\nЕго видят покупатели на русском.\n\n"
               "Сейчас: {current}\n\n<i>Напишите новый текст или «-», чтобы удалить.</i>"),
    },
    "composition_saved": {
        "uz": "✅ Tarkib saqlandi — do'konda va katalogda darhol ko'rinadi.",
        "ru": "✅ Состав сохранён — уже виден в магазине и каталоге.",
    },
    "composition_not_set": {"uz": "kiritilmagan", "ru": "не указан"},
    "btn_edit_unit": {"uz": "📐 O'lchov birligi", "ru": "📐 Единица измерения"},
    "btn_edit_b2b_price": {"uz": "🏢 Optom narx", "ru": "🏢 Оптовая цена"},
    "btn_edit_b2b_only": {"uz": "🔒 Sotuv turi (B2B/Do'kon)", "ru": "🔒 Тип продажи (B2B/Магазин)"},
    "btn_find_product": {"uz": "🔎 Mahsulot qidirish", "ru": "🔎 Найти товар"},
    "select_sale_type": {
        "uz": "🏢 <b>Sotuv turini tanlang</b>:\n\n🏪 <b>Umumiy do'kon</b> — oddiy xaridorlar katalogida ko'rinadi.\n🏢 <b>Faqat B2B (Optom)</b> — faqat adminlarga ko'rinadi, oddiy mijozlardan yashiriladi.",
        "ru": "🏢 <b>Выберите тип продажи</b>:\n\n🏪 <b>Общий магазин</b> — виден в обычном каталоге.\n🏢 <b>Только B2B (Оптом)</b> — виден только админам, скрыт от покупателей.",
    },
    "sale_type_all": {"uz": "🏪 Umumiy do'kon (hamma ko'radi)", "ru": "🏪 Общий магазин (видят все)"},
    "sale_type_b2b": {"uz": "🏢 Faqat B2B / Optom (yopiq)", "ru": "🏢 Только B2B / Оптом (скрытый)"},
    "select_product_unit": {
        "uz": "📐 <b>O'lchov birligini tanlang</b>\n\n<i>Diqqat: kg va gramm mijozga «dona» bo'lib ko'rinadi.</i>",
        "ru": "📐 <b>Выберите единицу измерения</b>\n\n<i>Внимание: кг и граммы показываются покупателю как «шт».</i>",
    },
    "enter_product_name_ru": {
        "uz": ("🇷🇺 <b>Ruscha nomi</b>\n\n"
               "Rus tilidagi mijozlar shu nomni ko'radi.\n"
               "<i>Yangi nom yozing:</i>"),
        "ru": ("🇷🇺 <b>Название на русском</b>\n\n"
               "Русскоязычные покупатели видят именно его.\n"
               "<i>Напишите новое название:</i>"),
    },
    "enter_product_desc_ru": {
        "uz": ("🇷🇺 <b>Ruscha tavsif</b>\n\n"
               "Rus tilidagi mijozlar shu tavsifni ko'radi.\n"
               "<i>Yangi tavsifni yozing:</i>"),
        "ru": ("🇷🇺 <b>Описание на русском</b>\n\n"
               "Русскоязычные покупатели видят именно его.\n"
               "<i>Напишите новое описание:</i>"),
    },
    "enter_b2b_price": {
        "uz": ("🏢 <b>Optom narx (1 kg uchun)</b>\n\n"
               "Optomchilarga sotiladigan narxni so'mda kiriting.\n"
               "Bu faqat adminlarga ko'rinadi — mijozlar chakana narxni ko'radi.\n\n"
               "<i>Optomga sotilmasa /skip yuboring.</i>"),
        "ru": ("🏢 <b>Оптовая цена (за 1 кг)</b>\n\n"
               "Введите цену для оптовых покупателей в сумах.\n"
               "Видна только админам — покупатели видят розничную цену.\n\n"
               "<i>Если оптом не продаётся — отправьте /skip.</i>"),
    },
    "invalid_b2b_price": {
        "uz": "⚠️ Optom narxni son bilan yuboring, masalan: 42000 (yoki /skip)",
        "ru": "⚠️ Отправьте оптовую цену числом, например: 42000 (или /skip)",
    },
    "find_product_prompt": {
        "uz": ("🔎 <b>Mahsulot qidirish</b>\n\n"
               "Mahsulot nomining bir qismini yozing — o'zbekcha yoki ruscha.\n"
               "<i>Masalan: bodom · эритрит · kunjut</i>"),
        "ru": ("🔎 <b>Поиск товара</b>\n\n"
               "Напишите часть названия — по-узбекски или по-русски.\n"
               "<i>Например: bodom · эритрит · kunjut</i>"),
    },
    "find_product_too_short": {
        "uz": "⚠️ Kamida 2 ta harf yozing.",
        "ru": "⚠️ Напишите хотя бы 2 буквы.",
    },
    "find_product_found": {
        "uz": "🔎 <b>{count} ta mahsulot topildi.</b> Tahrirlash uchun tanlang:",
        "ru": "🔎 <b>Найдено товаров: {count}.</b> Выберите для редактирования:",
    },
    "find_product_none": {
        "uz": "🔍 «{query}» bo'yicha hech narsa topilmadi. Boshqa so'z bilan urinib ko'ring.",
        "ru": "🔍 По «{query}» ничего не найдено. Попробуйте другое слово.",
    },
    "enter_cost_price": {
        "uz": (
            "💼 <b>Asl narx (tannarx)</b>\n\n"
            "Mahsulotni qabul qilgan narxingizni kiriting (so'mda).\n"
            "Bu faqat adminlar uchun — buhgalteriya hisob-kitobida foydaga aylantiriladi.\n\n"
            "Bilmasangiz yoki keyin kiritmoqchi bo'lsangiz <b>/skip</b> yuboring."
        ),
        "ru": (
            "💼 <b>Себестоимость</b>\n\n"
            "Введите цену, по которой вы получили товар (в сумах).\n"
            "Видна только админам — используется в бухгалтерском учёте для расчёта прибыли.\n\n"
            "Если не знаете или заполните позже — отправьте <b>/skip</b>."
        ),
    },
    "invalid_cost_price": {
        "uz": "❌ Noto'g'ri narx. 0 yoki musbat son kiriting (masalan: 12000):",
        "ru": "❌ Неверная цена. Введите 0 или положительное число (например: 12000):",
    },
    "btn_edit_category": {"uz": "📁 Kategoriyani o'zgartirish", "ru": "📁 Изменить категорию"},
    "enter_low_stock_threshold": {
        "uz": "⚠️ Kam qoldiq haqida xabar berish chegarasini kiriting (0 — global qiymat ishlatiladi):",
        "ru": "⚠️ Введите порог уведомления о низком остатке (0 — использовать глобальное значение):",
    },
    "invalid_low_stock_threshold": {
        "uz": "❌ Noto'g'ri qiymat. 0 yoki musbat butun son kiriting:",
        "ru": "❌ Неверное значение. Введите 0 или положительное целое число:",
    },
    "enter_product_discount": {
        "uz": "🔥 Chegirma foizini kiriting (0-100). 0 — chegirma yo'q:",
        "ru": "🔥 Введите процент скидки (0-100). 0 — без скидки:",
    },
    "invalid_discount": {
        "uz": "❌ Noto'g'ri foiz. 0 dan 100 gacha butun son kiriting (masalan: 15):",
        "ru": "❌ Неверный процент. Введите целое число от 0 до 100 (например: 15):",
    },
    "enter_discount_days": {
        "uz": "⏳ Chegirma necha kun amal qiladi? (0 — muddat yo'q)",
        "ru": "⏳ Сколько дней действует скидка? (0 — без срока)",
    },
    "invalid_discount_days": {
        "uz": "❌ Noto'g'ri kunlar soni. 0 dan 365 gacha butun son kiriting:",
        "ru": "❌ Неверное количество дней. Введите целое число от 0 до 365:",
    },
    "product_discount_until": {
        "uz": "⏳ Chegirma {date} gacha amal qiladi",
        "ru": "⏳ Скидка действует до {date}",
    },
    "btn_edit_desc": {"uz": "📄 Tavsif", "ru": "📄 Описание"},
    "btn_edit_quantity": {"uz": "📦 Miqdori", "ru": "📦 Количество"},
    "btn_edit_photo": {"uz": "📸 Rasm", "ru": "📸 Фото"},
    "btn_edit_media": {"uz": "🎬 Media", "ru": "🎬 Медиа"},
    "btn_add_media": {"uz": "➕ Rasm/Video qo'shish", "ru": "➕ Добавить фото/видео"},
    "edit_product_choose": {
        "uz": "✏️ <b>{name}</b> — nimani o'zgartirmoqchisiz?",
        "ru": "✏️ <b>{name}</b> — что хотите изменить?",
    },
    "product_updated": {
        "uz": "✅ Mahsulot yangilandi",
        "ru": "✅ Товар обновлён",
    },
    "product_deleted": {
        "uz": "🗑 Mahsulot o'chirildi",
        "ru": "🗑 Товар удалён",
    },
    "confirm_delete": {
        "uz": "⚠️ Haqiqatan ham bu mahsulotni o'chirmoqchimisiz?",
        "ru": "⚠️ Вы действительно хотите удалить этот товар?",
    },
    "btn_yes": {"uz": "✅ Ha", "ru": "✅ Да"},
    "btn_no": {"uz": "❌ Yo'q", "ru": "❌ Нет"},
    "btn_contact_buyer": {"uz": "💬 Mijoz bilan bog'lanish", "ru": "💬 Связаться с клиентом"},
    "btn_message_client": {"uz": "✍️ Mijozga xabar (bot orqali)", "ru": "✍️ Сообщение клиенту (через бота)"},
    "message_client_prompt": {
        "uz": "✍️ Buyurtma #{order_id} mijoziga yuboriladigan xabarni yozing.\n\n💡 Xabar bot nomidan yetib boradi. Bekor qilish: /cancel",
        "ru": "✍️ Напишите сообщение клиенту заказа #{order_id}.\n\n💡 Сообщение придёт от имени бота. Отмена: /cancel",
    },
    "message_client_received": {
        "uz": "📩 <b>Ketoshop</b> — buyurtma #{order_id} bo'yicha xabar:",
        "ru": "📩 <b>Ketoshop</b> — сообщение по заказу #{order_id}:",
    },
    "message_client_sent": {"uz": "✅ Xabar mijozga yuborildi.", "ru": "✅ Сообщение отправлено клиенту."},
    "message_client_failed": {
        "uz": "❌ Yuborib bo'lmadi — mijoz botni bloklagan yoki botni hech qachon ishga tushirmagan.",
        "ru": "❌ Не удалось отправить — клиент заблокировал бота или ни разу не запускал его.",
    },
    "message_client_cancelled": {"uz": "Bekor qilindi.", "ru": "Отменено."},
    "btn_leave_review": {"uz": "⭐ Fikr qoldirish", "ru": "⭐ Оставить отзыв"},
    "btn_report_issue": {"uz": "⚠️ Shikoyat yuborish", "ru": "⚠️ Сообщить о проблеме"},
    "review_pick_product": {
        "uz": "🛍 Qaysi mahsulot uchun fikr qoldirmoqchisiz?",
        "ru": "🛍 Для какого товара вы хотите оставить отзыв?",
    },
    "complaint_prompt": {
        "uz": "⚠️ <b>Shikoyat — Buyurtma #{order_id}</b>\n\nMuammo haqida batafsil yozing. Bizning jamoa tez orada javob beradi.",
        "ru": "⚠️ <b>Жалоба — Заказ #{order_id}</b>\n\nПожалуйста, опишите проблему. Наша команда скоро свяжется с вами.",
    },
    "complaint_received": {
        "uz": "✅ Shikoyatingiz qabul qilindi. Tez orada siz bilan bog'lanamiz. Rahmat!",
        "ru": "✅ Ваша жалоба принята. Мы скоро свяжемся с вами. Спасибо!",
    },
    "complaint_from_buyer": {
        "uz": "⚠️ <b>Yangi shikoyat — Buyurtma #{order_id}</b>\n\n👤 {name}\n💬 {contact}\n📱 {phone}\n\n<b>Shikoyat:</b>\n{text}",
        "ru": "⚠️ <b>Новая жалоба — Заказ #{order_id}</b>\n\n👤 {name}\n💬 {contact}\n📱 {phone}\n\n<b>Жалоба:</b>\n{text}",
    },
    "freeform_received": {
        "uz": "✅ Xabaringiz qabul qilindi. Operatorlarimiz tez orada siz bilan bog'lanadi.\n\nXarid qilish uchun quyidagi menyudan foydalanishingiz mumkin:",
        "ru": "✅ Ваше сообщение получено. Наш оператор скоро свяжется с вами.\n\nДля покупок можете воспользоваться меню ниже:",
    },
    "freeform_from_buyer": {
        "uz": "💬 <b>Botga yozilgan xabar</b>\n\n👤 {name}\n💬 {contact}\n\n<b>Xabar:</b>\n{text}",
        "ru": "💬 <b>Сообщение, написанное боту</b>\n\n👤 {name}\n💬 {contact}\n\n<b>Сообщение:</b>\n{text}",
    },
    "freeform_reply_to_buyer": {
        "uz": "💬 <b>Ketoshop javobi:</b>\n\n{text}",
        "ru": "💬 <b>Ответ Ketoshop:</b>\n\n{text}",
    },

    # ===== UNITS =====
    "unit_kg": {"uz": "kg", "ru": "кг"},
    "unit_g": {"uz": "g", "ru": "г"},
    "unit_piece": {"uz": "dona", "ru": "шт"},
    "unit_liter": {"uz": "litr", "ru": "л"},
    "unit_bundle": {"uz": "bog'lam", "ru": "пучок"},
    "unit_jar": {"uz": "banka", "ru": "банка"},

    # ===== SELLER ORDERS =====
    "seller_no_orders": {
        "uz": "📦 Sizga hali buyurtmalar kelmagan",
        "ru": "📦 У вас пока нет заказов",
    },
    "btn_accept_order": {"uz": "✅ Qabul qilish", "ru": "✅ Принять"},
    "btn_reject_order": {"uz": "❌ Rad etish", "ru": "❌ Отклонить"},
    "btn_mark_ready": {"uz": "📦 Tayyor", "ru": "📦 Готов"},
    "order_marked_ready": {"uz": "📦 Buyurtma tayyor deb belgilandi.", "ru": "📦 Заказ отмечен готовым."},
    "btn_mark_shipped": {"uz": "🚚 Yo'lga chiqdi", "ru": "🚚 Отправить"},
    "btn_mark_delivered": {"uz": "📦 Yetkazildi", "ru": "📦 Доставлен"},
    "order_accepted": {
        "uz": "✅ Buyurtma qabul qilindi",
        "ru": "✅ Заказ принят",
    },
    "order_act_already_done": {
        "uz": "ℹ️ Bu buyurtmani boshqa admin allaqachon yangilagan",
        "ru": "ℹ️ Этот заказ уже обновлён другим админом",
    },
    "order_rejected": {
        "uz": "❌ Buyurtma rad etildi",
        "ru": "❌ Заказ отклонён",
    },
    "order_marked_shipped": {
        "uz": "🚚 Buyurtma yo'lda deb belgilandi",
        "ru": "🚚 Заказ отмечен как «в пути»",
    },
    "order_marked_delivered": {
        "uz": "📦 Buyurtma yetkazildi deb belgilandi",
        "ru": "📦 Заказ отмечен как доставленный",
    },

    # ===== SELLER STATS =====
    "seller_stats": {
        "uz": "📈 <b>Statistika:</b>\n\n"
              "📦 Jami mahsulotlar: {products}\n"
              "🛒 Jami buyurtmalar: {orders}\n"
              "✅ Yakunlangan: {completed}\n"
              "💰 Jami daromad: {revenue} so'm",
        "ru": "📈 <b>Статистика:</b>\n\n"
              "📦 Всего товаров: {products}\n"
              "🛒 Всего заказов: {orders}\n"
              "✅ Выполнено: {completed}\n"
              "💰 Общий доход: {revenue} сум",
    },

    # ===== HELP =====
    "help_text": {
        "uz": "📖 <b>Botdan foydalanish qo'llanmasi</b>\n\n"
              "🛒 <b>1. Mahsulot tanlash</b>\n"
              "Katalog yoki <i>Mahsulot qidirish</i> orqali kerakli mahsulotni toping, "
              "ustiga bosing va <i>Savatga qo'shish</i> tugmasini bosing.\n\n"
              "🛍 <b>2. Savatni tekshirish</b>\n"
              "Asosiy menyudagi <i>Savat</i> tugmasi orqali tanlangan "
              "mahsulotlarni ko'ring va miqdorini sozlang.\n\n"
              "✅ <b>3. Buyurtma berish</b>\n"
              "Savatdan <i>Buyurtma berish</i> tugmasi:\n"
              "  • Telefon raqamini kiriting\n"
              "  • Joylashuvni yuboring (manzil avtomatik aniqlanadi)\n"
              "  • Manzil bo'yicha izoh — uy/qavat/kirish (kerak bo'lsa)\n"
              "  • Yetkazib berish usulini tanlang\n"
              "  • Qo'shimcha telefon raqami (kerak bo'lsa)\n"
              "  • Naqd yoki onlayn to'lov\n\n"
              "👤 <b>4. Kabinetim</b>\n"
              "Ismingiz, telefoningiz, <i>Buyurtmalarim</i> (har birining holati: "
              "Kutilmoqda → Tasdiqlangan → Yo'lda → Yetkazildi) va Keto balansingiz — "
              "hammasi shu bo'limda, bitta joyda.\n\n"
              "🎁 <b>5. Keto tanga (yangi!)</b>\n"
              "Har bir yetkazib berilgan buyurtmangiz uchun <b>Keto tanga</b> beriladi — "
              "qancha ko'p xarid qilsangiz, shuncha ko'p Keto va yuqori daraja "
              "(🥉 Bronza → 🥈 Kumush → 🥇 Oltin → 💎 Olmos) qo'lga kiritasiz. "
              "Balansingizni <i>Kabinetim</i>da yoki chatingizga qadalgan (pin) "
              "kartada har doim ko'rishingiz mumkin. Hozircha sinov rejimida — "
              "tez orada Keto'ni chegirmaga almashtirish imkoniyati ham qo'shiladi.\n\n"
              "🚚 <b>6. Yetkazib berish shartlari</b>\n"
              "<i>Yetkazib berish shartlari</i> tugmasida narx va muddatlar.\n\n"
              "🌐 <b>Til</b> — Tugma orqali UZ/RU ga almashtiring.\n\n"
              "Savollar yoki muammolar bo'lsa: @{support_username}\n"
              "📞 +998993641343",
        "ru": "📖 <b>Руководство по использованию бота</b>\n\n"
              "🛒 <b>1. Выбор товара</b>\n"
              "Через Каталог или <i>Поиск товара</i> найдите нужный товар, нажмите "
              "на него и нажмите <i>В корзину</i>.\n\n"
              "🛍 <b>2. Проверка корзины</b>\n"
              "Через кнопку <i>Корзина</i> в главном меню просмотрите "
              "выбранные товары и измените количество.\n\n"
              "✅ <b>3. Оформление заказа</b>\n"
              "В корзине нажмите <i>Оформить заказ</i>:\n"
              "  • Введите номер телефона\n"
              "  • Отправьте геолокацию (адрес определится автоматически)\n"
              "  • Комментарий к адресу — дом/этаж/подъезд (если нужно)\n"
              "  • Выберите способ доставки\n"
              "  • Дополнительный номер (если нужен)\n"
              "  • Наличные или онлайн-оплата\n\n"
              "👤 <b>4. Кабинет</b>\n"
              "Имя, телефон, <i>Мои заказы</i> (статус каждого: Ожидает → "
              "Подтверждён → В пути → Доставлен) и баланс Keto — всё в одном месте.\n\n"
              "🎁 <b>5. Монеты Keto (новинка!)</b>\n"
              "За каждый доставленный заказ начисляются <b>Keto</b> — чем больше "
              "покупаете, тем больше Keto и выше уровень "
              "(🥉 Бронза → 🥈 Серебро → 🥇 Золото → 💎 Алмаз). Баланс всегда виден "
              "в <i>Кабинете</i> или в закреплённой карточке в чате. Пока это "
              "тестовый режим — скоро добавим обмен Keto на скидки.\n\n"
              "🚚 <b>6. Условия доставки</b>\n"
              "В разделе <i>Условия доставки</i> — цены и сроки.\n\n"
              "🌐 <b>Язык</b> — Кнопка переключает между UZ/RU.\n\n"
              "Вопросы или проблемы: @{support_username}\n"
              "📞 +998993641343",
    },

    # ===== PAYMENT =====
    "payment_title": {
        "uz": "Buyurtma #{order_id} uchun to'lov",
        "ru": "Оплата заказа #{order_id}",
    },
    "payment_description": {
        "uz": "Ketoshop — Buyurtma #{order_id}",
        "ru": "Ketoshop — Заказ #{order_id}",
    },
    "payment_success": {
        "uz": "✅ To'lov muvaffaqiyatli amalga oshirildi!\nBuyurtma #{order_id}",
        "ru": "✅ Оплата прошла успешно!\nЗаказ #{order_id}",
    },

    # ===== KABINETIM (profile hub — name/phone/language/Keto/orders) =====
    "kabinetim_intro": {
        "uz": "👤 <b>Kabinetimga xush kelibsiz!</b>\n\n"
              "Bu yerda barcha shaxsiy ma'lumotlaringiz bir joyda:\n\n"
              "🙍 <b>Ma'lumotlaringiz</b> — ism, telefon, til\n\n"
              "🎁 <b>Keto balansi</b> — har bir yetkazib berilgan buyurtmangiz uchun "
              "avtomatik Keto tanga olasiz (mahsulot summasining bir qismi). "
              "Keto to'plagan sari darajangiz oshib boradi: 🥉 Bronza → 🥈 Kumush → "
              "🥇 Oltin → 💎 Olmos\n\n"
              "🏆 <b>Yutuqlar</b> — turli maqsadlarga erishganingizda (birinchi "
              "buyurtma, ko'p marta xarid va h.k.) yutuqlar ochiladi\n\n"
              "📦 <b>Buyurtmalarim</b> — barcha buyurtmalaringiz tarixi va holati\n\n"
              "Bu xabar faqat bir marta ko'rsatiladi — keyingi safar to'g'ridan-to'g'ri "
              "Kabinetimga o'tasiz.",
        "ru": "👤 <b>Добро пожаловать в Кабинет!</b>\n\n"
              "Здесь собраны все ваши личные данные:\n\n"
              "🙍 <b>Ваши данные</b> — имя, телефон, язык\n\n"
              "🎁 <b>Баланс Keto</b> — за каждый доставленный заказ вам автоматически "
              "начисляются монеты Keto (часть от суммы товаров). Чем больше Keto "
              "накопите, тем выше уровень: 🥉 Бронза → 🥈 Серебро → 🥇 Золото → 💎 Алмаз\n\n"
              "🏆 <b>Достижения</b> — открываются за разные цели (первый заказ, "
              "несколько покупок и т.д.)\n\n"
              "📦 <b>Мои заказы</b> — история и статус всех ваших заказов\n\n"
              "Это сообщение показывается только один раз — в следующий раз вы "
              "сразу попадёте в Кабинет.",
    },
    "btn_kabinetim_intro_continue": {"uz": "▶️ Kabinetimga o'tish", "ru": "▶️ Перейти в кабинет"},
    "kabinetim_title": {
        "uz": "👤 <b>Kabinetim</b>\n\n"
              "🙍 {name}\n"
              "📱 {phone}\n"
              "🌐 {lang_label}\n\n"
              "🎁 <b>Keto balansim</b>\n"
              "💰 Balans: <b>{balance} Keto</b>\n"
              "{level_line}\n"
              "{progress_line}\n\n"
              "🏆 Yutuqlar: <b>{unlocked}/{total}</b>",
        "ru": "👤 <b>Кабинет</b>\n\n"
              "🙍 {name}\n"
              "📱 {phone}\n"
              "🌐 {lang_label}\n\n"
              "🎁 <b>Мои Keto</b>\n"
              "💰 Баланс: <b>{balance} Keto</b>\n"
              "{level_line}\n"
              "{progress_line}\n\n"
              "🏆 Достижения: <b>{unlocked}/{total}</b>",
    },
    "kabinetim_no_phone": {"uz": "— (kiritilmagan)", "ru": "— (не указан)"},
    "kabinetim_top_level": {
        "uz": "🎉 Siz eng yuqori darajadasiz!",
        "ru": "🎉 Вы на самом высоком уровне!",
    },
    "kabinetim_progress": {
        "uz": "📈 Keyingi darajagacha: <b>{remaining} Keto</b>",
        "ru": "📈 До следующего уровня: <b>{remaining} Keto</b>",
    },
    "achievements_title": {
        "uz": "🏆 <b>Yutuqlarim</b> ({unlocked}/{total})\n",
        "ru": "🏆 <b>Мои достижения</b> ({unlocked}/{total})\n",
    },
    "achievement_locked": {
        "uz": "🔒 {title} — <i>{desc}</i>",
        "ru": "🔒 {title} — <i>{desc}</i>",
    },
    "achievement_unlocked": {
        "uz": "✅ {emoji} <b>{title}</b> — <i>{desc}</i>",
        "ru": "✅ {emoji} <b>{title}</b> — <i>{desc}</i>",
    },

    # ===== SEARCH =====
    "btn_search": {"uz": "🔍 Mahsulot qidirish", "ru": "🔍 Поиск товара"},
    "search_prompt": {
        "uz": "🔍 Mahsulot nomini yozing:",
        "ru": "🔍 Введите название товара:",
    },
    "search_results": {
        "uz": "🔍 <b>Qidiruv natijalari:</b> \"{query}\"\n"
              "Topildi: {count} ta mahsulot\n\n",
        "ru": "🔍 <b>Результаты поиска:</b> \"{query}\"\n"
              "Найдено: {count} товаров\n\n",
    },
    "search_empty": {
        "uz": "😔 \"{query}\" bo'yicha hech narsa topilmadi.\n"
              "Boshqa so'z bilan qidirib ko'ring yoki nima kerakligini shu chatga yozing — topib beramiz.",
        "ru": "😔 По запросу \"{query}\" ничего не найдено.\n"
              "Попробуйте другое слово или напишите в этот чат, что ищете, — подберём.",
    },
    "search_near": {
        "uz": "Balki shulardan birini qidiryapsizmi?",
        "ru": "Может быть, вы ищете одно из этих?",
    },
    "search_item": {
        "uz": "{i}. <b>{name}</b> — {price} so'm/{unit}\n",
        "ru": "{i}. <b>{name}</b> — {price} сум/{unit}\n",
    },
    "search_too_short": {
        "uz": "🔍 Kamida 2 ta harf kiriting",
        "ru": "🔍 Введите минимум 2 символа",
    },

    # ===== REVIEWS =====
    "btn_reviews": {"uz": "⭐ Sharhlar", "ru": "⭐ Отзывы"},
    "btn_write_review": {"uz": "✍️ Sharh yozish", "ru": "✍️ Написать отзыв"},
    "review_select_rating": {
        "uz": "⭐ Mahsulotni baholang (1-5):",
        "ru": "⭐ Оцените товар (1-5):",
    },
    "review_enter_comment": {
        "uz": "💬 Sharh yozing (yoki /skip bosing):",
        "ru": "💬 Напишите отзыв (или нажмите /skip):",
    },
    "review_saved": {
        "uz": "✅ Sharhingiz saqlandi! Rahmat!",
        "ru": "✅ Ваш отзыв сохранён! Спасибо!",
    },
    "nps_survey_prompt": {
        "uz": "🙏 <b>Fikringiz biz uchun muhim!</b>\n\n"
              "Mahsulotlarimiz sifati va Ketoshop xizmatidan do'stingizga tavsiya qilish "
              "ehtimolingizni 1 dan 10 gacha baholay olasizmi:",
        "ru": "🙏 <b>Ваше мнение важно для нас!</b>\n\n"
              "Оцените, пожалуйста, качество наших продуктов и то, насколько вы готовы "
              "порекомендовать Ketoshop друзьям, от 1 до 10:",
    },
    "nps_thanks_score": {
        "uz": "✅ Bahoyingiz (<b>{score}/10</b>) qabul qilindi, rahmat!\n\n"
              "Iltimos, nima sababdan aynan shu bahoni berganingizni ayta olasizmi? "
              "Bu xizmat sifatimizni yaxshilash uchun katta yordam beradi 😊",
        "ru": "✅ Ваша оценка (<b>{score}/10</b>) принята, спасибо!\n\n"
              "Можете рассказать, почему вы поставили именно такую оценку? "
              "Это очень поможет нам улучшить качество сервиса 😊",
    },
    "nps_thanks_reason": {
        "uz": "🙏 Rahmat! Fikringiz biz uchun juda qadrli.",
        "ru": "🙏 Спасибо! Ваше мнение очень ценно для нас.",
    },
    "review_already_exists": {
        "uz": "ℹ️ Siz bu mahsulotga allaqachon sharh yozgansiz",
        "ru": "ℹ️ Вы уже оставили отзыв на этот товар",
    },
    "review_not_purchased": {
        "uz": "❌ Sharh yozish uchun avval mahsulotni xarid qilishingiz kerak",
        "ru": "❌ Чтобы оставить отзыв, сначала купите товар",
    },
    "reviews_title": {
        "uz": "⭐ <b>Sharhlar:</b> {name}\n"
              "Reyting: {rating}/5 ({count} ta sharh)\n\n",
        "ru": "⭐ <b>Отзывы:</b> {name}\n"
              "Рейтинг: {rating}/5 ({count} отзывов)\n\n",
    },
    "review_item": {
        "uz": "{'⭐' * rating} — <b>{user}</b>\n{comment}\n{date}\n\n",
        "ru": "{'⭐' * rating} — <b>{user}</b>\n{comment}\n{date}\n\n",
    },
    "no_reviews": {
        "uz": "📝 Bu mahsulotga hali sharhlar yo'q",
        "ru": "📝 На этот товар пока нет отзывов",
    },
    "product_rating_line": {
        "uz": "⭐ Reyting: {rating}/5 ({count} ta sharh)",
        "ru": "⭐ Рейтинг: {rating}/5 ({count} отзывов)",
    },

    # ===== DELIVERY ZONES =====
    "btn_delivery": {"uz": "🚚 Yetkazib berish shartlari", "ru": "🚚 Условия доставки"},
    "delivery_terms": {
        "uz": (
            "🚚 <b>YETKAZIB BERISH SHARTLARI</b>\n\n"
            "📍 <b>Hudud:</b> Faqat O'zbekiston bo'ylab yetkazib beramiz.\n\n"
            "🛵 <b>Yetkazib berish usullari:</b>\n\n"
            "<b>Toshkent shahri:</b>\n"
            " • 🚚 Ketoshop kuryer (naqd yoki karta orqali), 1 kun ichida:\n"
            "{courier_fees}"
            "   🎁 <b>{free_from} so'mdan yuqori buyurtmaga — bepul</b>\n"
            " • 🚖 Yandex Taxi — zudlik bilan kerak bo'lganda;\n"
            "   yetkazish puli mijoz tomonidan to'lanadi\n\n"
            "<b>Viloyatlar (Toshkentdan tashqari):</b>\n"
            " • 📮 UzPost «Bir Qadam» (1 ish kuni) — birinchi kg <b>{first_kg} so'm</b>, har keyingi kg "
            "+{next_kg} so'm; Qoraqalpog'iston, Xorazm, Surxondaryoga posilka samolyotda boradi: birinchi kg "
            "<b>{first_far} so'm</b>, har keyingi kg +{next_far}. Aniq narx buyurtmada ko'rinadi, posilkani eng "
            "yaqin pochta bo'limidan olasiz\n"
            " • 📦 BTS Express (1–2 ish kuni) — narxi masofa va yuk og'irligiga qarab belgilanadi ❗️\n\n"
            "💳 <b>To'lov:</b>\n"
            " • Toshkent ichida — naqd yoki onlayn (kartaga)\n"
            " • Viloyatlarda — faqat onlayn (oldindan to'lov)\n\n"
            "⏰ Buyurtmalar har kuni 08:00–22:00 oralig'ida qabul qilinadi va o'sha kuni yoki ertasi kuni jo'natiladi.\n\n"
            "🛍 <b>Buyurtma yo'li:</b>\n"
            " 1. ✅ Admin buyurtmani tasdiqlaydi\n"
            " 2. 🚚 Mahsulot yo'lga chiqadi\n"
            " 3. 📦 Yetkazib berildi — sizdan baho va sharh kutamiz\n\n"
            "⚠️ Yetkazish muddati yo'l holati, ob-havo va kuryer xizmati ishiga qarab o'zgarishi mumkin.\n\n"
            "📞 Savol va muammolar uchun: @{support_username}"
        ),
        "ru": (
            "🚚 <b>УСЛОВИЯ ДОСТАВКИ</b>\n\n"
            "📍 <b>География:</b> Доставляем только по Узбекистану.\n\n"
            "🛵 <b>Способы доставки:</b>\n\n"
            "<b>Город Ташкент:</b>\n"
            " • 🚚 Курьер Ketoshop (наличные или карта), в течение 1 дня:\n"
            "{courier_fees}"
            "   🎁 При заказе <b>от {free_from} сум — бесплатно</b>\n"
            " • 🚖 Yandex Taxi — если нужно срочно;\n"
            "   стоимость доставки оплачивает покупатель\n\n"
            "<b>Регионы (вне Ташкента):</b>\n"
            " • 📮 UzPost «Bir Qadam» (1 рабочий день) — первый кг <b>{first_kg} сум</b>, каждый следующий "
            "+{next_kg} сум; в Каракалпакстан, Хорезм и Сурхандарью посылка летит самолётом: первый кг "
            "<b>{first_far} сум</b>, каждый следующий +{next_far}. Точная цена видна при заказе, посылку "
            "забираете в ближайшем почтовом отделении\n"
            " • 📦 BTS Express (1–2 рабочих дня) — стоимость зависит от расстояния и веса заказа ❗️\n\n"
            "💳 <b>Оплата:</b>\n"
            " • В пределах Ташкента — наличные или онлайн (на карту)\n"
            " • В регионы — только онлайн (предоплата)\n\n"
            "⏰ Заказы принимаются ежедневно с 08:00 до 22:00 и отправляются в тот же или на следующий день.\n\n"
            "🛍 <b>Путь заказа:</b>\n"
            " 1. ✅ Админ подтверждает заказ\n"
            " 2. 🚚 Товар отправляется\n"
            " 3. 📦 Доставлен — попросим оставить оценку и отзыв\n\n"
            "⚠️ Сроки доставки могут меняться в зависимости от дорожной обстановки, погоды и работы курьерских служб.\n\n"
            "📞 Вопросы и проблемы: @{support_username}"
        ),
    },
    "delivery_title": {
        "uz": "🚚 <b>Yetkazib berish zonalari:</b>\n\n",
        "ru": "🚚 <b>Зоны доставки:</b>\n\n",
    },
    "delivery_zone_item": {
        "uz": "📍 <b>{city}</b>\n"
              "   💰 {price} so'm | 🆓 {min_free} so'mdan bepul\n"
              "   📅 {days} kun\n\n",
        "ru": "📍 <b>{city}</b>\n"
              "   💰 {price} сум | 🆓 Бесплатно от {min_free} сум\n"
              "   📅 {days} дней\n\n",
    },
    "delivery_free_note": {
        "uz": "💡 Belgilangan summadan yuqori buyurtmalarda yetkazish bepul!",
        "ru": "💡 При заказе выше указанной суммы доставка бесплатная!",
    },
    "select_delivery_zone": {
        "uz": "📍 Yetkazib berish shahrini tanlang:",
        "ru": "📍 Выберите город доставки:",
    },
    "enter_city": {
        "uz": "🏙 Shahringizni kiriting:",
        "ru": "🏙 Введите ваш город:",
    },
    "delivery_added": {
        "uz": "🚚 Yetkazish: {city} — {price} so'm\n📅 Taxminiy: {days} kun",
        "ru": "🚚 Доставка: {city} — {price} сум\n📅 Примерно: {days} дней",
    },
    "delivery_free": {
        "uz": "🚚 Yetkazish: {city} — 🆓 Bepul!\n📅 Taxminiy: {days} kun",
        "ru": "🚚 Доставка: {city} — 🆓 Бесплатно!\n📅 Примерно: {days} дней",
    },
    "delivery_individual": {
        "uz": "🚚 Yetkazish: {city}\n💰 Yetkazish narxi sotuvchi bilan kelishiladi",
        "ru": "🚚 Доставка: {city}\n💰 Стоимость доставки согласовывается с продавцом",
    },

    # ===== ADMIN PANEL =====
    "admin_panel": {
        "uz": "👑 <b>Boshqaruv paneli</b>\n\n"
              "Mahsulotlar, buyurtmalar va sozlamalar — bir joyda.",
        "ru": "👑 <b>Панель управления</b>\n\n"
              "Товары, заказы и настройки — в одном месте.",
    },
    "btn_voice_order": {"uz": "🎤 Ovozli buyurtma / xarajat", "ru": "🎤 Голосовой заказ / расход"},
    "btn_admin": {"uz": "👑 Boshqaruv paneli", "ru": "👑 Панель управления"},
    "btn_admin_stats": {"uz": "📊 Statistika", "ru": "📊 Статистика"},
    "btn_admin_users": {"uz": "👥 Foydalanuvchilar", "ru": "👥 Пользователи"},
    "btn_admin_add_admin": {"uz": "➕ Yangi admin qo'shish", "ru": "➕ Добавить администратора"},
    "btn_admin_admin_list": {"uz": "👥 Adminlar ro'yxati", "ru": "👥 Список администраторов"},
    "btn_admin_targets": {"uz": "🎯 Maqsadlar", "ru": "🎯 Цели"},
    "btn_admin_orders": {"uz": "📦 Barcha buyurtmalar", "ru": "📦 Все заказы"},
    "btn_admin_products": {"uz": "🛒 Barcha mahsulotlar", "ru": "🛒 Все товары"},
    "btn_admin_delivery": {"uz": "🚚 Yetkazish zonalari", "ru": "🚚 Зоны доставки"},
    "btn_admin_broadcast": {"uz": "📢 Xabar yuborish", "ru": "📢 Рассылка"},
    "btn_admin_ban": {"uz": "🚫 Ban", "ru": "🚫 Бан"},
    "btn_admin_unban": {"uz": "✅ Unban", "ru": "✅ Разбан"},

    "admin_stats": {
        "uz": "📊 <b>Statistika — {period_label}</b>\n\n"
              "👥 Foydalanuvchilar: <b>{users}</b>\n"
              "📦 Mahsulotlar: <b>{products_in_stock}</b> sotuvda / {products_active} faol\n"
              "⭐ Sharhlar: <b>{reviews}</b>\n\n"
              "🛒 <b>Davrda yaratilgan buyurtmalar ({orders_total}):</b>\n"
              "⏳ Kutilmoqda: {orders_pending}\n"
              "✅ Tasdiqlangan: {orders_confirmed}\n"
              "📦 Ulardan yetkazilgan: {orders_delivered}\n"
              "❌ Bekor qilingan: {orders_cancelled}\n\n"
              "🧾 Yangi buyurtmalar: <b>{orders_sold} ta</b> · {booked_value} so'm\n"
              "🚚 Yetkazilgan savdo: <b>{delivered_orders} ta</b> · {revenue} so'm\n"
              "🏢 B2B tushum: <b>{b2b_revenue} so'm</b> ({b2b_orders} ta savdo)\n"
              "📊 O'rtacha yangi buyurtma: {aov} so'm\n\n"
              "🏆 <b>TOP sotilgan mahsulotlar:</b>\n{top_products}\n\n"
              "{top_viewed}\n\n"
              "{activity_block}",
        "ru": "📊 <b>Статистика — {period_label}</b>\n\n"
              "👥 Пользователи: <b>{users}</b>\n"
              "📦 Товары: <b>{products_in_stock}</b> в продаже / {products_active} активных\n"
              "⭐ Отзывы: <b>{reviews}</b>\n\n"
              "🛒 <b>Заказы, созданные за период ({orders_total}):</b>\n"
              "⏳ Ожидают: {orders_pending}\n"
              "✅ Подтверждено: {orders_confirmed}\n"
              "📦 Из них доставлены: {orders_delivered}\n"
              "❌ Отменено: {orders_cancelled}\n\n"
              "🧾 Новые заказы: <b>{orders_sold}</b> · {booked_value} сум\n"
              "🚚 Доставлено: <b>{delivered_orders}</b> · {revenue} сум\n"
              "🏢 B2B доход: <b>{b2b_revenue} сум</b> ({b2b_orders} продаж)\n"
              "📊 Средняя сумма нового заказа: {aov} сум\n\n"
              "🏆 <b>ТОП проданные товары:</b>\n{top_products}\n\n"
              "{top_viewed}\n\n"
              "{activity_block}",
    },
    "stats_activity_title": {"uz": "📈 <b>Faollik</b>", "ru": "📈 <b>Активность</b>"},
    "stats_active_users": {
        "uz": "👤 Faol foydalanuvchilar: <b>{n}</b>",
        "ru": "👤 Активных пользователей: <b>{n}</b>",
    },
    "stats_top_actions_title": {"uz": "🖱 TOP bosilgan bo'limlar:", "ru": "🖱 ТОП разделы по кликам:"},
    "stats_top_actions_item": {"uz": "{n}. {label} — {clicks}\n", "ru": "{n}. {label} — {clicks}\n"},
    "stats_top_actions_empty": {"uz": "— ma'lumot yo'q —", "ru": "— нет данных —"},
    "stats_period_today": {"uz": "Bugun", "ru": "Сегодня"},
    "stats_period_7d": {"uz": "7 kun", "ru": "7 дней"},
    "stats_period_30d": {"uz": "30 kun", "ru": "30 дней"},
    "stats_period_all": {"uz": "Hammasi", "ru": "Всё время"},
    "stats_top_empty": {
        "uz": "— (hozircha sotuv yo'q)",
        "ru": "— (пока нет продаж)",
    },
    "stats_top_item": {
        "uz": "{n}. {name} — {qty} × ({revenue} so'm)",
        "ru": "{n}. {name} — {qty} шт · {revenue} сум",
    },
    "stats_viewed_title": {"uz": "👁 <b>Eng ko'p ko'rilgan mahsulotlar:</b>", "ru": "👁 <b>Самые просматриваемые товары:</b>"},
    "stats_viewed_item": {
        "uz": "{n}. {name} — {views} marta ko'rilgan",
        "ru": "{n}. {name} — {views} просмотров",
    },
    "stats_viewed_empty": {
        "uz": "— (ko'rishlar hali yo'q)",
        "ru": "— (пока нет просмотров)",
    },
    "stats_new_suffix": {"uz": " (yangi: {new})", "ru": " (новых: {new})"},
    "stats_top_users_title": {
        "uz": "🌟 <b>Eng faol foydalanuvchilar (TOP 10):</b>",
        "ru": "🌟 <b>Самые активные пользователи (ТОП 10):</b>",
    },
    "stats_top_users_item": {
        "uz": "{n}. {name} — {clicks} amal | Qiziqishi: {product}\n",
        "ru": "{n}. {name} — {clicks} действий | Интерес: {product}\n",
    },
    "stats_top_users_no_product": {"uz": "—", "ru": "—"},
    "stats_top_users_empty": {"uz": "— ma'lumot yo'q —", "ru": "— нет данных —"},
    "admin_users_title": {
        "uz": "👥 <b>Foydalanuvchilar:</b> (Jami: {total})\n\n",
        "ru": "👥 <b>Пользователи:</b> (Всего: {total})\n\n",
    },
    "admin_user_item": {
        "uz": "👤 <b>{name}</b> (@{username})\n"
              "   ID: <code>{id}</code> | {role} | {user_lang}\n\n",
        "ru": "👤 <b>{name}</b> (@{username})\n"
              "   ID: <code>{id}</code> | {role} | {user_lang}\n\n",
    },
    "admin_not_authorized": {
        "uz": "🚫 Sizda admin huquqi yo'q",
        "ru": "🚫 У вас нет прав администратора",
    },
    "broadcast_enter_message": {
        "uz": "📢 Barcha foydalanuvchilarga yuboriladigan xabarni kiriting:",
        "ru": "📢 Введите сообщение для рассылки всем пользователям:",
    },
    "broadcast_confirm": {
        "uz": "📢 Bu xabar {count} ta foydalanuvchiga yuboriladi.\nTasdiqlaysizmi?",
        "ru": "📢 Это сообщение будет отправлено {count} пользователям.\nПодтвердить?",
    },
    "broadcast_progress": {
        "uz": "📤 Yuborilmoqda...\n\n✅ {sent} / {total}",
        "ru": "📤 Отправляется...\n\n✅ {sent} / {total}",
    },
    "broadcast_done_detailed": {
        "uz": "📢 <b>Tarqatish yakunlandi</b>\n\n✅ Yuborildi: <b>{sent}</b>\n🚫 Bloklagan: <b>{blocked}</b>\n❌ Xatolik: <b>{failed}</b>\n👥 Jami: {total}",
        "ru": "📢 <b>Рассылка завершена</b>\n\n✅ Отправлено: <b>{sent}</b>\n🚫 Заблокировано: <b>{blocked}</b>\n❌ Ошибок: <b>{failed}</b>\n👥 Всего: {total}",
    },
    "broadcast_done": {
        "uz": "✅ Xabar {sent}/{total} ta foydalanuvchiga yuborildi",
        "ru": "✅ Сообщение отправлено {sent}/{total} пользователям",
    },
    "admin_enter_user_id": {
        "uz": "Foydalanuvchi ID raqamini kiriting:",
        "ru": "Введите ID пользователя:",
    },
    "user_banned": {
        "uz": "🚫 Foydalanuvchi {user_id} bloklandi",
        "ru": "🚫 Пользователь {user_id} заблокирован",
    },
    "user_unbanned": {
        "uz": "✅ Foydalanuvchi {user_id} blokdan chiqarildi",
        "ru": "✅ Пользователь {user_id} разблокирован",
    },
    "you_are_banned": {
        "uz": "🚫 Siz bloklangansiz. Admin bilan bog'laning.",
        "ru": "🚫 Вы заблокированы. Свяжитесь с администратором.",
    },
    "add_admin_prompt": {
        "uz": "➕ Yangi admin yoki Call Centre operatori qo'shish uchun uning Telegram ID raqamini yuboring "
              "(rolni keyingi qadamda tanlaysiz):",
        "ru": "➕ Отправьте Telegram ID пользователя — роль (администратор или оператор Call Centre) "
              "выберете на следующем шаге:",
    },
    "add_admin_invalid": {
        "uz": "❌ Noto'g'ri ID. Faqat raqam yuboring (masalan: 123456789):",
        "ru": "❌ Неверный ID. Отправьте только число (например: 123456789):",
    },
    "add_admin_already": {
        "uz": "ℹ️ {user_id} allaqachon admin.",
        "ru": "ℹ️ {user_id} уже администратор.",
    },
    "add_admin_done": {
        "uz": "✅ {user_id} endi admin.",
        "ru": "✅ {user_id} теперь администратор.",
    },
    "you_are_now_admin": {
        "uz": "🎉 Sizga Ketoshop admin huquqi berildi! Admin panelga kirish uchun /start bosing.",
        "ru": "🎉 Вам предоставлены права администратора Ketoshop! Нажмите /start, чтобы открыть панель администратора.",
    },
    "admin_edit_zone_price": {
        "uz": "💰 Yangi yetkazish narxini kiriting (so'mda):",
        "ru": "💰 Введите новую стоимость доставки (в сумах):",
    },
    "zone_updated": {
        "uz": "✅ Yetkazish zonasi yangilandi",
        "ru": "✅ Зона доставки обновлена",
    },

    # ===== NEW ORDER NOTIFICATION (for seller) =====
    "order_history_first": {
        "uz": "🆕 <b>Yangi mijoz — 1-buyurtmasi</b>{cancelled}\n",
        "ru": "🆕 <b>Новый клиент — 1-й заказ</b>{cancelled}\n",
    },
    "order_history_repeat": {
        "uz": "🔁 <b>{nth}-buyurtmasi</b> (oldingi {delivered} tasi yetkazilgan){cancelled}\n",
        "ru": "🔁 <b>{nth}-й заказ</b> (доставлено ранее: {delivered}){cancelled}\n",
    },
    "order_history_cancelled": {
        "uz": " · ❌ {n} ta bekor qilingan",
        "ru": " · ❌ отменено: {n}",
    },
    "new_order_notification": {
        "uz": "🔔 <b>Yangi buyurtma #{order_id}</b>\n\n"
              "👤 {name}\n"
              "{history_block}"
              "📱 {phone}{secondary_block}\n"
              "💬 {contact}\n"
              "📍 {address}{note_block}\n"
              "🚚 Yetkazib berish: {delivery}\n"
              "{payment_block}\n\n"
              "🛒 <b>Mahsulotlar:</b>\n"
              "{items}\n"
              "{delivery_fee_block}"
              "💰 <b>Jami: {total} so'm</b>{saved_block}",
        "ru": "🔔 <b>Новый заказ #{order_id}</b>\n\n"
              "👤 {name}\n"
              "{history_block}"
              "📱 {phone}{secondary_block}\n"
              "💬 {contact}\n"
              "📍 {address}{note_block}\n"
              "🚚 Доставка: {delivery}\n"
              "{payment_block}\n\n"
              "🛒 <b>Товары:</b>\n"
              "{items}\n"
              "{delivery_fee_block}"
              "💰 <b>Итого: {total} сум</b>{saved_block}",
    },
    "pay_card_paid": {
        "uz": "💳 To'lov: Karta orqali — ✅ To'langan",
        "ru": "💳 Оплата: Картой — ✅ Оплачено",
    },
    "pay_cash_pending": {
        "uz": "💵 To'lov: Naqd — ⏳ Yetkazib berishda to'lanadi",
        "ru": "💵 Оплата: Наличные — ⏳ При доставке",
    },
    "pay_cash_paid": {
        "uz": "💵 To'lov: Naqd — ✅ To'langan",
        "ru": "💵 Оплата: Наличные — ✅ Оплачено",
    },
    "pay_card_unpaid": {
        "uz": "❗💳 To'lov: Karta — <b>TO'LANMAGAN</b> (chek kutilmoqda)",
        "ru": "❗💳 Оплата: Картой — <b>НЕ ОПЛАЧЕНО</b> (ждём чек)",
    },
    "pay_card_cheque": {
        "uz": "🧾 To'lov: Karta — chek keldi, ⚠️ <b>tekshiring</b> (hali tasdiqlanmagan)",
        "ru": "🧾 Оплата: Картой — чек получен, ⚠️ <b>проверьте</b> (ещё не подтверждено)",
    },
    "order_cheque_caption": {
        "uz": "🧾 #{order_id} buyurtma to'lov cheki",
        "ru": "🧾 Чек оплаты заказа #{order_id}",
    },
    "new_order_discount_total": {
        "uz": "\n💚 <b>Chegirma summasi: {amount} so'm</b>",
        "ru": "\n💚 <b>Сумма скидок: {amount} сум</b>",
    },
    "order_status_updated": {
        "uz": "📦 Buyurtma #{order_id} holati yangilandi: {status}",
        "ru": "📦 Статус заказа #{order_id} обновлён: {status}",
    },
    "buyer_order_confirmed": {
        "uz": "✅ <b>Buyurtmangiz tasdiqlandi!</b>\n\n"
              "🛍 Buyurtma №<b>{order_id}</b>\n"
              "📅 Tasdiqlangan vaqt: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Tez orada siz bilan bog'lanamiz va yetkazib berishga tayyorlaymiz.\n"
              "Bizni tanlaganingiz uchun rahmat! 🙏",
        "ru": "✅ <b>Ваш заказ подтверждён!</b>\n\n"
              "🛍 Заказ №<b>{order_id}</b>\n"
              "📅 Время подтверждения: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Скоро свяжемся с вами и подготовим заказ к доставке.\n"
              "Спасибо, что выбрали нас! 🙏",
    },
    "buyer_order_preparing": {
        "uz": "👨‍🍳 <b>Buyurtmangiz tayyorlanmoqda!</b>\n\n"
              "🛍 Buyurtma №<b>{order_id}</b>\n"
              "📅 Boshlangan vaqt: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Mahsulotlaringizni ehtiyotkorlik bilan yig'ib, qadoqlayapmiz.\n"
              "Tayyor bo'lishi bilan sizga darhol xabar beramiz 💚",
        "ru": "👨‍🍳 <b>Ваш заказ готовится!</b>\n\n"
              "🛍 Заказ №<b>{order_id}</b>\n"
              "📅 Время начала: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Бережно собираем и упаковываем ваши товары.\n"
              "Как только всё будет готово — сразу сообщим 💚",
    },
    "buyer_order_ready": {
        "uz": "📦 <b>Buyurtmangiz tayyor!</b>\n\n"
              "🛍 Buyurtma №<b>{order_id}</b>\n"
              "📅 Tayyor bo'lgan vaqt: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Buyurtmangiz qadoqlandi va kuryerga topshirilmoqda.\n"
              "Tez orada yo'lga chiqadi 🚚",
        "ru": "📦 <b>Ваш заказ готов!</b>\n\n"
              "🛍 Заказ №<b>{order_id}</b>\n"
              "📅 Время готовности: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Заказ упакован и передаётся курьеру.\n"
              "Совсем скоро он будет в пути 🚚",
    },
    "buyer_pickup_ready": {
        "uz": "🏪 <b>Buyurtmangizni olib ketish mumkin!</b>\n\nBuyurtma №<b>{order_id}</b>\n📍 {address}\n🗺 <a href=\"{map_url}\">Xaritada ochish</a>",
        "ru": "🏪 <b>Ваш заказ готов к самовывозу!</b>\n\nЗаказ №<b>{order_id}</b>\n📍 {address}\n🗺 <a href=\"{map_url}\">Открыть карту</a>",
    },
    "buyer_pickup_collected": {
        "uz": "✅ <b>Olib ketildi</b>\n\nBuyurtma №<b>{order_id}</b> do'kondan olib ketildi. Xaridingiz uchun rahmat!",
        "ru": "✅ <b>Заказ забран</b>\n\nЗаказ №<b>{order_id}</b> забрали из магазина. Спасибо за покупку!",
    },
    "buyer_order_shipped": {
        "uz": "🚚 <b>Buyurtmangiz yo'lda!</b>\n\n"
              "🛍 Buyurtma №<b>{order_id}</b>\n"
              "📅 Yo'lga chiqqan vaqt: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Kuryeringiz tez orada siz bilan bog'lanadi. 📞",
        "ru": "🚚 <b>Ваш заказ в пути!</b>\n\n"
              "🛍 Заказ №<b>{order_id}</b>\n"
              "📅 Время отправки: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Курьер скоро свяжется с вами. 📞",
    },
    "buyer_order_delivered": {
        "uz": "📦 <b>Buyurtmangiz yetkazildi!</b>\n\n"
              "🛍 Buyurtma №<b>{order_id}</b>\n"
              "📅 Yetkazilgan vaqt: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Xaridingiz uchun rahmat! ⭐\n"
              "Mahsulot haqida fikringizni qoldiring — bu boshqa mijozlarga yordam beradi.",
        "ru": "📦 <b>Ваш заказ доставлен!</b>\n\n"
              "🛍 Заказ №<b>{order_id}</b>\n"
              "📅 Время доставки: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Спасибо за покупку! ⭐\n"
              "Оставьте, пожалуйста, отзыв — это поможет другим покупателям.",
    },
    "buyer_second_order_review_ask": {
        "uz": "🎉 Bu bizdan <b>2-marta</b> xarid qilishingiz — bundan juda xursandmiz!\n\n"
              "Doimiy mijozlarimizning fikri biz uchun alohida qadrli. "
              "Mahsulot(lar) sizga yoqdimi? Bir necha so'z bilan fikringizni yozib qoldirsangiz, "
              "boshqa mijozlarga tanlov qilishda katta yordam bo'lardi 🙏",
        "ru": "🎉 Это уже <b>2-я</b> ваша покупка у нас — очень приятно!\n\n"
              "Мнение постоянных покупателей особенно ценно для нас. "
              "Понравился ли товар? Оставьте, пожалуйста, короткий отзыв — "
              "это очень поможет другим покупателям 🙏",
    },
    "buyer_order_cancelled": {
        "uz": "❌ <b>Buyurtmangiz bekor qilindi</b>\n\n"
              "🛍 Buyurtma №<b>{order_id}</b>\n"
              "📅 Bekor qilingan vaqt: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "Savollar bo'lsa, qo'llab-quvvatlash xizmatiga murojaat qiling.",
        "ru": "❌ <b>Ваш заказ отменён</b>\n\n"
              "🛍 Заказ №<b>{order_id}</b>\n"
              "📅 Время отмены: <b>{when}</b>\n\n"
              "{timeline}\n\n"
              "По вопросам обратитесь в поддержку.",
    },
    # Compact lifecycle block included with each status notification
    "buyer_timeline_created":   {"uz": "📅 Buyurtma berildi: {date}", "ru": "📅 Заказ оформлен: {date}"},
    "buyer_timeline_confirmed": {"uz": "✅ Tasdiqlandi: {date}",      "ru": "✅ Подтверждён: {date}"},
    "buyer_timeline_preparing": {"uz": "👨‍🍳 Tayyorlanmoqda: {date}",  "ru": "👨‍🍳 Готовится: {date}"},
    "buyer_timeline_ready":     {"uz": "✨ Tayyor bo'ldi: {date}",    "ru": "✨ Готов: {date}"},
    "buyer_timeline_shipped":   {"uz": "🚚 Yo'lda: {date}",           "ru": "🚚 В пути: {date}"},
    "buyer_timeline_delivered": {"uz": "📦 Yetkazildi: {date}",       "ru": "📦 Доставлен: {date}"},

    # ===== BEPUL XARID — REFERAL (referral_program.py) =====
    "btn_free_buy": {"uz": "🎁 Bepul xarid qilish", "ru": "🎁 Бесплатные покупки"},
    "btn_free_buy_share": {"uz": "📤 Do'stlarga ulashish", "ru": "📤 Поделиться с друзьями"},
    "free_buy_screen": {
        "uz": "🎁 <b>Bepul xarid qilish</b>\n\n"
              "Do'stlaringizni Ketoshopga taklif qiling!\n\n"
              "Siz taklif qilgan har bir inson <b>birinchi marta</b> xarid qilganda, "
              "o'sha xariddan <b>{percent}%</b> sizning hamyoningizga Keto tanga bo'lib tushadi.\n"
              "💡 1 Keto tanga = 1 so'm. Masalan, 10 000 Keto = 10 000 so'm.\n\n"
              "🛒 Yig'ilgan tangalar bilan Ketoshopdan xarid qilasiz.\n\n"
              "🔗 Sizning havolangiz:\n{link}\n\n"
              "👥 Taklif qilganlaringiz: <b>{invited}</b> ta (xarid qilgan: {bought} ta)\n"
              "💰 Referaldan ishlaganingiz: <b>{earned} Keto</b>\n"
              "💳 Keto balansingiz: <b>{balance} Keto</b>",
        "ru": "🎁 <b>Бесплатные покупки</b>\n\n"
              "Приглашайте друзей в Ketoshop!\n\n"
              "Когда приглашённый вами человек совершит <b>первую</b> покупку, "
              "<b>{percent}%</b> от неё поступит в ваш кошелёк монетами Keto.\n"
              "💡 1 монета Keto = 1 сум. Например, 10 000 Keto = 10 000 сум.\n\n"
              "🛒 Накопленными монетами можно оплачивать покупки в Ketoshop.\n\n"
              "🔗 Ваша ссылка:\n{link}\n\n"
              "👥 Приглашено: <b>{invited}</b> (совершили покупку: {bought})\n"
              "💰 Заработано на рефералах: <b>{earned} Keto</b>\n"
              "💳 Ваш баланс Keto: <b>{balance} Keto</b>",
    },
    "free_buy_share_text": {
        "uz": "🌿 Ketoshop — keto va dietik mahsulotlar bir joyda! "
              "Mening havolam orqali qo'shiling va sovg'a sifatida Keto tanga oling 🎁",
        "ru": "🌿 Ketoshop — кето и диетические продукты в одном месте! "
              "Присоединяйтесь по моей ссылке и получите монеты Keto в подарок 🎁",
    },
    "referral_cashback_earned": {
        "uz": "🎉 <b>Taklif qilgan do'stingiz xarid qildi!</b>\n\n"
              "👤 {name} birinchi xaridini amalga oshirdi.\n"
              "💰 Sizga <b>+{amount} Keto</b> ({percent}% keshbek) tushdi.\n"
              "💳 Balansingiz: <b>{balance} Keto</b>\n\n"
              "Yana do'stlaringizni taklif qiling va bepul xarid qiling! 🛒",
        "ru": "🎉 <b>Приглашённый вами друг совершил покупку!</b>\n\n"
              "👤 {name} оформил(а) первую покупку.\n"
              "💰 Вам начислено <b>+{amount} Keto</b> ({percent}% кешбэк).\n"
              "💳 Ваш баланс: <b>{balance} Keto</b>\n\n"
              "Приглашайте ещё друзей и покупайте бесплатно! 🛒",
    },
}


# Category keys mapping
CATEGORIES = [
    "keto_flour", "coconut", "pp_flour", "supplements",
    "oils", "vinegar", "seeds", "sweeteners",
    "salt", "fish", "pastes", "sourdough", "ready_made",
    "diet_rice", "honey",
]

UNITS = ["kg", "piece", "liter", "bundle", "jar"]

# 1-indexed (index 0 unused) so callers can index directly with datetime.month.
MONTH_NAMES = {
    "uz": ["", "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
           "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"],
    "ru": ["", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
           "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"],
}


def get_month_name(month: int, lang: str) -> str:
    names = MONTH_NAMES.get(lang, MONTH_NAMES["uz"])
    return names[month] if 1 <= month <= 12 else str(month)


def get_text(key: str, lang: str, **kwargs) -> str:
    """Get localized text with optional formatting.

    Languages:
      - "uz"     — Latin Uzbek (canonical source)
      - "uz_cyr" — Cyrillic Uzbek; falls back to auto-transliterating "uz"
                   when an explicit Cyrillic value isn't supplied
      - "ru"     — Russian
    """
    entries = TEXTS.get(key, {})
    if lang == "uz_cyr":
        text = entries.get("uz_cyr")
        if text is None:
            # Auto-derive from the Latin source. Lazy import keeps the module
            # graph clean (translit only runs when this branch is taken).
            from translit import lat_to_cyr
            uz_lat = entries.get("uz") or entries.get("ru") or f"[{key}]"
            text = lat_to_cyr(uz_lat)
    else:
        text = entries.get(lang, entries.get("uz", f"[{key}]"))
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError):
            pass
    return text


def get_category_name(cat_key: str, lang: str) -> str:
    """Get localized category name"""
    return get_text(f"cat_{cat_key}", lang)


def register_category(key: str, name_uz: str, name_ru: str | None = None) -> None:
    """Make a DB-added category (see database.categories) resolvable by
    get_category_name/CATEGORIES exactly like the original hardcoded ones,
    without changing how any of the many call sites use those two names.
    Called once per category at startup (database.sync_categories) and again
    immediately whenever an admin creates a new one — no restart needed."""
    TEXTS[f"cat_{key}"] = {"uz": name_uz, "ru": name_ru or name_uz}
    if key not in CATEGORIES:
        CATEGORIES.append(key)


def reorder_categories(ordered_keys: list[str]) -> None:
    """Rebuilds CATEGORIES' order in place — same list object every other
    module already holds a reference to via `from locales import
    CATEGORIES`, so a slice-assignment (not a rebind) is required for the
    new order to actually show up everywhere."""
    known = set(CATEGORIES)
    CATEGORIES[:] = [k for k in ordered_keys if k in known] + [k for k in CATEGORIES if k not in ordered_keys]


def keep_only_categories(active_keys: list[str]) -> None:
    """Faqat bazadagi faol bo'limlar qoladi (yashirilgan/o'chirilgani —
    boshlang'ich ro'yxatdagisi ham — bot va sayt tugmalaridan chiqadi).
    Tartib — active_keys tartibi. Nomlar TEXTS da qoladi: eski buyurtma
    yoki xabar o'sha bo'limni nomi bilan ko'rsata oladi."""
    CATEGORIES[:] = list(dict.fromkeys(active_keys))


def unregister_category(key: str) -> None:
    if key in CATEGORIES:
        CATEGORIES.remove(key)


def get_unit_name(unit_key: str, lang: str) -> str:
    """Get localized unit name"""
    return get_text(f"unit_{unit_key}", lang)


def get_display_unit(unit_key: str, lang: str) -> str:
    """Customer-facing unit. Weight-priced products (kg/g) are shown as
    pre-packaged pieces ('dona' / 'шт') so buyers pick a count, not weight."""
    if unit_key in ("kg", "g"):
        return get_text("unit_piece", lang)
    return get_unit_name(unit_key, lang)


def get_item_unit(item: dict, lang: str) -> str:
    """Unit label for one cart/order line.

    Retail weight-priced goods are sold as packages, which is why
    get_display_unit rewrites their kg/g to "dona". A wholesale line is the
    exception the owner asked for on 2026-09-02: its quantity IS a weight
    (0.5 means half a kilo), so it has to keep the real unit or the packing
    slip ends up saying "0.5 dona". Lines mark themselves with `bulk`."""
    unit = item.get("unit") or ""
    if item.get("bulk"):
        return get_unit_name(unit, lang)
    return get_display_unit(unit, lang)


# Units a retail pack is weighed or poured in: «Pista mag'zi 500gr» is kept
# with unit "kg", «Lasos tushonkasi 700ml» with "liter", yet both are sold by
# the piece. Owner, 2026-10-28, about an order card that read «Pista mag'zi
# 500gr × 1 kg» for one 500 g pack: "nega bazi mahsulotlar kg da berilyapti".
_PACK_UNITS = ("kg", "g", "liter", "l", "ml")


def line_unit(item: dict, lang: str) -> str:
    """The unit to print after an order line's quantity, or "" when the
    quantity is simply a count of packs («Pista mag'zi 500gr × 1»).

    A real weight keeps its unit: a wholesale line (`bulk`) and any
    fractional quantity — «Zig'ir uni × 0.5 kg» is half a kilo, not half a
    pack. Units that are not a weight or volume (bog'lam, banka) are named."""
    unit = str(item.get("unit") or "")
    if not unit or unit in ("dona", "piece"):
        return ""
    try:
        whole = float(item.get("quantity") or 0).is_integer()
    except (TypeError, ValueError):
        whole = True
    if item.get("bulk") or not whole:
        return get_unit_name(unit, lang) if unit in UNITS or unit == "g" else unit
    if unit in _PACK_UNITS:
        return ""
    return get_unit_name(unit, lang) if unit in UNITS else unit


def get_order_status(status: str, lang: str) -> str:
    """Get localized order status"""
    return get_text(f"order_status_{status}", lang)


def get_delivery_method_name(method: str | None, lang: str) -> str:
    """Get localized delivery method label, or em-dash if missing/unknown."""
    if not method:
        return "—"
    return get_text(f"btn_delivery_{method}", lang)


def localize_product_text(text_uz: str | None, text_ru: str | None, lang: str) -> str:
    """Pick the right rendering of a seller-supplied string (product name,
    description, etc.) for the given UI language.

    - "ru"     → prefer the Russian translation if present
    - "uz_cyr" → auto-transliterate the Latin Uzbek source to Cyrillic
    - "uz"     → transliterate Cyrillic seller input back to Latin so a
                 Latin reader doesn't end up with a Cyrillic description
                 just because the seller typed it that way

    Empty fields collapse to ''. Both transliteration directions are
    idempotent on already-correct input (Latin chars aren't in the Cyrillic
    map, and vice-versa).
    """
    if lang == "ru" and text_ru:
        return text_ru
    base = text_uz or ""
    if not base:
        return base
    if lang == "uz_cyr":
        from translit import lat_to_cyr
        return lat_to_cyr(base)
    if lang == "uz":
        from translit import cyr_to_lat
        return cyr_to_lat(base)
    return base
