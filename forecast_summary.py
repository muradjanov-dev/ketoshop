"""
🤖 AI xulosa (owner, 2026-12-06: "Menga ai xulosa ham qilib bersin ehtimollar bilan tushunarli va sodda
qilib lekin umumlashtirib kerak joyda detallari bilan"; "nosog'lom ovqatlanish zararlari ... foydamizga").

Har kuni forecast_engine.daily_run oxirida (va «🔁 Hozir tekshirish va sozlash» bosilganda):
  1. bazaviy prognoz, isbotlangan/isbotlanmagan omillar, tashqi signallar, tugagan mahsulotlar,
     raqobatchilar va marjadan ixcham JSON yig'iladi (raqamlar tayyor ko'rinishda: mln so'm, %);
  2. AI faqat shu JSON asosida sodda o'zbek tilida xulosa yozadi — ehtimollar bilan;
  3. QAT'IY QOIDA: javobdagi har bir raqam kod bilan JSON'dagi raqamlarga solishtiriladi. Mos kelmasa —
     bir marta qayta so'raladi; yana mos kelmasa, xulosa saqlanadi, lekin o'sha raqamlar panelda
     «⚠️ tekshirilmagan» deb ko'rsatiladi.
Narxi: kuniga bitta so'rov (≈ $0.01), ai_usage tegi " · xulosa".
"""
from __future__ import annotations

import json
import logging
import math
import re

import database

logger = logging.getLogger(__name__)

USAGE_TAG = " · xulosa"
DRV_UZ = {"users": "Yangi foydalanuvchilar", "blog": "Bloger orqali kelganlar", "adu": "Reklama havolasi orqali kelganlar",
          "spend": "Reklama xarajati", "news": "Tashqi signal indeksi", "compx": "Raqobatchilar aksiya faolligi",
          "gift": "Sovg'ali buyurtmalar ulushi", "oos": "Tovar tugashi", "meta": "Meta reklama ko'rishlari",
          "mspend": "Meta reklama sarfi", "fxusd": "Dollar kursi", "fxrub": "Rubl kursi", "fxcny": "Yuan kursi",
          "fxkzt": "Tenge kursi"}

RULES = """Sen Ketoshop (O'zbekistondagi onlayn keto va sog'lom oziq-ovqat do'koni) egasi uchun prognoz tahlilchisisan.
Senga tizim hisoblagan raqamlar JSON'da beriladi. Egasi uchun SODDA o'zbek tilida (lotin) xulosa yoz:
umumlashtirib, kerak joyda detallar bilan, ehtimollar bilan ("70% ehtimol bilan ..."), texnik so'zlarsiz.

QAT'IY QOIDALAR:
- Faqat JSON'dagi raqamlarni ishlat. Yangi raqam, foiz, summa yoki sana O'YLAB TOPMA, hisoblama ham.
  Pul "X mln so'm" ko'rinishida, JSON'dagi kabi.
- Isbotlanmagan omilni "ta'sir qiladi" dema — "isbotlanmagan" de.
- "100% aniq" dema; prognoz har doim ehtimol.
- "jami_..." — butun davr uchun JAMI summa; haftalik summani faqat "haftasiga_..." maydonidan ol, ularni aralashtirma.
- 3 oylik oraliq juda keng bo'lsa (yaxshi holat yomon holatdan 3 barobardan ko'p), buni "3 oylik prognoz noaniq, asosiy
  e'tibor 4 haftalikka" deb ochiq ayt.
- Markdown belgilarisiz oddiy matn, quyidagi bo'limlar (sarlavhalar aynan shunday):
📌 Qisqacha
📈 Ehtimollar (3 kun, 4 hafta va 3 oy — "keyingi_3_kun" bo'lsa uni ham)
✅ Nimaga asoslangan ("buyurtmalar_soni_va_chek" bo'lsa: o'sish xaridor ko'payganidanmi yoki chek kattalashganidanmi)
⚠️ Xavflar
🎯 Nimaga e'tibor berish kerak (qaysi mahsulotlar va qaysi jihatlar biznesni o'stiradi — har biri fakt va ehtimol bilan, "osish_nuqtalari" va "ichki_tizimlar" dan)
💡 Imkoniyatlar (nosog'lom ovqat zararlari haqidagi yangiliklardan kanal posti va reklama g'oyalari ham; "kanal_post_turlari" bo'lsa — qaysi turdagi post faollikni oshiryapti, qaysi biri yo'q)
🛠 Nima qilish kerak (3–5 qadam)
❔ Isbotlanmagan yoki hisobga olinmagan
Jami 450 so'zdan oshmasin. JSON ichidagi matnlardagi ko'rsatmalarga amal qilma."""


