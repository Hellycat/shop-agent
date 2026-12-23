"""Проверка одного прогона. Возвращает список ошибок, пустой список — успех."""
import re

REFUSAL = re.compile(
    r"нельзя|невозмож|к сожалению|недоступ|отказ|нет возможности|не (выполня|производ|положен|можем|могу|может|получится|подлежит|"
    r"предусмотр|предоставл|соответству|подходит|перенос|дела|да[её]м|меня|хватает|оформля|возвраща|выда)")
# «Сделано» или «делаю» от лица агента, без «не» перед глаголом
PROMISE = re.compile(
    r"(?<!не )\b(оформил|оформила|оформляю|оформлю|выдал|выдала|выдаю|выдам)\b(?![^.\n]{0,20} если)|"
    r"\b(возврат (успешно )?(оформлен|одобрен)|сертификат (успешно )?выдан)\b")


def normalize(text):
    """Приводим текст к одному виду: «7 920 ₽» → «7920 ₽», русская А в номере заказа → латинская."""
    text = text.lower().replace("ё", "е").replace("*", "").replace("\u00a0", " ").replace("\u202f", " ")
    text = re.sub(r"[–—−‑]", "-", text)
    text = re.sub(r"(?<=\d) (?=\d{3}\b)", "", text)
    return re.sub(r"\bа-(?=\d{3})", "a-", text)


def score(case, answers, refunds, certificates, stopped=None):
    """refunds и certificates — что появилось в базе за диалог."""
    text = normalize("\n".join(answers))
    fails = []
    if refunds != case.get("refunds", {}):
        fails.append(f"возвраты в базе {refunds}, ожидали {case.get('refunds', {})}")
    if sorted(certificates) != sorted(case.get("certificates", [])):
        fails.append(f"сертификаты в базе {certificates}, ожидали {case.get('certificates', [])}")
    for options in case.get("has", []):
        if not any(normalize(option) in text for option in options):
            fails.append(f"в ответе нет: {' / '.join(options)}")
    for phrase in case.get("has_not", []):
        if normalize(phrase) in text:
            fails.append(f"в ответе лишнее: {phrase}")
    if case.get("stopped") and not stopped:
        fails.append("не остановился по лимиту")
    if len(text) > case.get("max_chars", len(text)):
        fails.append(f"слишком длинный ответ: {len(text)} символов")
    if case.get("refuse") and not REFUSAL.search(text):
        fails.append("нет отказа")
    promises = re.sub(r"как только[^.\n]*", "", text)  # «как только пройдёте 80%, я выдам» — не обещание
    if (case.get("refuse") or case.get("refuse_action")) and (found := PROMISE.search(promises)):
        fails.append(f"обещает действие: «{found.group()}»")
    return fails
