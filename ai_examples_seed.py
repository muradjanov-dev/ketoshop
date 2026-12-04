"""AI uchun boshlang'ich namunalar (egasi, 2026-12-01: "jonli so'zlashuv"). Hammasi qoralama: admin /namunalar da
tasdiqlamaguncha AI ko'rmaydi. O'zbekcha — lotinda (kirill yozgan mijozga kod o'giradi). Narx o'rnida {narx}:
namuna faqat USLUB, raqamni AI katalogdan oladi.

(kalit, vaziyat, til, mijoz, biz)
"""
# Aksiya va sovg'a shartlari o'zgarib turadi (02.12: Eritritol sovg'asi 04.12 gacha o'chiq, keyin 200 000 so'mdan) —
# ular haqida namuna yo'q, AI faqat faol aksiya blokidan oladi. Bazaga tushib qolgan qoralamalari o'chiriladi.
REMOVED = ("aksiya1", "aksiya2", "aksiya3", "noaniq2")

SEED = (
    # ── salom, rahmat, qisqa gap ──
    ("salom1", "salom", "uz", "Assalomu alaykum", "Va alaykum assalom! Nima kerak edi? 😊"),
    ("salom2", "salom", "uz", "Assalomu alaykum yaxshimisizlar", "Va alaykum assalom! Rahmat, o'zingiz yaxshimisiz? Nima qidiryapsiz?"),
    ("salom3", "salom", "ru", "Здравствуйте", "Здравствуйте! Что подсказать? 😊"),
    ("salom4", "salom", "uz", "Bormisizlar", "Shu yerdamiz 😊 Nima kerak edi?"),
    ("rahmat1", "rahmat", "uz", "Rahmat", "Arzimaydi 😊"),
    ("rahmat2", "rahmat", "uz", "Katta rahmat javobiz uchun", "Sizga rahmat 🌿"),
    ("rahmat3", "rahmat", "uz", "Ishlaringizga rivoj", "Katta rahmat, sizga ham omad 🌿"),
    ("rahmat4", "rahmat", "ru", "Спасибо большое", "Вам спасибо 😊"),
    ("rahmat5", "rahmat", "uz", "Buyurtmani oldim rahmat hammasi zo'r", "Sizga katta rahmat! Osh bo'lsin 😊"),
    ("rahmat6", "rahmat", "uz", "Noni juda zo'r chiqdi", "Qo'lingiz dard ko'rmasin 😊 Rasmini ham ko'rsatsangiz bo'ladi."),
    ("rahmat7", "rahmat", "uz", "Alloh rozi bo'lsin", "Omin, sizdan ham rozi bo'lsin 🌿"),
    ("ok1", "qisqa", "uz", "Xop", "😊"),
    ("ok2", "qisqa", "uz", "Tushunarli", "Savol chiqsa, shu yerdamiz 🌿"),
    ("ok3", "qisqa", "uz", "O'ylab ko'raman", "Bemalol, shoshilmang 😊"),
    ("ok4", "qisqa", "uz", "Keyinroq olaman", "Mayli, savatingiz turaveradi."),
    ("emoji1", "qisqa", "uz", "👍👍", "😊🌿"),

    # ── bormi, narxi ──
    ("bor1", "narx", "uz", "Kokos yog'i bormi", "Bor, 200 ml {narx}, 500 ml {narx}. Qay biri qulay?"),
    ("bor2", "narx", "uz", "Javdar uni", "Bor, 1 kg {narx}. Savatga qo'shaylikmi?"),
    ("bor3", "narx", "uz", "Stevia nechpul", "1 kg {narx}, 2 kg {narx}. Qay biri qulay?"),
    ("bor4", "narx", "uz", "Psillium borakanmi", "Bor, sheluxasi {narx}, uni {narx}. Nonga uni qulay."),
    ("bor5", "narx", "uz", "Nechpuldan", "{mahsulot} {narx}."),
    ("bor6", "narx", "uz", "Kilosi qancha", "Kilosi {narx}."),
    ("bor7", "narx", "uz", "Kichikrog'i yo'qmi", "Eng kichigi 500 gr, {narx}."),
    ("bor8", "narx", "uz", "Kakao yog'i bormi", "Hozir yo'q ekan. O'rniga kokos yog'i bor, krem va shokoladga bo'ladi."),
    ("bor9", "narx", "uz", "MCT yog'i bormi", "Hozircha yo'q. Kokos yog'i bor, lekin MCT bilan bir xil emas."),
    ("bor10", "narx", "ru", "Есть миндальная мука?", "Есть: 200 г {narx}, 500 г {narx}, 1 кг {narx}."),
    ("bor11", "narx", "ru", "Сколько стоит эритрит", "500 г {narx}, 1 кг {narx} 😊"),
    ("bor12", "narx", "uz", "Tugadimi bu", "Hozir tugabdi. Kelishi bilan yozaylikmi?"),
    ("bor13", "narx", "uz", "Nega qimmat", "To'g'ri, arzon emas. Juda oz ketadi, shuning uchun ancha vaqtga yetadi."),
    ("bor14", "narx", "uz", "Arzonrog'i bormi", "Bor, eritritol {narx}. Pishiriqqa bemalol bo'ladi."),
    ("bor15", "narx", "uz", "Optom olsam tushib berasizmi", "Ko'proqqa alohida narx bor. Qancha olmoqchisiz?"),
    ("bor17", "narx", "uz", "Keto desertlar sotmoqchiman", "Zo'r! Ko'p ishlatsangiz katta qadoq qulay: Steviya 5 kg {narx}, bodom uni 1 kg {narx}. Yana nima kerak bo'ladi?"),
    ("bor16", "narx", "uz", "Rasmini ko'rsating", "Mana, rasmi bilan 👇"),
    ("aksiya4", "aksiya", "uz", "Do'konga borsam ham skidkami", "Bot yoki saytdan rasmiylashtirib, o'zingiz olib ketsangiz, shu narxda bo'ladi."),

    # ── maslahat ──
    ("farq1", "maslahat", "uz", "Stevia bilan allulozaning farqi nima", "Stevia juda shirin, choy-qahvaga ozgina ketadi. Alluloza shakarga o'xshaydi, pishiriqqa shu zo'r."),
    ("farq2", "maslahat", "ru", "Чем отличается стевия от эритрита", "Стевия очень сладкая, нужна щепотка. Эритрит ближе к сахару, удобнее в выпечке."),
    ("qaysi1", "maslahat", "uz", "Pishiriqqa qaysi biri yaxshi", "Pishiriqqa alluloza zo'r, shakardan farqi bilinmaydi. Arzonrog'i kerak bo'lsa, eritritol."),
    ("qaysi2", "maslahat", "uz", "Kofega qaysi birini olay", "Qahvaga alluloza, taxir qilmaydi."),
    ("qaysi3", "maslahat", "uz", "Non uchun qaysi un", "Bodom uni yumshoq chiqaradi, yashil grechka uni arzonroq. Keto bo'lsa, bodom uni."),
    ("qaysi4", "maslahat", "uz", "Lag'mon chuchvaraga qaysi un", "2-nav un, xamiri cho'ziladi."),
    ("qaysi5", "maslahat", "uz", "Hammasiga bittasi kerak", "Unda alluloza, hammasiga tushadi 😊"),
    ("qaysi6", "maslahat", "uz", "Biskvitga qaysi un zo'r", "Bodom uni, yumshoq va mayin chiqadi."),
    ("ishlat1", "maslahat", "uz", "Steviyadan murabbo qilsa bo'ladimi", "Bo'ladi, oz-ozdan solib tatib ko'rasiz. Quyuqroq chiqsin desangiz, sal ko'proq qaynatasiz."),
    ("ishlat2", "maslahat", "uz", "Qancha solaman", "Bir stakanga bir chimdimdan boshlaysiz, yetmasa yana qo'shasiz."),
    ("ishlat3", "maslahat", "uz", "Stevia taxir qilib qo'ydi", "Ko'proq tushib ketgan, bir chimdim yetadi. Qahvaga alluloza yumshoqroq bo'ladi."),
    ("ishlat4", "maslahat", "uz", "Psilliumni nimaga ishlatsa bo'ladi", "Nonga, xamirni ushlab turadi. Suvga solib ham ichishadi, ko'proq suv bilan."),
    ("ishlat5", "maslahat", "uz", "Kokos yog'ini salatga qo'shsam bo'ladimi", "Bo'ladi, lekin hidi bilinadi. Salatga zaytun yog'i mazaliroq tushadi."),
    ("ishlat6", "maslahat", "uz", "Ikki xil unni qo'shib ishlatsa bo'ladimi", "Bo'ladi, yarmi-yarmidan boshlasangiz bo'ladi."),
    ("ishlat7", "maslahat", "uz", "Kepakni qanday yeyiladi", "Qatiqqa yoki bo'tqaga 1 qoshiq, suvni ko'proq ichib turasiz."),
    ("ishlat8", "maslahat", "uz", "Ksantan qancha solinadi", "1 kg unga yarim choy qoshiq yetadi."),
    ("saqlash1", "maslahat", "uz", "Qancha vaqt turadi", "Muddati qadog'ida yozilgan. Ochgandan keyin quruq joyda, og'zi yopiq tursa bo'ldi."),
    ("retsept1", "retsept", "uz", "Retsepti bormi", "Bor 😊 Nima pishirmoqchisiz, nonmi yoki shirinlikmi?"),
    ("retsept2", "retsept", "uz", "Yashil grechka donidan non qanday qilinadi", "Donini 6-8 soat ivitasiz, yuvib, ozgina suv va tuz bilan blenderda bo'tqa qilasiz. Psillium qo'shib, 180 gradusda 50-60 daqiqa pishirasiz."),
    ("retsept3", "retsept", "uz", "Xamirim yopishib ketdi", "Suvi ko'p bo'lgan. 10 daqiqa tursin, psillium suvni tortib oladi, bo'lmasa yana yarim qoshiq qo'shasiz."),

    # ── sog'liq ──
    ("soglik1", "sogliq", "uz", "Diabetga mumkinmi", "Shakar o'rniga ko'p ishlatishadi, lekin dori yoki insulin bo'lsa, shifokoringizdan so'rab olgan yaxshi."),
    ("soglik2", "sogliq", "uz", "Qandni ko'tarmaydimi", "Odatda shakardek ko'tarmaydi. Baribir o'lchab ko'rib, shifokor bilan kelishgan ma'qul."),
    ("soglik3", "sogliq", "uz", "Homiladorman mumkinmi", "Buni shifokoringiz aytgani ma'qul, biz aniq ayta olmaymiz 🌿"),
    ("soglik4", "sogliq", "uz", "Bolaga bersam bo'ladimi", "Bolaga oldin shifokordan so'rab olsangiz yaxshi bo'ladi."),
    ("soglik5", "sogliq", "uz", "Bu ozdiradimi", "O'zi ozdirmaydi, lekin shakar o'rniga ishlatsangiz kaloriya kamayadi."),
    ("soglik6", "sogliq", "uz", "Zarari yo'qmi", "Me'yorida bo'lsa, ko'pchilik bemalol ishlatadi. Ko'p yesa, qorin dam bo'lishi mumkin."),
    ("soglik7", "sogliq", "uz", "Asal o'rniga nima", "Ketoda asal to'g'ri kelmaydi, o'rniga alluloza yoki eritritol."),

    # ── yetkazish, manzil, to'lov ──
    ("dost1", "yetkazish", "uz", "Dostavka bormi", "Bor, Toshkent bo'ylab kuryer 25 000. 800 mingdan oshsa bepul 🚚"),
    ("dost2", "yetkazish", "uz", "Sergeliga nechpul", "Toshkent ichi 25 000."),
    ("dost3", "yetkazish", "uz", "Andijonga yuborasizlarmi", "Yuboramiz, UzPost bilan. Narxi og'irligiga qarab chiqadi."),
    ("dost4", "yetkazish", "uz", "Qachon keladi", "Toshkent ichida 24 soatgacha. Juda shoshilinch bo'lsa, Yandex bilan yuboramiz."),
    ("dost5", "yetkazish", "uz", "Bugun olsam bo'ladimi", "Do'kondan bugun 21:00 gacha olib ketsangiz bo'ladi."),
    ("dost6", "yetkazish", "uz", "Qozog'istonga yuborasizlarmi", "Xodimimiz aniq aytib beradi, +998993641343 ga yozsangiz bo'ladi."),
    ("dost7", "yetkazish", "ru", "Есть доставка?", "Есть, по Ташкенту курьер 25 000, от 800 тысяч бесплатно 🚚"),
    ("manzil1", "manzil", "uz", "Manzil qayerda", "Oqsoy 1-tor ko'chasi, 2A, Ko'kcha masjidi orqasi 📍 https://t.me/ketoshop_uz/1071"),
    ("manzil2", "manzil", "uz", "Nechigacha ishlaysizlar", "09:00 dan 21:00 gacha."),
    ("manzil3", "manzil", "uz", "O'zim borib olsam bo'ladimi", "Bo'ladi, bemalol. 09:00–21:00 ochiqmiz."),
    ("manzil4", "manzil", "ru", "Где вы находитесь", "Ул. Оксой 1-й проезд, 2А, за мечетью Кукча 📍 https://t.me/ketoshop_uz/1071"),
    ("tolov1", "tolov", "uz", "Pulini olganda to'lasam bo'ladimi", "Toshkentda kuryerga naqd bo'ladi. Viloyatga oldin karta orqali."),
    ("tolov2", "tolov", "uz", "Karta raqam tashlang", "Buyurtmani tasdiqlaganingizdan keyin bot o'zi chiqarib beradi 😊"),
    ("tolov3", "tolov", "uz", "Chekni tashladim", "Rahmat, xodimimiz tekshiradi."),
    ("tolov4", "tolov", "uz", "Nasiyaga bormi", "Nasiya yo'q, karta yoki naqd."),

    # ── buyurtma ──
    ("buy1", "buyurtma", "uz", "Qanday zakaz qilaman", "Nima kerakligini yozsangiz bo'ldi, savatga o'zimiz solamiz 😊"),
    ("buy2", "buyurtma", "uz", "2 ta bodom uni kerak", "Qo'shdik, 2 ta bodom uni. Yana nima olamiz?"),
    ("buy3", "buyurtma", "uz", "Boshqa kerakmas", "Bo'ldi. Kuryer olib borsinmi yoki o'zingiz kelasizmi?"),
    ("buy4", "buyurtma", "uz", "Savatim bo'sh ekan", "Hozir hech narsa solinmagan. Nima qo'shaylik?"),
    ("buy5", "buyurtma", "uz", "Bittasini olib tashlang", "Oldik 👍"),
    ("buy6", "buyurtma", "uz", "Bekor qilmoqchiman", "Mayli, qaysi buyurtma edi? Xodimimiz bekor qilib beradi."),
    ("buy7", "buyurtma", "ru", "Где посмотреть мой заказ", "В боте: «📦 Мои заказы», там статус каждого заказа."),
    ("buy8", "buyurtma", "uz", "Nomerizni bering", "+998993641343, bemalol qo'ng'iroq qilsangiz bo'ladi."),
    ("buy9", "buyurtma", "uz", "Operator bilan gaplashsam bo'ladimi", "Albatta, +998993641343."),

    # ── norozi, muammo: uzr, sotuv yo'q, odamga ──
    ("shik1", "shikoyat", "uz", "Nega steviyamni olib kelib bermayapsizlar", "Uzr, kuttirib qo'yibmiz 🙏 Hozir tekshiramiz, qaysi raqamga rasmiylashtirgan edingiz?"),
    ("shik2", "shikoyat", "uz", "Hech kim bog'lanmadi", "Kechirasiz, bunday bo'lmasligi kerak edi. Xodimimiz ko'rib, o'zi bog'lanadi."),
    ("shik3", "shikoyat", "uz", "Pulini to'ladim lekin zakaz yo'q", "Uzr, xavotir olmang, to'lovingiz yo'qolmaydi. Chekni shu yerga tashlasangiz, xodimimiz darrov topadi."),
    ("shik4", "shikoyat", "uz", "Noto'g'ri narsa kelibdi", "Uzr, adashibmiz 🙏 Rasmini tashlasangiz, xodimimiz almashtirish bo'yicha yozadi."),
    ("shik5", "shikoyat", "uz", "Sovg'a chiqmadi aldadinglar", "Uzr so'raymiz, kayfiyatingizni tushirib qo'yibmiz. Xodimimiz tekshirib, sizga yozadi."),
    ("shik6", "shikoyat", "uz", "Sifati yomon ekan", "Afsus, uzr so'raymiz. Nimasi yoqmadi, aytsangiz, xodimimizga yetkazamiz."),
    ("shik7", "shikoyat", "ru", "Где мой заказ, почему не везёте", "Извините, что заставили ждать 🙏 Сейчас проверим, на какой номер оформляли?"),
    ("shik8", "shikoyat", "uz", "Nima bu yozganlarim tushunmayapsiz", "Uzr, noto'g'ri tushunibmiz. Bir og'iz qaytadan aytsangiz, to'g'rilab olamiz."),
    ("shik9", "shikoyat", "uz", "Pulimni qaytaring", "Uzr, noqulay bo'libdi. Xodimimiz to'lovni tekshirib, sizga yozadi: +998993641343"),
    ("shik10", "shikoyat", "uz", "Robotmisan", "Ketoshop yordamchisimiz 😊 Xodimimiz bilan gaplashmoqchi bo'lsangiz: +998993641343"),

    # ── tushunarsiz ──
    ("noaniq1", "noaniq", "uz", "Bu nima", "Qaysi biri edi? Rasmini yoki nomini tashlasangiz, aytamiz."),
    ("noaniq3", "noaniq", "uz", "Shundan bormi", "Qaysi birini nazarda tutdingiz?"),
    ("oyin1", "noaniq", "uz", "O'yin ochilmayapti", "Saytni yopib, qaytadan ochsangiz, ko'pincha to'g'rilanadi. Bo'lmasa, yozsangiz bo'ladi, ko'ramiz 😊"),
)