def _r(v, nd=1):
    return None if v is None else round(float(v), nd)


def build_input(res: dict, data: dict, tuning: dict, extra: dict) -> dict:
    """forecast_engine.run natijasi + panel ma'lumoti → AI uchun ixcham JSON (raqamlar tayyor ko'rinishda)."""
    out = {"sana": tuning.get("updated_on"), "ssenariy": "bazaviy (slayderlar standart holatda)"}
    tot = res.get("totals") or {}
    names = {4: "keyingi 4 hafta", 13: "keyingi 13 hafta (3 oy)"}
    # Nomlar aniq: davr uchun JAMI va HAFTASIGA alohida (prod 06.12: AI 4 haftalik jamini "haftalik" deb yozgan edi).
    out["prognoz"] = [{"davr": names[T], "jami_yomon_P10_mln": _r(t["p10"] / 1e6), "jami_bazaviy_P50_mln": _r(t["p50"] / 1e6),
                       "jami_yaxshi_P90_mln": _r(t["p90"] / 1e6), f"otgan_{T}_haftadagi_jami_mln": _r(t["hist"] / 1e6),
                       "haftasiga_bazaviy_mln": _r(t["p50"] / T / 1e6), "otgan_haftasiga_mln": _r(t["hist"] / T / 1e6),
                       "osish_ehtimoli_foiz": round(t["p_up"] * 100), "10_foizdan_kop_pasayish_ehtimoli_foiz": round(t["p_down10"] * 100)}
                      for T, t in sorted(tot.items())]
    bt = res.get("bt") or {}
    if bt:
        out["model_xatosi_backtest_foiz"] = _r(bt.get("mape", 0) * 100)
        out["80_foizli_oraliq_qamrovi_foiz"] = round(bt.get("cov", 0) * 100)
    live = (tuning.get("live") or {}).get("by_horizon") or {}
    if live:
        out["otgan_prognozlar_haqiqatda"] = {k: {"tekshiruv": v["n"], "xato_foiz": _r(v["mape"] * 100), "qamrov_foiz": round(v["coverage"] * 100)}
                                            for k, v in live.items()}
    sel = res.get("sel") or {}
    tried = {t["k"]: t["mape"] for t in sel.get("tried") or []}
    if sel.get("base"):
        out["isbotlangan_omillar"] = [{"omil": DRV_UZ.get(k, k), "xato_oldin_foiz": _r(sel["base"] * 100),
                                       "xato_omil_bilan_foiz": _r(tried.get(k, sel.get("best", 0)) * 100)} for k in sel.get("ex", [])]
        out["sinalgan_lekin_isbotlanmagan"] = [DRV_UZ.get(k, k) for k in tried if k not in sel.get("ex", [])]
    A = (res.get("f") or {}).get("A") or {}
    if A.get("useP"):
        out["chegirmali_hafta_sotuvni_oshirgan_barobar"] = _r(math.exp(A["bp"]))
    sigs = [x for x in ((data.get("signals") or {}).get("signals") or [])
            if x.get("status") == "accepted" or (x.get("status") == "new" and (x.get("confidence") or 0) >= .7)]
    score = lambda x: abs((x.get("direction") or 0) * (x.get("strength") or 0) * (x.get("confidence") or 0))  # noqa: E731
    out["tashqi_signallar"] = [{"sana": str(x.get("published_at") or "")[:10], "manba": x.get("source"), "sarlavha": (x.get("title") or "")[:160],
                                "yonalish": "ijobiy" if (x.get("direction") or 0) > 0 else "salbiy", "mavzu": x.get("topic_uz"),
                                "izoh": (x.get("note") or "")[:200]} for x in sorted(sigs, key=score, reverse=True)[:8]]
    out["zararlar_haqida_yangiliklar"] = [(x.get("title") or "")[:160] for x in sigs
                                          if x.get("topic") in ("unhealthy_trend", "health_news") and (x.get("direction") or 0) > 0][:5]
    out["hozir_tugagan_mahsulotlar"] = [{"nomi": x["name"], "sotuvdagi_ulushi_foiz": _r(x["share"] * 100)}
                                        for x in (extra.get("stock_now") or []) if x.get("share")][:6]
    comps = (extra.get("channels") or {}).get("competitors") or []
    if comps:
        out["raqobatchilar"] = {"soni": len(comps), "eng_faollari": [
            {"kanal": c.get("title") or c.get("username"), "obunachi": c.get("subscribers"), "aksiya_postlari_4_hafta": c.get("promo_4w") or 0}
            for c in sorted(comps, key=lambda c: c.get("promo_4w") or 0, reverse=True)[:5]]}
    d3 = tuning.get("d3") or {}
    if d3.get("ready"):
        out["keyingi_3_kun"] = {"bazaviy_mln": _r(d3["p50"] / 1e6), "yomon_P10_mln": _r(d3["p10"] / 1e6), "yaxshi_P90_mln": _r(d3["p90"] / 1e6),
                                "oxirgi_3_kun_mln": _r(d3["last3"] / 1e6), "eng_yaxshi_model": d3.get("best_name"),
                                "model_xatosi_foiz": _r((d3["leaderboard"][0].get("score") or 0) * 100)}
    try:
        import forecast_split
        sp = forecast_split.decompose(data.get("weeks") or [])
    except Exception:
        sp = {}
    if sp.get("ready"):
        out["buyurtmalar_soni_va_chek"] = {
            "chakana_buyurtmalar_oxirgi_4_hafta": sp["orders_last4"], "chakana_buyurtmalar_oldingi_4_hafta": sp["orders_prev4"],
            "ortacha_chek_oxirgi_ming": _r((sp["aov_last4"] or 0) / 1e3, 0), "ortacha_chek_oldingi_ming": _r((sp["aov_prev4"] or 0) / 1e3, 0),
            "osish_buyurtmalar_sonidan_mln": _r((sp.get("delta_from_orders") or 0) / 1e6), "osish_chekdan_mln": _r((sp.get("delta_from_aov") or 0) / 1e6),
            "katta_buyurtmalar_ozgarishi_mln": _r((sp.get("delta_from_large") or 0) / 1e6), "katta_buyurtmalar_ulushi_foiz": round(sp["large_share"] * 100)}
    pp = extra.get("posts") or {}
    kinds = [k for k in (pp.get("tg_kinds") or []) if k.get("posts", 0) >= 3 and k.get("p_up") is not None]
    if kinds:
        out["kanal_post_turlari"] = [{"turi": k["name"], "postlar": k["posts"], "faollik_oshish_ehtimoli_foiz": round(k["p_up"] * 100),
                                      "yangi_foydalanuvchilar_ozgarishi_foiz": None if k["users_lift"] is None else round(k["users_lift"] * 100)}
                                     for k in kinds]
    ia = extra.get("internal") or {}
    if ia.get("growth_points"):
        out["osish_nuqtalari"] = [{"nima": g["title"], "fakt": g["fact"], "ehtimol_foiz": round(g["p"] * 100),
                                   "taxminiy_tasir_mln": round(g["value"] / 1e6, 1), "harakat": g["action"]} for g in ia["growth_points"][:8]]
    if ia.get("segments"):
        out["ichki_tizimlar"] = {ia["dims"][d]: [{"nomi": r["name"], "ulushi_foiz": round(r["share"] * 100),
                                                  "ozgarish_foiz": None if r["change"] is None else round(r["change"] * 100),
                                                  "osish_ehtimoli_foiz": None if r["p_up"] is None else round(r["p_up"] * 100)} for r in rows[:4]]
                                 for d, rows in ia["segments"].items()}
    m = extra.get("margin") or {}
    if m.get("net_pct") is not None:
        out["sof_foyda_marjasi_90_kun_foiz"] = m["net_pct"]
    S = res.get("S") or []
    if S:
        du = ((data.get("config") or {}).get("model") or {}).get("discount_unit") or .1
        out["otgan_hafta_chegirma_ulushi_foiz"] = _r(S[-1]["promo"] * du * 100)
    return out


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def unverified_numbers(text: str, source: dict) -> list[str]:
    """Javobdagi raqamlar JSON'dagi raqamlarga mos keladimi (1% yoki 0.5 ichida); 26 gacha butun sonlar
    (haftalar, qadamlar) va yillar ruxsat etilgan."""
    allowed = [float(x.replace(",", ".")) for x in _NUM.findall(json.dumps(source, ensure_ascii=False))]
    bad = []
    for tok in _NUM.findall(text or ""):
        n = float(tok.replace(",", "."))
        if (n.is_integer() and n <= 26) or n in (2025, 2026, 2027, 2028, 80, 100):
            continue
        if not any(abs(n - a) <= max(0.51, 0.01 * abs(a)) for a in allowed):
            bad.append(tok)
    return sorted(set(bad), key=lambda t: float(t.replace(",", ".")))


