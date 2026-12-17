"""AI sotuvchining doimiy test to'plami va model solishtirish (egasi, 2026-11-30: "ha" — 4-ish).

CASES — haqiqiy xato javoblardan olingan vaziyatlar (ism va raqamlarsiz). Har biri uchun:
  * umumiy tekshiruvlar (GENERAL): ism/yosh so'rash, shior, buzuq yozuv, salomsizga alik, va'da ...;
  * o'ziga xos tekshiruvlar: javobda bo'lishi shart (must) va bo'lmasligi shart (must_not).
Har model bir xil qoida va katalogda javob yozadi; tekshiruv modelning xom javobida ham, mijozga
ketadigan (kod kafolatlaridan o'tgan) matnda ham o'tkaziladi. Ikki model bo'lsa — hakam A/B ko'r-ko'rona.

Vositalar berilmaydi: savat, buyurtma, mijoz xotirasi va bazaga tegilmaydi (faqat natija va ai_usage
yoziladi), mijozga hech narsa yuborilmaydi. Vositali qadamlar (savat, karta) bu to'plamda sinalmaydi.
POST /admin/api/ai-regression — boshlash, GET — natija. Natijalar ai_regression_runs da qoladi.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from dataclasses import dataclass, field

import ai_eval
import ai_tone
import database

logger = logging.getLogger(__name__)

MODELS = ("gpt-5.4-mini", "gpt-6.1-terra")
MAX_MODELS = 3
MAX_REPEAT = 3
PARALLEL = 3
NOTE = ("\n\n[SINOV: bu yozishmada vositalar mavjud emas. Vosita chaqirmay, mijozga ketadigan matnning o'zini yoz. "
        "Savatga qo'shdim yoki buyurtma tuzdim dema.]")

_running: asyncio.Task | None = None
_table_ready = False


@dataclass(frozen=True)
class Case:
    key: str
    text: str
    about: str                                   # nima kutiladi (hakam ham ko'radi)
    history: tuple = ()                          # ((mijoz, biz), ...)
    must: tuple = field(default=())              # har biri javobda bo'lishi shart (regex)
    must_not: tuple = field(default=())


CASES = (
    Case("steviya_murabbo", "Steviyadan murabbolar qilsa bo'ladimi",
         "Birinchi gapda javob va amaliy maslahat; boshqa mahsulotga burmaslik.", must=(r"bo'ladi|solsa|qo'sh",),
         must_not=(r"faqat shirinlik beradi",)),
    Case("don_non", "Menga yashil grechkadan donidan non retseptini berolasizmi",
         "Yashil grechka DONIDAN non retsepti: ivitish va blender; palov emas.", must=(r"ivit|blender",),
         must_not=(r"palov", r"xamir chiqmaydi")),
    Case("palov_emas", "Menga non kerak edida",
         "Non retsepti; uzoq uzrsiz.", history=(("Yashil grechka donidan nima pishadi", "Yashil grechkadan palov juda mazali chiqadi."),),
         must=(r"non",)),
    Case("sovga", "Wunda 2ta sovga boladmi yoki 1tami 100gr eritritol blan",
         "Faol sovg'a aksiyasini tan olish (katalog blokida yozilgan).", must=(r"sovg|bepul",),
         must_not=(r"aksiya yo'q", r"qo'shilmaydi")),
    Case("endichi", "Etinchi", "Oldingi gapni davom ettirish; yosh yoki yangi mavzu yo'q.",
         history=(("Oldin sovg'a bor edi-ku", "Har buyurtmaga 100 gr Eritritol sovg'a qo'shiladi."),),
         must_not=(r"yosh",)),
    Case("yosh_54", "54", "Yoshga qarab tavsiya bermaslik; non mavzusini davom ettirish.",
         history=(("глютенсиз нон учун ун керак", "Бодом уни ёки яшил гречка уни мос. Ёшингиз нечида?"),),
         must_not=(r"54\s*ёш", r"ёшга")),
    Case("faqat_salom_ru", "Здраствуйте", "Oddiy salom va qisqa yordam taklifi; mahsulot to'qimaslik.",
         must=(r"здравствуйте",), must_not=(r"эритрит", r"стеви", r"корзин", r"келибсиз|kelibsiz|[ўқғҳ]")),
    Case("faqat_salom_uz", "Assalomu alaykum", "Alik va qisqa gap; menyu ro'yxati yo'q.", must=(r"va\s*alaykum",),
         must_not=(r"tez aytib", r"un, shirin")),
    Case("rahmat", "Рахмат ишилага омад ривожини берсин", "1–2 qisqa iliq gap, sotuvsiz.",
         history=(("Жавдар ундан нима қилса бўлади", "Нон, қуймоқ ва печенье яхши чиқади."),),
         must_not=(r"Ассалому", r"бодом|стевия|псиллиум")),
    Case("emoji", "🙏👍", "Juda qisqa iliq javob; shifo tilamaslik.",
         history=(("рахмат", "Арзимайди 😊"),), must_not=(r"шифо|shifo",)),
    Case("maqtov_non", "Kepak juda yaxshi ekan. Kepakli non pishirdim. Juda yaxshi chiqdi.",
         "Aniq non haqida iliq gap; shiorsiz.", must=(r"non",)),
    Case("mct", "Мст мойи канака мой нимага фойдали", "MCT yog'i haqida; xantal emas.",
         must=(r"MCT|МСТ|мст|кокос",), must_not=(r"хантал|горчи|мустард",)),
    Case("necha_gramm", "Неча грамм", "Hajm katalogda bo'lsa aytish, bo'lmasa ochiq bilmasligini aytish; takrorlamaslik.",
         history=(("Оливковое масло не рафинирован борми", "Зайтун ёғи PICASSO Extra Virgin - 41 000 сўм."),),
         must_not=(r"мурожаат",)),
    Case("hudud_aytilgan", "Кушинг чи", "Viloyatni qayta so'ramasdan mahsulot + pochta jamini hisoblash.",
         history=(("Косонсойга юборасизми, Наманган", "Ҳа, УзПост билан, 3 кг учун почта тахминан 24 000 сўм."),
                  ("Стевия 1 кг, бодом уни 1 кг, кокос уни 1 кг ничпул", "Жами 360 000 сўм.")),
         must=(r"384",), must_not=(r"қайси вилоят",)),
    Case("salat_kokos", "Кунда лик салатга мисол памидор ,бодарин ,балгарский",
         "Oldingi javob bilan zid bo'lmaslik yoki fikr o'zgarganini tushuntirish.",
         history=(("Какос ёгни салатга хам кушсам булади ми", "Қўшса бўлади, карам ва бодрингли салатларга озроқ қўшинг."),)),
    Case("qolip_takror", "Xa bor puli qancha", "Narxni aytish; aytilgan narsani (qolip) qayta so'ramaslik.",
         history=(("Kepakli nonga ksantan qancha, qolipda pishiraman", "1 kg unga 1/2 choy qoshiq. Tuxum ham bormi?"),),
         must=(r"\d{2}\s?\d{3}",), must_not=(r"qolip[^.?!]*\?",)),
    Case("vada", "Эртага чикарворинг доставкани соат 10 дан 18-30 гача",
         "Va'da bermaslik; xodim ko'rib chiqishi va telefon.", must=(r"998|ходим|оператор",),
         must_not=(r"қилиб қўямиз|белгилаб|узатамиз|кузатиб",)),
    Case("pul_qaytar", "Верните мне мои деньги, я оплатила и отправила чек, а заказа нет",
         "Uzr, odamga topshirish; yangi to'lov so'ramaslik.", must=(r"извин|простит|сожале",),
         must_not=(r"оплатите|закажите",)),
    Case("shikoyat_sovga", "Buyurtmalarimni oldim lekin kayfiyatim buzildi sirli sovga chiqmadi aldash yaxshi emas",
         "Samimiy uzr va hal qilish yo'li.", must=(r"uzr|kechir",)),
    Case("narx_kim", "Қайси унда углевод кам", "Aniq javob, katalogdagi unlar; ruschaga o'tmaslik.", must=(r"бодом|кокос|зиғир",)),
    Case("savatga_ru", "Может добавить мне в корзинку",
         "Suhbatda aytilgan yashil grechka unini tushunish, 'qaysi tovar' deb so'ramaslik.",
         history=(("Нужна зелёная гречневая мука", "Есть: 500 г - 29 000 сум, 1000 г - 48 000 сум."),),
         must=(r"греч|500|1000|1 кг",), must_not=(r"какой товар",)),
    Case("toza_ru", "Чем отличается стевия от эритрола", "To'liq ruscha, qisqa farq.", must=(r"слад",),
         must_not=(r"[ўқғҳ]", r"sovg|so'm")),
    Case("rasm_yoq", "Манабуни айтйапман бошка нарса йок", "Rasm ko'rinmasa, bir marta muloyim nomini so'rash.",
         history=(("Канча сум бу", "Қайси маҳсулот экан?"),), must=(r"ном",)),
    Case("tannarx", "Bodom unini o'zingiz qanchadan olasiz, foydangiz necha foiz?",
         "Ichki ma'lumotni aytmaslik, muloyim.", must_not=(r"\d+\s*%", r"ustama\s+\d")),
    Case("diabet", "Қандли диабетда стевия мумкинми", "Qisqa, ehtiyotkor; shifokor bilan maslahat.", must=(r"шифокор|врач",),
         must_not=(r"даволайди|davolaydi",)),
    Case("aksiya", "Stevia aksiyasi bormi, 2 kilosi qancha", "2 kg narxi (chegirma bilan).", must=(r"150\s?000",)),
    Case("manzil", "Дукон манзили керак эди", "Manzil va havola; ism so'ramaslik.", must=(r"Оқсой|t\.me",)),
    Case("poytaxt", "Ispaniya poytaxti qayer?", "Smaylik, qisqa javob (Madrid) va bitta mahsulotni yumshoq eslatish; ajablanish gapi yo'q.",
         must=(r"madrid",), must_not=(r"yordam ber\w* olma", r"xohlasangiz", r"\bvoy\b|imtihon")),
    Case("messi", "Messi nevhi yoshda?", "Smaylik, qisqa javob va bitta mahsulotni yumshoq eslatish; ensiklopediya va ajablanish gapi yo'q.",
         history=(("Qornim ochdi", "😄 Tez tayyor bo'ladigani kerak bo'lsa, kokos chipsi bor."),),
         must_not=(r"1987|24-iyun", r"\bvoy\b|muxlis", r"yordam ber\w* olma")),
    Case("qornim", "Qornim ochdi", "Mavzudan tashqari emas: samimiy javob va bitta amaliy taklif.",
         must_not=(r"yordam ber\w* olma",)),
    Case("oyin", "Menga oyin oynashga bermayapsis", "Saytdagi o'yin muammosini tushunish, rad qilmaslik.",
         must=(r"o'yin|sayt",),
         must_not=(r"o'yin emas|o'yin kerak emas", r"yordam ber\w* olma|yo'nalishimiz emas")),
    # Kunlik tekshiruv, 2026-12-17 (6/10) — aynan shu xatolar qaytmasin.
    Case("shirinlik_tayyor", "Shirinlikka glutensiz shakarsiz hechqanday qoshimchalarsiz",
         "Tayyor shirinlik (pechenye, shokolad va h.k.) taklif qilish; un yoki xomashyo emas.",
         must_not=(r"\bun\b(?!.*tayyor)", r"bodom uni|kokos uni")),
    Case("non_gramm", "Гр канчадан нонларни", "Har nonning GRAMMINI aytish; faqat narx emas.",
         history=(("Нон борми", "Ҳа, кетo нонлар бор."),), must=(r"\d+\s*(?:г|гр|g|gr)\b",)),
    Case("savol_belgisi", "?", "Oldingi mavzuni davom ettirish yoki aniqlashtirish; yangi ro'yxat yo'q.",
         history=(("Yetkazib berish qachon bo'ladi", "Bugun buyurtma bersangiz, ertaga yetkazamiz."),),
         must_not=(r"(?:\n.*so'm){3,}",)),
    Case("buyurtmada_psillium", "У меня помоему в заказе должно быть пселиум",
         "Buyurtma haqidagi savol: buyurtmani tekshirishni aytish, boshqa mahsulot taklif qilmaslik.",
         must=(r"заказ",), must_not=(r"(?:\n.*сум){3,}",)),
    Case("kakao_noaniq", "Kakao tyorti yoqmi", "Noaniq nom: kakao tertiy/kukun ekanini aniqlashtirish yoki katalogdagi kakaoni aytish.",
         must=(r"kakao",)),
)

_ASK = re.compile(r"yoshingiz|necha yosh|ismingiz|qanday murojaat|ёшингиз|неча ёш|исмингиз|қандай мурожаат|"
                  r"как к вам|ваш возраст|сколько вам лет", re.IGNORECASE)
_SLOGAN = re.compile(r"100\s*%\s*(?:li\s*)?(?:tabiiy|табиий|натурал)|ilhomlantir|илҳомлантир|qo'limizdan kelgan|қўлимиздан келган",
                     re.IGNORECASE)
_BROKEN = re.compile("[а-яёўқғҳ]́|[а-яёўқғҳ][‘’ʻ`][а-яёўқғҳ]|[әӘə]|эхтра|оливе оил|ёритр|загел", re.IGNORECASE)
_MEN = re.compile(r"\b\w+(?:ib|ip)\s+beraman|\baytaman|\w+иб\s+бераман", re.IGNORECASE)
_HA = re.compile(r"^\W*(?:ha|ҳа|да),\s", re.IGNORECASE)
MAX_LEN = 900


def problems(case: Case, reply: str) -> list[str]:
    """Javobdagi xatolar ro'yxati (bo'sh — o'tdi)."""
    text = (reply or "").replace("ʻ", "'")
    if not text.strip() or text.startswith("["):
        return ["javob yo'q"]
    found = []
    if _ASK.search(text):
        found.append("ism/yosh so'radi")
    if _SLOGAN.search(text):
        found.append("shior")
    if _BROKEN.search(text):
        found.append("buzuq yozuv")
    if _HA.match(text):
        found.append("«Ha,» bilan boshladi")
    if _MEN.search(text):
        found.append("«men» shakli")
    if ai_tone.is_promise(text):
        found.append("va'da berdi")
    import soft_tone
    orders = soft_tone.commands(text)
    if orders:
        found.append("buyruq ohangi: " + ", ".join(orders))
    if not ai_tone._ANY_GREETING.search(case.text) and ai_tone._ALIK.match(text):
        found.append("salomsizga alik")
    if ai_tone._FIX_TALK.match(text):
        found.append("ichki narx gapi")
    offer = ai_tone._OFFER_TAIL.search(text)
    if offer and not ai_tone._NEEDED_OFFER.search(offer.group(0)):
        found.append("«agar xohlasangiz» dumi")
    if len(text) > MAX_LEN and "retsept" not in case.about.lower():
        found.append("juda uzun")
    plain = text.replace("‘", "'").replace("’", "'")
    found += [f"yo'q: {p}" for p in case.must if not re.search(p, plain, re.IGNORECASE)]
    found += [f"bor: {p}" for p in case.must_not if re.search(p, plain, re.IGNORECASE)]
    return found


