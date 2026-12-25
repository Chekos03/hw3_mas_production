from functools import lru_cache
from typing import Literal

import chromadb
from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
from langchain_core.tools import tool
from pydantic import BaseModel, Field, field_validator

Model = Literal["Lenovo LOQ 15ARP10E", "Acer Nitro V 15", "Acer Nitro 18 AI"]

CATALOG = {  # з ДЗ2
    "Lenovo LOQ 15ARP10E": {"gpu": "RTX 4050", "vram_gb": 6, "ram_gb": 16, "weight_kg": 1.8},
    "Acer Nitro V 15": {"gpu": "RTX 5060", "vram_gb": 8, "ram_gb": 16, "weight_kg": 2.11},
    "Acer Nitro 18 AI": {"gpu": "RTX 5070 Ti", "vram_gb": 12, "ram_gb": 32, "weight_kg": 3.0},
}


class SpecsInput(BaseModel):
    model: Model = Field(description="Назва моделі ноутбука")


@tool(args_schema=SpecsInput)
def get_laptop_specs(model: str) -> str:
    """Повертає характеристики ноутбука: відеокарта, VRAM, RAM, вага.
    Використовуй, коли треба знати параметри конкретної моделі.
    """
    s = CATALOG[model]
    return (f"{model}: {s['gpu']}, VRAM {s['vram_gb']} ГБ, "
            f"RAM {s['ram_gb']} ГБ, вага {s['weight_kg']} кг")


class InstallmentInput(BaseModel):
    price_uah: float = Field(description="Ціна товару в гривнях")
    months: int = Field(description="Кількість місяців (1-36)")
    annual_rate_pct: float = Field(default=0, description="Річна ставка у відсотках, 0 = без переплати")

    @field_validator("price_uah")
    @classmethod
    def price_ok(cls, v: float) -> float:
        if not 0 < v <= 500_000:
            raise ValueError("Ціна має бути від 0 до 500 000 грн")
        return v

    @field_validator("months")
    @classmethod
    def months_ok(cls, v: int) -> int:
        if not 1 <= v <= 36:
            raise ValueError("Строк розстрочки має бути від 1 до 36 місяців")
        return v

    @field_validator("annual_rate_pct")
    @classmethod
    def rate_ok(cls, v: float) -> float:
        if not 0 <= v <= 100:
            raise ValueError("Річна ставка має бути від 0 до 100 (у відсотках)")
        return v


@tool(args_schema=InstallmentInput)
def calculate_installment(price_uah: float, months: int, annual_rate_pct: float = 0) -> str:
    """Рахує щомісячний платіж, загальну суму і переплату за розстрочку.
    Використовуй для будь-яких обчислень платежів. НЕ використовуй для довідкових питань.
    """
    r = annual_rate_pct / 100 / 12
    if r == 0:
        payment = price_uah / months
    else:
        payment = price_uah * r / (1 - (1 + r) ** -months)  
    total = payment * months
    return (f"Платіж: {payment:.2f} грн/міс × {months} міс = {total:.2f} грн, "
            f"переплата {total - price_uah:.2f} грн")


