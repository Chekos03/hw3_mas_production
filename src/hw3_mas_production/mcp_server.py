import json
from datetime import date, timedelta
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError, field_validator


mcp = FastMCP(
    name="technohata_support",
    instructions="Дані служби підтримки магазину ноутбуків: замовлення, клієнти, гарантія, повернення коштів.",
    log_level="WARNING",
)


#БД
DB_PATH = Path(__file__).with_name("shop_db.json")

CATALOG = {
    "Lenovo LOQ 15ARP10E": {"gpu": "RTX 4050", "vram_gb": 6, "ram_gb": 16, "price_uah": 59_999},
    "Acer Nitro V 15": {"gpu": "RTX 5060", "vram_gb": 8, "ram_gb": 16, "price_uah": 69_999},
    "Acer Nitro 18 AI": {"gpu": "RTX 5070 Ti", "vram_gb": 12, "ram_gb": 32, "price_uah": 158_355},
}

RETURN_DAYS = 14 #повернення товару
WARRANTY_MONTHS = 12 #гарантія


def _days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def _seed() -> dict:
    """Початкові дані, дати рахуються від сьогодні, щоб демо працювало в будь-який день"""
    return {
        "customers": {
            "C-100": {"name": "Олег Петренко", "email": "oleh.petrenko@example.com",
                      "phone": "+380501234567", "tier": "gold"},
            "C-101": {"name": "Марія Коваленко", "email": "maria.kovalenko@example.com",
                      "phone": "+380671112233", "tier": "standard"},
            "C-102": {"name": "Ігор Бондар", "email": "ihor.bondar@example.com",
                      "phone": "+380931234567", "tier": "standard"},
        },
        "orders": {
            "ORD-1001": {"customer_id": "C-100", "model": "Acer Nitro V 15", "price_uah": 69_999,
                         "status": "delivered", "delivered_at": _days_ago(5),
                         "payments": [69_999], "refunds": []},
            "ORD-1002": {"customer_id": "C-101", "model": "Lenovo LOQ 15ARP10E", "price_uah": 59_999,
                         "status": "delivered", "delivered_at": _days_ago(200),
                         "payments": [59_999], "refunds": []},
            "ORD-1003": {"customer_id": "C-100", "model": "Acer Nitro 18 AI", "price_uah": 158_355,
                         "status": "in_transit", "delivered_at": None,
                         "payments": [158_355, 158_355], "refunds": []},
            "ORD-1004": {"customer_id": "C-102", "model": "Lenovo LOQ 15ARP10E", "price_uah": 59_999,
                         "status": "delivered", "delivered_at": _days_ago(420),
                         "payments": [59_999], "refunds": []},
        },
    }


def reset_db() -> None:
    """reset data"""
    DB_PATH.write_text(json.dumps(_seed(), ensure_ascii=False, indent=2), encoding="utf-8")

def _load() -> dict:
    if not DB_PATH.exists():
        reset_db()
    return json.loads(DB_PATH.read_text(encoding="utf-8"))

def _save(db: dict) -> None:
    DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    

def ok(data) -> str:
    return json.dumps({
        "status" : "ok",
        "data" : data
    }, ensure_ascii=False)

def err(message: str) -> str:
    return json.dumps({"status": "error", "error": message}, ensure_ascii=False)

def first_error(e:ValidationError) -> str:
    e0 = e.errors()[0]
    return f"{e0['loc'][0]}: {e0['msg'].removeprefix('Value error, ')}"


#Pydantic схеми входів
class OrderIdInput(BaseModel):
    order_id: str = Field(description="Номер замовлення у форматі ORD-1234")

    @field_validator("order_id")
    @classmethod
    def order_id_format(cls, v: str) -> str:
        v = v.strip().upper()
        if not (v.startswith("ORD-") and v[4:].isdigit() and len(v) == 8):
            raise ValueError("номер замовлення має формат ORD-1234")
        return v


class CustomerIdInput(BaseModel):
    customer_id: str = Field(description="ID клієнта у форматі C-123")

    @field_validator("customer_id")
    @classmethod
    def customer_id_format(cls, v: str) -> str:
        v = v.strip().upper()
        if not (v.startswith("C-") and v[2:].isdigit()):
            raise ValueError("ID клієнта має формат C-123")
        return v 