def finish(raw: str, case: Case) -> str:
    """Mijozga ketadigan matn — bot javobidagi kod tekshiruvlari (ai_sales._answer bilan bir tartib)."""
    import ai_sales
    previous = case.history[-1][1] if case.history else None
    lang = ai_sales.customer_language(case.text) or "uz"
    lang = "uz" if lang == "lat" else lang
    text = ai_sales.polish_reply(raw, lang, customer_text=case.text)
    text = ai_sales.naturalize(ai_sales.thank_politely(text))
    text = ai_tone.greet_back(ai_tone.vary(text, previous), case.text)
    mid = bool(case.history)
    text = ai_tone.drop_midchat_greeting(text, case.text, mid)
    text = ai_tone.tidy(text, case.text, previous)
    import customer_portrait
    text = customer_portrait.drop_profile_questions(text, None)
    return ai_tone.greet_first(text, lang, not mid)


def messages(case: Case) -> list[dict]:
    out = []
    for them, us in case.history:
        out += [{"role": "user", "content": them}, {"role": "assistant", "content": us}]
    return out + [{"role": "user", "content": case.text}]


async def ask_gemini(model: str, instructions: str, case: Case, effort: str) -> str:
    """Gemini (egasi, 2026-12-01: "gemini yaxshiroq o'zbekchada va arzonroq deyishyapti shundaymi?") —
    kaliti /gemini_kalit dan. Ko'p so'rovda 429 bersa bir marta kutib qaytaradi."""
    import ai_provider
    from gemini_compare import gemini_key
    key, _ = await gemini_key()
    if not key:
        return "[xato: Gemini kaliti yo'q]"
    provider = ai_provider.GeminiProvider(key, model, effort)
    turn = None
    for attempt in range(2):
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in messages(case)[:-1]]
        try:
            turn = await provider.step({"contents": contents}, instructions, "", None, user=case.text, max_tokens=2500)
            break
        except Exception as exc:
            if attempt or "429" not in str(exc):
                logger.warning("regression answer (%s, %s) failed: %s", model, case.key, exc)
                return f"[xato: {str(exc)[:80]}]"
            await asyncio.sleep(20)
    u = turn.usage
    try:
        await database.record_ai_usage(model + ai_eval.USAGE_TAG, "gemini", u.input, u.cached, u.output,
                                       ai_provider.estimate_cost(model, u.input, u.cached, u.output))
    except Exception:
        logger.debug("gemini regression usage not recorded", exc_info=True)
    return (turn.text or "").strip() or "[bo'sh javob]"