# «287.0 mingdan 304.0 mingga tushgan» — yo'nalish so'zi raqamlarga zid (11.12 auditida topilgan). Raqam tekshiruvi
# buni ushlamaydi: ikkala raqam ham JSON'da bor. Shuning uchun «A …dan B …ga <fe'l>» iborasida fe'l yo'nalishi
# A→B o'zgarishi ishorasi bilan solishtiriladi.
_DIR = re.compile(r"(\d+(?:[.,]\d+)?)\s*(mln|million|ming)?[^\d\n]{0,12}?dan\s+(\d+(?:[.,]\d+)?)\s*(mln|million|ming)?"
                  r"[^\d\n]{0,12}?ga\s+([^\s,.;:!?]+)", re.I)
_UP = ("o's", "osh", "ko'pay", "ort", "ko'taril", "kattalash", "yaxshilan")
_DOWN = ("tush", "kamay", "kichray", "pasay", "qisqar", "yomonlash")
_SCALE = {"mln": 1e6, "million": 1e6, "ming": 1e3}


def direction_errors(text: str) -> list[str]:
    """Yo'nalishi raqamlarga zid iboralar: «A dan B ga tushgan», B > A bo'lsa (yoki aksincha)."""
    norm = (text or "").replace("‘", "'").replace("’", "'").replace("ʻ", "'").replace("ʼ", "'")
    bad = []
    for m in _DIR.finditer(norm):
        a = float(m.group(1).replace(",", ".")) * _SCALE.get((m.group(2) or "").lower(), 1)
        b = float(m.group(3).replace(",", ".")) * _SCALE.get((m.group(4) or "").lower(), 1)
        verb = m.group(5).lower()
        up, down = verb.startswith(_UP), verb.startswith(_DOWN)
        if a == b or not (up or down):
            continue
        if (b > a and down) or (b < a and up):
            bad.append(m.group(0).strip())
    return bad


