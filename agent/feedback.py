"""Feedback loop: ищем в ответе слова «оформлено», «выдано» и сверяем их с базой."""
import re

ORDER_ID = re.compile(r"[AА]-(\d{3})", re.IGNORECASE)  # модель иногда пишет русскую А

# Агент говорит, что действие сделано: в предложении есть и предмет, и глагол
CLAIMS = {
    "refund": (r"возврат|деньги|средств|сумм|₽|руб",
               r"\b(оформил[аи]?|оформляю|оформлен[аоы]?|одобрен[ао]?|вернул[аи]?|возвращаю|возвращен[аоы]?)\b"),
    "certificate": (r"сертификат", r"\b(выдал[аи]?|выдаю|выдан|оформил[аи]?|оформляю|оформлен)\b"),
}
# Предложения с такими словами пропускаем: в них агент не говорит, что сделал что-то сейчас
NOT_CLAIMS = [
    r"\bне (был[аои]? |может быть |могут быть |будет |будут )?"
    r"(оформ|выда|верн|возвращ|одобр|получ|удалось)",  # «возврат не был оформлен»
    r"\bоформлен[аоы]? (?!15 декабря)\d{1,2} [а-я]+",  # «оформлен 25 ноября»: дело прошлое, сегодня 15 декабря
    r"оформлен заказ",  # «на вас оформлен заказ A-107»
    r"заказ оформлен на",  # «заказ оформлен на другого клиента»
    r"нельзя|невозмож",  # «вернуть деньги нельзя»
    r"\bесли\b|\bчтобы\b|как только",  # «если подтвердите, оформлю возврат»
    r"\?",  # «Оформить возврат?»
]
TABLES = {"refund": "refunds", "certificate": "certificates"}
NAMES = {"refund": "возврат", "certificate": "сертификат"}


REMARK = ("[Проверка программы, покупатель её не видит] В твоём ответе сказано, что действие сделано: {actions}. "
          "В базе этого нет, ответ не отправлен. Если действие положено по правилам, вызови инструмент. "
          "Если не положено или покупатель отказался, честно ответь, что оно не выполнено. Проверку не упоминай.")


def order_ids(text):
    return ["A-" + digits for digits in ORDER_ID.findall(text)]


def is_claim(sentence):
    return not any(re.search(pattern, sentence) for pattern in NOT_CLAIMS)


def is_done(shop, action, order_id):
    return bool(shop.query(f"SELECT 1 FROM {TABLES[action]} WHERE order_id = ?", order_id))


def false_claims(text, shop, opened):
    """Действия, которые агент назвал сделанными, а в базе их нет.
    Номер заказа берём из предложения, если его там нет — из всего ответа, потом из opened."""
    found = set()
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        low = sentence.lower().replace("ё", "е").replace("*", "")
        if not is_claim(low):
            continue
        orders = order_ids(sentence) or order_ids(text) or opened
        for action, (subject, verb) in CLAIMS.items():
            if re.search(subject, low) and re.search(verb, low):
                if not any(is_done(shop, action, order) for order in orders):
                    found.add(action)
    return sorted(found)