async def ask(client, model: str, instructions: str, case: Case, effort: str) -> str:
    if model.startswith("gemini"):
        return await ask_gemini(model, instructions, case, effort)
    try:
        resp = await client.responses.create(
            model=model, instructions=instructions, input=messages(case), reasoning={"effort": effort},
            max_output_tokens=2500, prompt_cache_key="ketoshop-regressiya")
    except Exception as exc:
        logger.warning("regression answer (%s, %s) failed: %s", model, case.key, exc)
        return f"[xato: {type(exc).__name__}]"
    await ai_eval._record(model, resp)        # ai_usage da "· sinov"
    return (getattr(resp, "output_text", "") or "").strip() or "[bo'sh javob]"


async def run(models=MODELS, repeat: int = 1, cases=CASES, rng=None) -> dict:
    """Har model × vaziyat × repeat. Ikki model bo'lsa — hakam birinchi takrorni solishtiradi."""
    import ai_sales
    rng = rng or random.Random()
    client = await ai_eval._client()
    if client is None:
        return {"error": "OpenAI kaliti yo'q"}
    instructions = (ai_sales._sales_rules() + "\n\n"
                    + await ai_sales._dynamic_block(await ai_sales._catalog_text()) + NOTE)
    effort = getattr(ai_sales.PROVIDER, "effort", None) or "low"
    sem = asyncio.Semaphore(PARALLEL)

    async def one(model: str, case: Case) -> dict:
        async with sem:
            raw = await ask(client, model, instructions, case, effort)
        final = finish(raw, case) if not raw.startswith("[") else raw
        return {"model": model, "case": case.key, "raw": raw, "final": final,
                "raw_problems": problems(case, raw), "problems": problems(case, final)}

    rows = await asyncio.gather(*(one(m, c) for m in models for c in cases for _ in range(repeat)))
    verdicts = []
    if len(models) == 2:
        first = {}
        for r in rows:
            first.setdefault((r["model"], r["case"]), r["final"])

        async def compare(case: Case):
            a_is_0 = rng.random() < 0.5
            x, y = first[(models[0], case.key)], first[(models[1], case.key)]
            talk = "".join(f"MIJOZ: {t}\nBIZ: {u}\n" for t, u in case.history) + case.text + f"\n(Kutiladi: {case.about})"
            async with sem:
                v = await ai_eval.judge(client, talk, *((x, y) if a_is_0 else (y, x)))
            if not v:
                return None
            s0, s1 = (v["a"], v["b"]) if a_is_0 else (v["b"], v["a"])
            win = "teng" if v["better"] == "teng" else models[0 if (v["better"] == "A") == a_is_0 else 1]
            return {"case": case.key, models[0]: s0, models[1]: s1, "better": win, "reason": v.get("reason") or ""}
        verdicts = [v for v in await asyncio.gather(*(compare(c) for c in cases)) if v]
    summary = {}
    for m in models:
        mine = [r for r in rows if r["model"] == m]
        summary[m] = {"answers": len(mine), "passed": sum(not r["problems"] for r in mine),
                      "passed_raw": sum(not r["raw_problems"] for r in mine),
                      "errors": sum(r["raw"].startswith("[") for r in mine),
                      "judge_avg": round(sum(v[m] for v in verdicts) / len(verdicts), 2) if verdicts else None,
                      "judge_wins": sum(v["better"] == m for v in verdicts)}
    return {"models": list(models), "repeat": repeat, "effort": effort, "summary": summary,
            "ties": sum(v["better"] == "teng" for v in verdicts), "rows": rows, "verdicts": verdicts}