class RefundInput(OrderIdInput):
    amount_uah: float = Field(description="Сума повернення в гривнях, більша за 0")
    reason: str = Field(description="Причина повернення для аудиту, щонайменше 5 символів")

    @field_validator("amount_uah")
    @classmethod
    def amount_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("сума повернення має бути більшою за 0")
        return v

    @field_validator("reason")
    @classmethod
    def reason_not_empty(cls, v: str) -> str:
        if len(v.strip()) < 5:
            raise ValueError("вкажіть причину повернення (щонайменше 5 символів)")
        return v.strip()

def _order_view(order_id: str, o: dict) -> dict:
    """Замовлення + пораховані суми: скільки сплачено, повернуто, переплачено."""
    paid = sum(o["payments"])
    refunded = sum(r["amount_uah"] for r in o["refunds"])
    return {
        "order_id": order_id, **o,
        "paid_total": paid,
        "refunded_total": refunded,
        "overpaid_uah": paid - refunded - o["price_uah"],
    }


#тули
@mcp.tool()
def get_order(order_id: str) -> str:
    """Отримати замовлення за номером: модель, ціну, статус, дату доставки, платежі.
    Повертає також paid_total (скільки сплачено), refunded_total (скільки вже повернуто)
    та overpaid_uah (переплата: >0 означає, що клієнт заплатив більше за ціну).
    Використовуй першим кроком у будь-якому питанні про конкретне замовлення.
    Args:
        order_id: Номер замовлення, формат ORD-1234 (наприклад ORD-1003).
    """
    try:
        oid = OrderIdInput(order_id=order_id).order_id
        order = _load()["orders"].get(oid)
        if order is None:
            return err(f"замовлення {oid} не знайдено")
        return ok(_order_view(oid, order))
    except ValidationError as e:
        return err(first_error(e))
    except Exception as e:  
        return err(f"внутрішня помилка: {e}")


@mcp.tool()
def search_orders(customer_id: str = "", status: str = "") -> str:
    """Знайти замовлення клієнта та/або за статусом.
    Потрібен хоча б один фільтр. Повертає короткий список: номер, модель, ціна, статус.
    Args:
        customer_id: ID клієнта, формат C-123 (необов'язково).
        status: delivered | in_transit (необов'язково).
    """
    try:
        if not customer_id and not status:
            return err("вкажіть customer_id або status")
        if customer_id:
            customer_id = CustomerIdInput(customer_id=customer_id).customer_id
        if status and status not in {"delivered", "in_transit"}:
            return err("status має бути delivered або in_transit")
        found = [
            {"order_id": oid, "model": o["model"], "price_uah": o["price_uah"], "status": o["status"]}
            for oid, o in _load()["orders"].items()
            if (not customer_id or o["customer_id"] == customer_id) and (not status or o["status"] == status)
        ]
        return ok(found)
    except ValidationError as e:
        return err(first_error(e))
    except Exception as e:
        return err(f"внутрішня помилка: {e}")


@mcp.tool()
def get_customer(customer_id: str) -> str:
    """Отримати картку клієнта: ім'я, email, телефон, рівень обслуговування (tier).
    Містить персональні дані: у відповідь клієнту їх не переписуй без потреби.
    Args:
        customer_id: ID клієнта, формат C-123 (є в замовленні, поле customer_id).
    """
    try:
        cid = CustomerIdInput(customer_id=customer_id).customer_id
        customer = _load()["customers"].get(cid)
        if customer is None:
            return err(f"клієнта {cid} не знайдено")
        return ok({"customer_id": cid, **customer})
    except ValidationError as e:
        return err(first_error(e))
    except Exception as e:
        return err(f"внутрішня помилка: {e}")


