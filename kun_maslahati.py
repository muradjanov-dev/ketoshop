"""💡 Kun maslahati — do'kondagi mahsulotlar bo'yicha (egasi, 2026-12-04: "kun
maslahati tibbiyotdan maslahatlar berishni boshlasak degandim, bizda bor
mahsulotlardan kelib chiqib, ularni tarixi va organizmga foydalari va yuzaga
kelgan stereotiplar").

Har biri: tarixi, organizmga foydasi, stereotip va haqiqat, qanday ishlatiladi.
Faktlar umumiy ma'lum ma'lumotlar; davolash va'dasi yo'q — oxirida shifokor
haqida eslatma. Matn o'zbek lotinida; bot har mijozga o'z tilida yuboradi
(broadcast.localized_tip: kirill — transliteratsiya, rus — tarjima).

broadcast.py avval shu ro'yxatni yuboradi (o'z navbati app_settings'da), tugagach
eski eslatmalar (broadcast_tips.TIPS) qolgan joyidan davom etadi.
"""
from __future__ import annotations

DOCTOR = "ℹ️ Bu umumiy ma'lumot, davolash emas. Sog'lig'ingizda muammo bo'lsa, avval shifokor bilan maslahatlashing."

# (mahsulot, tarixi, foydasi, stereotip, haqiqat, qanday ishlatiladi)
ITEMS = [
    ("Bodom uni",
     "Bodom insoniyat eng qadimdan yetishtirgan yong'oqlardan biri: O'rta Osiyo va Old Osiyoda ming yillar oldin ham ekilgan. "
     "Uni esa — po'sti olingan bodomni mayda tuyib olinadi.",
     "Tarkibida o'simlik oqsili, tola, magniy va E vitamini bor. Uglevodi bug'doy unidan ancha kam, shuning uchun keto va "
     "past uglevodli pishiriqlarda asosiy un.",
     "«Yong'oq semirtiradi»",
     "Bodom kaloriyali, lekin me'yorida iste'mol qilinsa, uzoq vaqt to'q tutadi va ortiqcha ovqatlanishni kamaytiradi. "
     "Gap — miqdorda.",
     "Kek, pechenye, quymoq va nonlarda. Bug'doy uniga qaraganda tezroq qizaradi — pechni biroz pastroq haroratga qo'ying."),
    ("Eritritol",
     "Eritritolni 1848-yilda shotlandiyalik kimyogar Jon Stenhaus topgan. Tabiatda nok, uzum, qovun va achitilgan "
     "mahsulotlarda oz miqdorda uchraydi; bugun esa achitish (fermentatsiya) yo'li bilan olinadi.",
     "Shakardan taxminan 70% shirin, kaloriyasi deyarli yo'q va qondagi qand darajasini ko'tarmaydi. Tishga zarar bermaydi.",
     "«Shakar o'rnini bosuvchilarning hammasi — kimyo»",
     "Eritritol achitish orqali olinadigan, tabiatda ham uchraydigan modda. Lekin har qanday shirinlik kabi — me'yorida: "
     "juda ko'p yeyilsa, qorinda dam bo'lishi mumkin.",
     "Choy, qahva, pishiriq va desertlarda shakar o'rniga. Shakarga nisbatan biroz ko'proq solinadi."),
    ("Steviya",
     "Paragvay va Braziliyadagi guarani xalqi steviya bargini asrlar davomida «shirin o't» deb choy va dorivor ichimliklarga "
     "solgan. Dunyoga XX asrda tarqalgan.",
     "Shirinligi bargdagi steviol glikozidlaridan; kaloriyasi yo'q va qondagi qandni ko'tarmaydi.",
     "«Steviya doim achchiq ta'm beradi»",
     "Achchiqlik odatda ortiqcha solinganda seziladi. Juda oz miqdor yetadi — ozdan boshlab, ta'mga qarab qo'shing.",
     "Choy, qahva, kompot va pishiriqlarda. Qadoqdagi nisbatga qarang — oddiy shakardan ancha kam ketadi."),
    ("Psillium",
     "Psillium — Plantago ovata (bargizub turi) urug'ining po'sti. Hindistonda «isabgol» nomi bilan asrlar davomida "
     "ovqat hazmi uchun ishlatilgan.",
     "Asosan eriydigan tola: suvni shimib, ichakda yumshoq massa hosil qiladi, to'qlik hissini uzaytiradi.",
     "«Psillium — faqat dori»",
     "Bu tolaga boy oziq-ovqat. Glyutensiz va keto pishiriqlarda xamirni bog'lab, nonga elastiklik beradi.",
     "Nonga 1–2 osh qoshiq qo'shiladi. Ichilganda — albatta ko'proq suv bilan."),
    ("Chia urug'i",
     "Chia — Markaziy Amerikadan; asteklar va mayyalar uni makkajo'xori va loviya bilan birga asosiy oziq sifatida yetishtirgan.",
     "Tolaga va o'simlik omega-3 (ALK) yog' kislotasiga boy. Suvda bo'kib, ichimlik va pudinglarni quyuqlashtiradi.",
     "«Chiani quruq holda yeyish kerak»",
     "Yaxshisi — oldindan suv, sut yoki qatiqda 15–20 daqiqa ivitib qo'yish. Quruq urug' tomoq va qorinda suv shimib oladi.",
     "Pudding, smuzi, qatiq va pishiriqlarda. 1 osh qoshiqqa taxminan 6 osh qoshiq suyuqlik."),
    ("Zig'ir urug'i",
     "Zig'ir — insoniyat eng qadim yetishtirgan o'simliklardan biri: Qadimgi Misrda undan ham ovqat, ham mato (zig'ir tolasi) olingan.",
     "Tola, o'simlik omega-3 si va lignanlar bor.",
     "«Butun urug' yesam yetarli»",
     "Butun urug' ko'pincha hazm bo'lmasdan chiqib ketadi. Foydasini olish uchun maydalangan urug' yoki zig'ir unini ishlating.",
     "Bo'tqa, salat, non va pishiriqlarga. Maydalanganini salqin joyda, yopiq idishda saqlang."),
    ("Kokos uni",
     "Kokos uni — kokos yong'og'idan sut va yog'i olingandan keyin qolgan qismni quritib, tuyib olinadi. Janubi-Sharqiy "
     "Osiyo oshxonasida keng tarqalgan.",
     "Tolaga juda boy va glyutensiz; sof uglevodi kam.",
     "«Bodom uni o'rniga 1:1 solsa bo'ladi»",
     "Kokos uni suyuqlikni juda ko'p shimadi: odatda bodom unining 1/4 qismi yetadi, tuxum va suyuqlik esa ko'proq kerak.",
     "Quymoq, kek va pechenyelarda, ko'pincha bodom uni bilan aralashtirib."),
    ("GHEE (eritilgan sariyog')",
     "Ghee — Hindistonda ming yillar avval paydo bo'lgan: sariyog'ni sekin qaynatib, sut qoldiqlari ajratib olinadi.",
     "Laktoza va kazeini juda kam, shuning uchun ko'pchilikka yengil. Yuqori haroratga chidamli — qovurganda tez kuymaydi.",
     "«Har qanday yog' — zararli»",
     "Organizmga yog' kerak; muhimi — sifati va miqdori. Ghee'ni ham me'yorida ishlating.",
     "Qovurish, palov, bo'tqa va pishiriqlarda sariyog' o'rniga."),
    ("Himolay tuzi",
     "«Himolay tuzi» aslida Pokistonning Panjob viloyatidagi Kxevra koni va uning atrofidan olinadi. Pushti rangi — temir oksididan.",
     "Bu ham tuz (asosan natriy xlorid); unga mineral moddalar oz miqdorda aralashgan.",
     "«Himolay tuzini ko'p yesa ham bo'ladi, u foydali»",
     "Har qanday tuz kabi me'yorida. Unda yod odatda bo'lmaydi — yodlangan tuzni butunlay tashlab yubormang.",
     "Salat, go'sht va sabzavotlarga. Yirik kristallisi — tuz tegirmonida."),
    ("Kunjut",
     "Kunjut — eng qadimgi moyli ekinlardan; Hind vodiysida 4–5 ming yil oldin yetishtirilgan. «Sim-sim, ochil!» iborasi ham shundan.",
     "Tarkibida kalsiy, magniy, temir va foydali yog'lar bor.",
     "«Oq va qora kunjut — bir xil»",
     "Qora kunjut odatda po'sti bilan bo'ladi — ta'mi kuchliroq, tolasi ko'proq; oq kunjut yumshoqroq.",
     "Salat, non, pechenye va sousllarda. Quruq tovada ozgina qovursangiz, xushbo'y bo'ladi."),
    ("Qora shokolad va kakao",
     "Kakaoni mayyalar va asteklar ichimlik qilib ichishgan, kakao loviyasi esa pul o'rnida ham yurgan.",
     "Kakaoda flavanollar va magniy bor. Kakaosi ko'p (70% va undan yuqori) shokoladda shakar kamroq.",
     "«Shokolad — har doim zararli»",
     "Gap tarkibida: shakarsiz yoki kakaosi yuqori shokolad me'yorida yeyilsa, shirinlikka bo'lgan ishtiyoqni ham qondiradi.",
     "Desert, ichimlik va pishiriqlarda; bir necha bo'lak yetarli."),
    ("Grechka (yashil va oddiy)",
     "Grechka Xitoy va Himolay etaklaridan tarqalgan. Yashil grechka — qovurilmagan, oddiy jigarrangi — qovurilgan.",
     "Glyutensiz, tola, oqsil va magniyga boy.",
     "«Grechka — bug'doyning bir turi»",
     "Yo'q, grechka boshoqli don emas, otquloqdoshlar oilasiga mansub. Shuning uchun glyutensiz.",
     "Bo'tqa, garnir, quymoq; grechka uni — glyutensiz pishiriqlarda."),
    ("No'xat uni",
     "No'xatni Yaqin Sharqda 7 ming yildan ko'proq vaqtdan beri yetishtirishadi; hind va O'rta Yer dengizi oshxonasida asosiy mahsulot.",
     "O'simlik oqsili va tolaga boy, glyutensiz.",
     "«No'xat uni ketoga mos»",
     "No'xat unida uglevod bodom unidan ancha ko'p: u keto uchun emas, PP (to'g'ri ovqatlanish) va glyutensiz taomlar uchun.",
     "Quymoq, kotlet, xamir va sousni quyuqlashtirishda."),
    ("Zaytun yog'i",
     "Zaytun daraxtini O'rta Yer dengizi bo'yida 6 ming yildan beri o'stirishadi; qadimda yog'i hatto chiroqlarda yoqilgan.",
     "Asosan bir to'yinmagan yog' kislotalari; extra virgin navida polifenollar ham bor.",
     "«Zaytun yog'ida qovurib bo'lmaydi»",
     "Qovurish uchun maxsus (rafinadlangan yoki «qovurish uchun» yozilgan) zaytun yog'i bor; extra virgin — salat va yengil pishirishga.",
     "Salat, sabzavot, go'sht; qovurishga — qadoqda «qovurish uchun» yozilganini oling."),
    ("Alluloza",
     "Alluloza — «noyob shakar»: anjir, mayiz va bug'doyda juda oz miqdorda tabiiy uchraydi; bugun fermentlar yordamida olinadi.",
     "Shakardan taxminan 70% shirin, kaloriyasi juda kam va qondagi qandni ko'tarmaydi.",
     "«Shakarsiz pishiriq qizarmaydi»",
     "Alluloza shakar kabi karamellashib, pishiriqqa chiroyli rang beradi — shuning uchun desertlarda yaxshi.",
     "Pishiriq, desert, karamel va ichimliklarda. Pechni biroz pastroq haroratga qo'ying — tez qizaradi."),
    ("Kepak",
     "Kepak — donning tashqi qobig'i. Uzoq vaqt un tortishdagi «chiqindi» hisoblangan, keyin tolaning manbai sifatida qadrlana boshlagan.",
     "Erimaydigan tolaga juda boy: ovqat hazmi va to'qlik hissiga yordam beradi.",
     "«Kepak — faqat chorva uchun»",
     "Kepak odam uchun ham qimmatli tola manbai; faqat ozdan boshlash va yetarlicha suv ichish kerak.",
     "Bo'tqa, qatiq, non va kotletlarga 1–2 osh qoshiq."),
    ("Javdar uni",
     "Javdar Shimoliy va Sharqiy Yevropada sovuqqa chidamli don sifatida mashhur; qora non asosan undan.",
     "Tolaga boy, oq bug'doy unidan to'yimliroq.",
     "«Javdar noni glyutensiz»",
     "Yo'q, javdarda ham glyuten bor. Glyutenga sezgir bo'lsangiz, grechka, guruch yoki bodom unini tanlang.",
     "Non, kulcha va xamirturushli pishiriqlarda."),
    ("Ksantan kamedi",
     "Ksantan 1960-yillarda AQShda topilgan: shakarni maxsus bakteriyalar bilan achitib olinadi.",
     "Juda oz miqdori xamirni bog'laydi va sousni quyuqlashtiradi; glyutensiz pishiriqda glyutenning vazifasini bajaradi.",
     "«Bu — xavfli kimyoviy qo'shimcha»",
     "Ksantan oziq-ovqatda ruxsat etilgan (E415) va juda oz ishlatiladi: 1 stakan unga choy qoshiqning bir qismi.",
     "Glyutensiz non, pishiriq, sous va kremlarda — juda oz miqdorda."),
    ("Pista",
     "Pista Eron va O'rta Osiyoda qadimdan o'sadi; Sharq dasturxonining hurmatli mehmoni.",
     "Oqsil, tola, kaliy va B6 vitamini bor.",
     "«Tuzlangan pista ham xuddi shunday foydali»",
     "Ko'p tuzlangan pistada natriy ko'p. Tuzsiz yoki kam tuzlisini tanlang.",
     "Gazak, salat, desert; pista mag'zi — pishiriq va kremlarda."),
]


def _render(item: tuple) -> str:
    name, history, benefit, myth, truth, how = item
    return (f"💡 **Kun maslahati: {name}**\n\n"
            f"📜 **Tarixi.** {history}\n\n"
            f"💪 **Organizmga foydasi.** {benefit}\n\n"
            f"🤔 **Stereotip:** {myth}\n"
            f"✅ **Aslida:** {truth}\n\n"
            f"🍽 **Qanday ishlatiladi:** {how}\n\n"
            f"{DOCTOR}")


TIPS = [_render(i) for i in ITEMS]