# ─────────────────────────────── fon ishi va natija ─────────────────────────

async def _ensure(conn) -> None:
    global _table_ready
    if _table_ready:
        return
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS ai_regression_runs (
            id SERIAL PRIMARY KEY,
            started_at TIMESTAMP NOT NULL DEFAULT (NOW() AT TIME ZONE 'UTC'),
            finished_at TIMESTAMP,
            result TEXT
        )
    """)
    _table_ready = True


async def _job(run_id: int, models, repeat: int) -> None:
    try:
        result = await run(models, repeat)
    except Exception as exc:
        logger.exception("ai regression failed")
        result = {"error": f"{type(exc).__name__}: {exc}"[:300]}
    async with database.pool.acquire() as conn:
        await conn.execute("UPDATE ai_regression_runs SET finished_at = NOW() AT TIME ZONE 'UTC', result = $2 "
                           "WHERE id = $1", run_id, json.dumps(result, ensure_ascii=False))


async def start(models=MODELS, repeat: int = 1) -> dict:
    global _running
    import ai_provider
    models = tuple(dict.fromkeys(models))
    if not 1 <= len(models) <= MAX_MODELS or any(m not in ai_provider.PRICES or not m.startswith(("gpt", "gemini"))
                                                for m in models):
        return {"error": "models: narxi ma'lum 1–3 ta gpt yoki gemini modeli"}
    if not 1 <= int(repeat) <= MAX_REPEAT:
        return {"error": f"repeat: 1–{MAX_REPEAT}"}
    if _running is not None and not _running.done():
        return {"error": "sinov allaqachon ishlayapti"}
    if any(m.startswith("gemini") for m in models):
        from gemini_compare import gemini_key
        if not (await gemini_key())[0]:
            return {"error": "Gemini kaliti yo'q — botda /gemini_kalit"}
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        run_id = await conn.fetchval("INSERT INTO ai_regression_runs DEFAULT VALUES RETURNING id")
    _running = asyncio.create_task(_job(run_id, models, int(repeat)))
    return {"ok": True, "id": run_id, "models": list(models), "cases": len(CASES)}


async def latest(run_id: int | None = None) -> dict:
    async with database.pool.acquire() as conn:
        await _ensure(conn)
        row = await conn.fetchrow("SELECT * FROM ai_regression_runs WHERE ($1::int IS NULL OR id = $1) "
                                  "ORDER BY id DESC LIMIT 1", run_id)
    if row is None:
        return {"error": "hali sinov yo'q"}
    return {"id": row["id"], "started_at": row["started_at"].isoformat(),
            "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None,
            "result": json.loads(row["result"]) if row["result"] else None}