#agentic rag
DOCS = [  
    ("vram", "Для навчання ML на ноутбуці найважливіший параметр — відеопам'ять (VRAM) відеокарти NVIDIA. 6 ГБ вистачає для класичного ML і невеликих CNN. Для fine-tuning мовних моделей на 7 млрд параметрів з LoRA у 4-бітному режимі потрібно щонайменше 10–12 ГБ VRAM."),
    ("cuda", "PyTorch і TensorFlow прискорюються на відеокартах NVIDIA через CUDA. На відеокартах AMD та інтегрованій графіці більшість навчальних курсів не працюватиме з GPU. Тому для ML-студента ноутбук з NVIDIA RTX надійніший вибір."),
    ("ram", "Оперативної пам'яті для ML-навчання бажано 32 ГБ: датасети в pandas, Jupyter і браузер займають багато. 16 ГБ — мінімум, з яким доведеться закривати інші програми. Перевірте, чи RAM можна розширити: у багатьох тонких ноутбуках вона розпаяна на платі."),
    ("cooling", "Під час навчання моделі відеокарта працює на 100% годинами. Ноутбуки з тонким корпусом перегріваються і знижують частоти (троттлінг), тому реальна швидкість падає на 20–40%. Ігрові ноутбуки з двома вентиляторами тримають навантаження краще."),
    ("battery", "Під навантаженням GPU ноутбук розряджається за 1–1,5 години, тому для навчання моделей його тримають підключеним до мережі. Ємність батареї важлива лише для лекцій і роботи з текстом. Для студента, який багато їздить, варто дивитися на вагу до 2 кг."),
    ("return", "За законом України про захист прав споживачів непродовольчий товар належної якості можна повернути або обміняти протягом 14 днів. Товар має бути без слідів використання, у повній комплектації та з чеком. Після оплати онлайн-замовлення гроші повертають після отримання товару магазином."),
    ("warranty", "Офіційна гарантія на ноутбуки в Україні зазвичай 12 місяців, деякі магазини продають розширену гарантію до 36 місяців. Гарантія діє лише на товар з офіційного імпорту з українським гарантійним талоном. Сірий імпорт дешевший, але ремонт буде платним."),
    ("installment", "Магазини пропонують оплату частинами: 0% на 3–10 місяців від банку-партнера та розстрочку під відсоток на довший строк. Щомісячний платіж залежить від ціни, кількості місяців і річної ставки. Перед оформленням варто порахувати переплату."),
    ("cloud", "Альтернатива потужному ноутбуку — хмарні GPU: Google Colab, Kaggle Notebooks дають безкоштовну GPU з обмеженнями по часу. Для великих моделей вигідніше орендувати GPU погодинно, а ноутбук брати середнього рівня. Проте без інтернету хмара недоступна."),
    ("linux", "Багато ML-інструментів найкраще працюють на Linux або через WSL2 у Windows. Перед купівлею перевірте, чи є драйвери NVIDIA для Linux для вашої моделі. WSL2 у Windows 11 підтримує CUDA, тому можна не встановлювати окрему систему."),
    ("overheat", "Якщо ноутбук вимикається під час навчання моделі, найчастіша причина — перегрів: забиті пилом радіатори, робота на м'якій поверхні або вимкнений режим продуктивності. Спершу оновіть BIOS і драйвер NVIDIA, увімкніть режим охолодження в утиліті виробника і поставте ноутбук на тверду поверхню. Якщо вимикання повторюється — це гарантійний випадок."),
    ("drivers", "Після оновлення Windows драйвер NVIDIA іноді замінюється на старіший, і PyTorch перестає бачити GPU (torch.cuda.is_available() повертає False). Встановіть свіжий драйвер з сайту NVIDIA і перезавантажте ноутбук; перевірте відеокарту командою nvidia-smi."),
]

DB_PATH = "./chroma_db"
COLLECTION = "laptop_support_kb"  


def get_embedding_function():
    """Модель, що перетворює тексти на вектори (як у ДЗ2)."""
    return OpenAIEmbeddingFunction(api_key_env_var="OPENAI_API_KEY", model_name="text-embedding-3-small")


@lru_cache(maxsize=1)
def get_collection():
    """Відкриває/створює колекцію на диску й додає документи (upsert: без дублів при перезапуску)."""
    client = chromadb.PersistentClient(path=DB_PATH)
    collection = client.get_or_create_collection(name=COLLECTION, embedding_function=get_embedding_function())
    collection.upsert(ids=[doc_id for doc_id, _ in DOCS], documents=[text for _, text in DOCS])
    return collection


@tool
def search_knowledge(query: str) -> str:
    """Пошук у базі знань служби підтримки (ноутбуки для ML і правила магазину).
    Використовуй для довідкових питань: скільки потрібно VRAM чи RAM, CUDA, охолодження і перегрів,
    драйвери, батарея, гарантія, повернення товару, розстрочка як поняття, хмарні GPU, Linux.
    НЕ використовуй для даних конкретного замовлення.
    Args:
        query: Пошуковий запит українською.
    """
    result = get_collection().query(query_texts=[query], n_results=3)
    ids, docs = result["ids"][0], result["documents"][0]
    return "\n---\n".join(f"[{i}] {d}" for i, d in zip(ids, docs))


LEGACY_TOOLS = [get_laptop_specs, calculate_installment, search_knowledge]