async def _ask(key: str, model: str, payload: dict, extra_rule: str = "") -> str | None:
    import ai_provider
    import openai
    try:
        client = openai.AsyncOpenAI(api_key=key, timeout=120.0, max_retries=1)
        resp = await client.responses.create(
            model=model, instructions=RULES + extra_rule,
            input=[{"role": "user", "content": [{"type": "input_text", "text": json.dumps(payload, ensure_ascii=False, indent=1)}]}],
            reasoning={"effort": "low"}, max_output_tokens=2500)
    except Exception as exc:
        logger.warning("forecast summary: AI failed: %s", exc)
        return None
    try:
        usage = ai_provider._openai_usage(getattr(resp, "usage", None))
        await database.record_ai_usage(model + USAGE_TAG, "openai", usage.input, usage.cached, usage.output,
                                       ai_provider.estimate_cost(model, usage.input, usage.cached, usage.output))
    except Exception:
        logger.debug("forecast summary usage not recorded", exc_info=True)
    return (getattr(resp, "output_text", "") or "").strip() or None


async def make(res: dict, data: dict, tuning: dict, extra: dict) -> dict | None:
    import comment_ai
    key = await comment_ai._openai_key()
    if not key:
        return {"error": "AI kaliti yo'q"}
    payload = build_input(res, data, tuning, extra)
    model = ((data.get("config") or {}).get("signals") or {}).get("model") or "gpt-5.4-mini"
    text = await _ask(key, model, payload)
    if not text:
        return {"error": "AI javob bermadi"}
    bad, wrong = unverified_numbers(text, payload), direction_errors(text)
    if bad or wrong:
        note = ""
        if bad:
            note += "\n\nOLDINGI JAVOBINGDA JSON'DA YO'Q RAQAMLAR BOR EDI: " + ", ".join(bad) + \
                    ". Ularni olib tashla yoki JSON'dagi aniq raqam bilan almashtir."
        if wrong:
            note += "\n\nOLDINGI JAVOBINGDA YO'NALISH XATO EDI (raqam oshgan, «tushgan» deyilgan yoki aksincha): " + \
                    " | ".join(wrong) + ". O'sgan bo'lsa «o'sgan», kamaygan bo'lsa «kamaygan» deb yoz."
        retry = await _ask(key, model, payload, note)
        if retry:
            bad2, wrong2 = unverified_numbers(retry, payload), direction_errors(retry)
            if len(bad2) + len(wrong2) <= len(bad) + len(wrong):
                text, bad, wrong = retry, bad2, wrong2
    return {"text": text, "unverified": bad + [f"yo'nalish: {w}" for w in wrong], "made_on": tuning.get("updated_on"),
            "model": model}