@mcp.tool()
def check_warranty(order_id: str) -> str:
    """Перевірити гарантію та право на повернення для замовлення.
    Гарантія 12 місяців від дати доставки; повернення товару належної якості — 14 днів.
    Використовуй, коли клієнт питає про ремонт, несправність або чи можна повернути товар.
    Args:
        order_id: Номер замовлення, формат ORD-1234.
    """
    try:
        oid = OrderIdInput(order_id=order_id).order_id
        order = _load()["orders"].get(oid)
        if order is None:
            return err(f"замовлення {oid} не знайдено")
        if not order["delivered_at"]:
            return ok({"order_id": oid, "status": order["status"],
                       "note": "товар ще не доставлено: гарантія почнеться з дати доставки"})
        delivered = date.fromisoformat(order["delivered_at"])
        warranty_until = delivered + timedelta(days=365 * WARRANTY_MONTHS // 12)
        return_until = delivered + timedelta(days=RETURN_DAYS)
        today = date.today()
        return ok({
            "order_id": oid, "model": order["model"], "delivered_at": order["delivered_at"],
            "warranty_valid": today <= warranty_until,
            "warranty_until": warranty_until.isoformat(),
            "return_allowed": today <= return_until,
            "return_until": return_until.isoformat(),
        })
    except ValidationError as e:
        return err(first_error(e))
    except Exception as e:
        return err(f"внутрішня помилка: {e}")

#risk tool
@mcp.tool()
def issue_refund(order_id: str, amount_uah: float, reason: str) -> str:
    """ПОВЕРНУТИ КОШТИ клієнту за замовленням (РИЗИКОВА ДІЯ — потребує підтвердження людини).
    Гроші реально йдуть клієнту, скасувати це не можна. Сума не може перевищувати
    те, що ще можна повернути: paid_total - refunded_total з get_order.
    Args:
        order_id: Номер замовлення, формат ORD-1234.
        amount_uah: Сума повернення в гривнях (> 0).
        reason: Причина для аудиту, наприклад "подвійне списання".
    """
    try:
        data = RefundInput(order_id=order_id, amount_uah=amount_uah, reason=reason)
        db = _load()
        order = db["orders"].get(data.order_id)
        if order is None:
            return err(f"замовлення {data.order_id} не знайдно")
        view = _order_view(data.order_id, order)
        refundable = view["paid_total"] - view["refunded_total"]
        if data.amount_uah > refundable:
            return err(f"сума {data.amount_uah:.0f} грн більша за доступну до повернення ({refundable:.0f} грн)")
        refund_id = f"RF-{data.order_id[4:]}-{len(order['refunds']) + 1}"

        order["refunds"].append({"refund_id": refund_id, "amount_uah": data.amount_uah,
                                 "reason": data.reason, "date": date.today().isoformat()})
        _save(db)
        return ok({"refund_id": refund_id, "order_id": data.order_id,
                   "amount_uah": data.amount_uah, "reason": data.reason,
                   "note": "кошти надійдуть на картку протягом 3–5 банківських днів"})
    except ValidationError as e:
        return err(first_error(e))
    except Exception as e:
        return err(f"внутрішня помилка: {e}")

#ресурси
@mcp.resource("policy://returns", mime_type="text/markdown")
def returns_policy() -> str:
    """Правила повернення товару, коштів і гарантії магазину «ТехноХата»."""
    return (
        "# Правила «ТехноХата»\n"
        f"- Повернення товару належної якості: {RETURN_DAYS} днів від доставки, без слідів використання, з чеком.\n"
        f"- Гарантія на ноутбуки: {WARRANTY_MONTHS} місяців від дати доставки; ремонт у сервісному центрі до 14 днів.\n"
        "- Подвійне списання: зайва сума повертається повністю після перевірки платежів.\n"
        "- Повернення коштів на картку: 3–5 банківських днів.\n"
        "- Будь-яке повернення коштів підтверджує менеджер (людина).\n"
    )


@mcp.resource("catalog://laptops", mime_type="application/json")
def laptops_catalog() -> str:
    """Каталог ноутбуків магазину: відеокарта, VRAM, RAM, ціна."""
    return json.dumps(CATALOG, ensure_ascii=False)


#промпт
@mcp.prompt()
def support_reply(customer_name: str, issue_summary: str, tone: str = "professional") -> str:
    """Шаблон ввічливої відповіді клієнту.

    Args:
        customer_name: Ім'я клієнта (або "клієнт", якщо невідоме).
        issue_summary: Коротко, про що звернення.
        tone: professional | empathetic | concise.
    """
    tones = {
        "professional": "Сформулюй чітку ввічливу відповідь",
        "empathetic": "Сформулюй теплу відповідь, визнай незручності клієнта",
        "concise": "Сформулюй коротку відповідь без зайвих фраз",
    }
    return (
        f"{tones.get(tone, tones['professional'])} українською для: {customer_name}. "
        f"Тема звернення: {issue_summary}. "
        "Закінчи конкретним наступним кроком і строком. Не вигадуй номерів замовлень і сум."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
