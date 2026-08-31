# Передача предметного контекста в MCP-сервере на FastMCP 4

> Практическое руководство для junior Python-разработчиков
>
> Обновлено: 2026-08-31
>
> Основные примеры: Python 3.11+ и `fastmcp==4.0.0b3` (beta)

Этот документ — практическое задание для разработчика, который должен научить агента правильно пользоваться MCP-сервером и понимать основные правила предметной области.

## 1. Что должно получиться

После реализации сервер должен:

1. Передавать краткие правила работы через параметр `instructions` при создании `FastMCP`.
2. Объяснять назначение каждого инструмента через docstring и описания параметров.
3. Отдавать подробную предметную документацию через MCP Resources.
4. Иметь отдельный инструмент для получения текущего пользователя, tenant и разрешений.
5. Не показывать агенту инструменты, которые отключены конфигурацией или недоступны пользователю.
6. Проверять критические бизнес-правила в Python-коде, а не надеяться, что модель выполнит текстовую инструкцию.
7. Иметь автоматические тесты, подтверждающие передачу инструкций и корректность описаний инструментов.

## 2. Ограничения, которые важно понимать

`instructions` — это краткое руководство для агента. FastMCP передаёт его MCP-клиенту, но конкретный клиент решает, как добавить текст в контекст модели.

Поэтому:

- нельзя хранить важное ограничение безопасности только в `instructions`;
- нельзя рассчитывать, что Resource будет автоматически прочитан агентом;
- нельзя помещать в инструкции секреты, токены или персональные данные;
- нельзя помещать туда изменяющееся состояние: текущего пользователя, tenant, выбранный проект или актуальные разрешения;
- критические проверки должны выполняться сервером при каждом вызове инструмента.

В FastMCP 4 собственный `Client` по умолчанию использует `mode="auto"` и получает инструкции либо через современный `server/discover`, либо через старый `initialize`. У сторонних MCP-host поведение нужно проверять отдельно.

## 3. Рекомендуемая структура проекта

```text
src/
└── order_mcp/
    ├── __init__.py
    ├── server.py
    ├── settings.py
    ├── instructions.py
    ├── domain_docs.py
    ├── errors.py
    └── tools/
        ├── __init__.py
        ├── context.py
        └── orders.py
tests/
├── test_server_metadata.py
├── test_tool_descriptions.py
└── test_business_rules.py
```

Не обязательно сразу создавать все файлы. Минимальная реализация может состоять из `server.py`, `instructions.py` и `tools.py`. Разделение выше удобно, когда сервер начинает расти.

## 4. Как писать server instructions

Инструкции должны быть коротким маршрутизатором, а не полной документацией продукта. Рекомендуемый объём — примерно 150–300 слов.

Используйте следующую структуру:

```text
# Scope
Что это за система и для каких задач она предназначена.

# Terminology
Только термины, которые модель может перепутать.

# Routing
Какой инструмент вызывать первым для разных типов запросов.

# Workflows
Обязательные последовательности из нескольких инструментов.

# Constraints
Форматы, ограничения и запрещённые предположения.

# Detailed documentation
Где получить подробные правила.
```

### Требования к тексту

Пишите инструкции так:

- используйте точные имена инструментов: `search_orders`, а не «инструмент поиска»;
- пишите короткими проверяемыми правилами;
- описывайте связи между инструментами;
- указывайте, что агент не должен угадывать;
- описывайте только реально доступные инструменты;
- добавляйте ссылку на Resource или tool с подробной документацией.

Хорошие правила:

```text
Use `search_orders` before `get_order` when the user did not provide a canonical order ID.
Never invent order IDs or state transitions.
Before `cancel_order`, call `list_allowed_transitions` and verify that `cancel` is allowed.
Amounts are integer minor units. Timestamps are UTC ISO 8601.
```

Плохие правила:

```text
Use the tools correctly.
Be accurate and helpful.
This is the best order-management server.
Always do everything carefully.
```

Такие фразы не дают модели проверяемого способа выбрать правильное действие.

### Что не нужно писать в instructions

Не добавляйте:

- полное описание каждого инструмента;
- большие справочники статусов и кодов ошибок;
- примеры на несколько экранов;
- маркетинговый текст;
- правила оформления ответа, не связанные с MCP-сервером;
- данные текущего пользователя;
- правила безопасности, которые сервер не проверяет самостоятельно.

## 5. Реализация instructions в FastMCP 4

Создайте отдельный файл `instructions.py`.

```python
from textwrap import dedent


BASE_INSTRUCTIONS = dedent(
    """
    # Scope
    This server operates on the Acme order-management domain.

    # Terminology
    - An order is a commercial order.
    - A fulfillment is a physical shipment. One order may have several fulfillments.
    - Cancellation is not deletion and preserves audit history.

    # Routing
    - Call `get_actor_context` when the tenant or caller permissions are unknown.
    - Use search tools when the user provides names, email addresses, or external references.
    - Never invent canonical IDs.

    # Constraints
    - Monetary amounts are integer minor units.
    - Timestamps are UTC ISO 8601.
    - Never infer an allowed state transition.

    # Detailed documentation
    Read `domain://guide` for detailed terminology and workflows.
    Use `search_domain_docs` when only one topic is needed.
    """
).strip()


FEATURE_INSTRUCTIONS: dict[str, str] = {
    "orders": dedent(
        """
        # Orders
        - Use `search_orders` before `get_order` unless a canonical `order_id` is known.
        - Search for possible duplicates before `create_order`.
        - Before `cancel_order`, call `list_allowed_transitions` and verify that
          `cancel` is present in the returned actions.
        """
    ).strip(),
    "refunds": dedent(
        """
        # Refunds
        Follow this workflow: `get_payment` -> `check_refund_eligibility` ->
        `create_refund`.
        """
    ).strip(),
}


BASE_INSTRUCTION_TOOL_NAMES = {
    "get_actor_context",
    "search_domain_docs",
}

FEATURE_INSTRUCTION_TOOL_NAMES: dict[str, set[str]] = {
    "orders": {
        "search_orders",
        "get_order",
        "create_order",
        "list_allowed_transitions",
        "cancel_order",
    },
    "refunds": {
        "get_payment",
        "check_refund_eligibility",
        "create_refund",
    },
}


def build_instructions(enabled_features: set[str]) -> str:
    """Build instructions containing only enabled server features."""
    sections = [BASE_INSTRUCTIONS]

    for feature_name in sorted(enabled_features):
        section = FEATURE_INSTRUCTIONS.get(feature_name)
        if section is not None:
            sections.append(section)

    return "\n\n".join(sections)


def instruction_tool_names(enabled_features: set[str]) -> set[str]:
    """Return tool names that must exist for the generated instructions."""
    names = set(BASE_INSTRUCTION_TOOL_NAMES)

    for feature_name in enabled_features:
        names.update(FEATURE_INSTRUCTION_TOOL_NAMES.get(feature_name, set()))

    return names
```

Почему инструкции собираются функцией:

- текст остаётся синхронизирован с включёнными инструментами;
- можно протестировать разные конфигурации;
- инструкция не будет советовать вызвать отключённый tool;
- изменения разных предметных модулей не смешиваются в одном большом литерале.

Имена в примере (`create_order`, `list_allowed_transitions` и другие) обозначают инструменты предметного сервера. В реальном проекте добавляйте feature-секцию только после регистрации всех перечисленных в ней tools. Если инструмента ещё нет, не упоминайте его в instructions и в `FEATURE_INSTRUCTION_TOOL_NAMES`.

## 6. Создание сервера

Пример `settings.py`:

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    enabled_features: frozenset[str]


settings = Settings(
    enabled_features=frozenset({"orders"}),
)
```

Пример `server.py`:

```python
from fastmcp import FastMCP

from order_mcp.instructions import build_instructions
from order_mcp.settings import settings


mcp = FastMCP(
    name="acme-orders",
    version="1.0.0",
    instructions=build_instructions(set(settings.enabled_features)),
    # Гибкая валидация лучше переносит типичные аргументы от LLM-клиентов,
    # например строку "10" вместо числа 10.
    strict_input_validation=False,
)


# Импорты регистрируют функции, помеченные @mcp.tool и @mcp.resource.
from order_mcp import domain_docs  # noqa: E402, F401
from order_mcp.tools import context, orders  # noqa: E402, F401


# Отключаем группы, которых нет в текущей конфигурации.
known_features = {"orders", "refunds"}
for disabled_feature in known_features - set(settings.enabled_features):
    mcp.disable(tags={disabled_feature})


if __name__ == "__main__":
    mcp.run()
```

Если сервер запускается командой `fastmcp run`, код внутри `if __name__ == "__main__"` не выполняется. Поэтому регистрация tools, resources и сборка instructions должны происходить при импорте модуля либо внутри factory function.

Для HTTP:

```python
if __name__ == "__main__":
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=8000,
        path="/mcp",
        stateless_http=True,
    )
```

Для локального подключения через stdio достаточно `mcp.run()`.

## 7. Инструмент динамического контекста

Не помещайте текущего пользователя и разрешения в статические server instructions. Создайте read-only tool `get_actor_context`.

```python
from pydantic import BaseModel
from mcp.types import ToolAnnotations

from order_mcp.server import mcp


class ActorContext(BaseModel):
    user_id: str
    tenant_id: str
    roles: list[str]
    allowed_actions: list[str]


@mcp.tool(
    tags={"context"},
    annotations=ToolAnnotations(
        title="Get actor context",
        readOnlyHint=True,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def get_actor_context() -> ActorContext:
    """Return the current tenant, caller identity, roles, and allowed actions.

    Use this tool before other tools when the tenant or caller permissions are
    unknown. Do not use its result as a replacement for server-side permission
    checks; every mutating tool validates authorization independently.
    """
    # Заменить на получение данных из авторизационного контекста запроса.
    return ActorContext(
        user_id="user_123",
        tenant_id="tenant_456",
        roles=["operator"],
        allowed_actions=["orders:read", "orders:cancel"],
    )
```

В production нельзя возвращать заглушки. Данные должны извлекаться из проверенного auth context, а не из аргументов, которые прислала модель.

## 8. Как описывать инструменты

FastMCP строит tool description из свободного текста docstring до секции `Args`. Описания параметров можно задавать через `Annotated` и `pydantic.Field`.

Каждый tool description должен отвечать на вопросы:

1. Что делает инструмент?
2. Когда его использовать?
3. Когда его не использовать?
4. Что нужно вызвать перед ним?
5. Что обычно вызывается после него?

Пример:

```python
from typing import Annotated

from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from order_mcp.server import mcp


class OrderSummary(BaseModel):
    order_id: str
    external_reference: str | None
    status: str


@mcp.tool(
    tags={"orders"},
    annotations=ToolAnnotations(
        title="Search orders",
        readOnlyHint=True,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def search_orders(
    query: Annotated[
        str,
        Field(
            description=(
                "Email, external reference, or human-readable order number. "
                "Do not pass a canonical order_id here."
            ),
            min_length=2,
            max_length=200,
        ),
    ],
    limit: Annotated[
        int,
        Field(description="Maximum number of matches.", ge=1, le=50),
    ] = 10,
) -> list[OrderSummary]:
    """Find orders when the canonical order ID is not known.

    Use this before `get_order` when the user supplied an email, external
    reference, or human-readable order number. If several records match, do
    not choose silently: return the candidates and ask the user to identify
    the correct order. Next, pass the selected `order_id` to `get_order`.
    """
    # Заменить на вызов application/service слоя.
    return []
```

Пример инструмента по каноническому ID:

```python
class OrderDetails(BaseModel):
    order_id: str
    status: str
    total_minor: int
    currency: str
    allowed_actions: list[str]


@mcp.tool(
    tags={"orders"},
    annotations=ToolAnnotations(
        title="Get order",
        readOnlyHint=True,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def get_order(
    order_id: Annotated[
        str,
        Field(
            description="Canonical order ID returned by `search_orders`.",
            pattern=r"^ord_[A-Za-z0-9]+$",
        ),
    ],
) -> OrderDetails:
    """Retrieve one order by canonical `order_id`.

    Do not use this tool with an email, external reference, or guessed ID;
    call `search_orders` first. The result includes allowed next actions.
    Shipment details are not included.
    """
    return OrderDetails(
        order_id=order_id,
        status="processing",
        total_minor=12500,
        currency="RUB",
        allowed_actions=["cancel"],
    )
```

### Аннотации инструментов

Указывайте:

- `readOnlyHint=True` для чтения и поиска;
- `idempotentHint=True`, если повторный одинаковый вызов не создаёт дополнительный эффект;
- `destructiveHint=True` для необратимых действий;
- `openWorldHint=True`, если инструмент обращается во внешнюю систему.

Аннотации являются подсказками клиенту. Они не заменяют авторизацию и подтверждение опасных операций.

## 9. Подробная предметная документация через Resources

Полный глоссарий и длинные workflow не нужно помещать в `instructions`. Отдавайте их как Resource.

Пример `domain_docs.py`:

```python
from textwrap import dedent

from order_mcp.server import mcp


DOMAIN_GUIDE = dedent(
    """
    # Acme order domain

    ## Entities

    ### Order
    A commercial order placed by a customer.

    ### Fulfillment
    A physical shipment. One order can have multiple fulfillments.

    ## Cancellation workflow

    1. Read the order.
    2. Read allowed state transitions.
    3. Verify that cancellation is allowed.
    4. Ask for confirmation when required by the product flow.
    5. Call the cancellation tool.

    Cancellation preserves the order and its audit history.
    """
).strip()


@mcp.resource(
    "domain://guide",
    name="Order domain guide",
    description="Detailed entities, terminology, workflows, and constraints.",
    mime_type="text/markdown",
    tags={"documentation"},
    annotations={
        "readOnlyHint": True,
        "idempotentHint": True,
    },
)
def get_domain_guide() -> str:
    return DOMAIN_GUIDE
```

Некоторые MCP-клиенты работают только с tools и не умеют читать Resources. Для таких клиентов FastMCP может представить Resources как инструменты:

```python
from fastmcp.server.transforms import ResourcesAsTools

from order_mcp.server import mcp


mcp.add_transform(ResourcesAsTools(mcp))
```

Transform добавит `list_resources` и `read_resource`. Не включайте его без необходимости: дополнительные инструменты увеличивают tool surface. Сначала проверьте целевые MCP-клиенты.

## 10. Поиск по доменной документации

Если документация большая, добавьте поиск, чтобы агент не загружал весь справочник.

```python
from typing import Annotated

from mcp.types import ToolAnnotations
from pydantic import Field

from order_mcp.server import mcp


DOMAIN_SECTIONS = {
    "cancellation": "Cancellation preserves audit history ...",
    "money": "Amounts are represented in integer minor units ...",
    "fulfillment": "One order can have several fulfillments ...",
}


@mcp.tool(
    tags={"documentation"},
    annotations=ToolAnnotations(
        title="Search domain documentation",
        readOnlyHint=True,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def search_domain_docs(
    query: Annotated[
        str,
        Field(
            description="One concrete domain concept or workflow to look up.",
            min_length=2,
            max_length=200,
        ),
    ],
) -> dict[str, str]:
    """Return documentation for one concrete domain question.

    Use this when server instructions and tool descriptions are insufficient.
    Prefer a focused query such as `order cancellation eligibility` instead of
    a broad request such as `tell me everything about orders`.
    """
    normalized_query = query.casefold()
    matches = {
        key: text
        for key, text in DOMAIN_SECTIONS.items()
        if key in normalized_query
    }
    return matches
```

В реальном проекте поиск может использовать полнотекстовый индекс или embeddings. Tool contract при этом должен оставаться простым.

## 11. Бизнес-правила должны проверяться в коде

Инструкция может сказать агенту вызвать `list_allowed_transitions`, но mutating tool всё равно обязан повторно проверить переход.

```python
from typing import Annotated

from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from order_mcp.server import mcp


class CancellationResult(BaseModel):
    order_id: str
    previous_status: str
    current_status: str


@mcp.tool(
    tags={"orders"},
    annotations=ToolAnnotations(
        title="Cancel order",
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def cancel_order(
    order_id: Annotated[
        str,
        Field(description="Canonical order ID returned by an order read tool."),
    ],
    reason: Annotated[
        str,
        Field(description="User-provided cancellation reason.", min_length=3),
    ],
) -> CancellationResult:
    """Cancel an eligible order while preserving its audit history.

    Before this call, read the order and its allowed transitions. This tool
    independently checks authorization and eligibility again. Do not use it
    to delete test data or to process returns for shipped orders.
    """
    current_status = "processing"  # Получить из application/service слоя.
    allowed_actions = {"cancel"}   # Рассчитать на сервере заново.

    if "cancel" not in allowed_actions:
        raise ValueError(
            f"Order {order_id} cannot be cancelled from status "
            f"{current_status}. Use the returns workflow if the order shipped."
        )

    # Выполнить изменение через application/service слой.
    return CancellationResult(
        order_id=order_id,
        previous_status=current_status,
        current_status="cancelled",
    )
```

Не доверяйте `allowed_actions`, переданному моделью. Сервер должен получать состояние из собственной базы или API и вычислять допустимость операции заново.

## 12. Тестирование

### Проверка установленной версии

FastMCP 4 на момент подготовки документа распространяется как prerelease, поэтому версию нужно зафиксировать явно.

```bash
fastmcp version
```

В dependency-файле используйте точную версию, принятую в проекте, например:

```text
fastmcp==4.0.0b3
```

Перед обновлением beta-версии прочитайте changelog и прогоните все тесты.

### Быстрая проверка метаданных

```bash
fastmcp inspect src/order_mcp/server.py:mcp
```

В выводе должны присутствовать:

- имя сервера;
- версия сервера;
- непустые instructions;
- ожидаемые tools;
- Resource `domain://guide`.

Для ручной проверки через Inspector:

```bash
fastmcp dev inspector src/order_mcp/server.py:mcp
```

### Автоматический тест передачи instructions

```python
import pytest
from fastmcp import Client

from order_mcp.server import mcp


@pytest.mark.anyio
async def test_server_exposes_domain_instructions() -> None:
    async with Client(mcp, mode="auto") as client:
        assert client.instructions is not None
        assert "Acme order-management domain" in client.instructions
        assert "`search_orders`" in client.instructions
        assert "Never invent canonical IDs" in client.instructions
```

### Проверка синхронизации instructions и tools

```python
import pytest
from fastmcp import Client

from order_mcp.instructions import instruction_tool_names
from order_mcp.server import mcp
from order_mcp.settings import settings


@pytest.mark.anyio
async def test_instruction_tool_names_exist() -> None:
    async with Client(mcp, mode="auto") as client:
        instructions = client.instructions or ""
        tools = await client.list_tools()
        tool_names = {tool.name for tool in tools}

        expected_names = instruction_tool_names(set(settings.enabled_features))

        assert expected_names <= tool_names

        # Дополнительная защита от ошибки в реестре: каждое ожидаемое имя
        # действительно упомянуто в сгенерированном тексте.
        for tool_name in expected_names:
            assert f"`{tool_name}`" in instructions
```

Явный реестр нужно обновлять в том же pull request, где меняются instructions. Он не позволяет тесту перепутать имена tools с параметрами (`order_id`) или доменными значениями (`cancel`).

### Проверка описаний инструментов

```python
import pytest
from fastmcp import Client

from order_mcp.server import mcp


@pytest.mark.anyio
async def test_order_tools_have_actionable_descriptions() -> None:
    async with Client(mcp, mode="auto") as client:
        tools = {tool.name: tool for tool in await client.list_tools()}

        assert "Use this before `get_order`" in tools["search_orders"].description
        assert "Do not use this tool" in tools["get_order"].description
        assert tools["search_orders"].inputSchema["properties"]["query"]["description"]
```

### Обязательные сценарии интеграционных тестов

Проверьте минимум:

1. Поиск возвращает несколько заказов — сервер не выбирает один молча.
2. Передан неизвестный `order_id` — возвращается понятная ошибка.
3. Отмена недопустима в текущем статусе — операция отклоняется сервером.
4. Пользователь не имеет разрешения — операция отклоняется независимо от instructions.
5. Отключён feature `refunds` — refund tools отсутствуют и не упоминаются в instructions.
6. Resource `domain://guide` доступен и имеет MIME type `text/markdown`.
7. Инструкции видны во всех реально поддерживаемых MCP-host, а не только в тестовом FastMCP Client.

## 13. Порядок выполнения задачи

Разработчик должен выполнять работу в таком порядке:

1. Составить список предметных сущностей и неоднозначных терминов.
2. Составить таблицу пользовательское намерение → первый tool.
3. Найти обязательные цепочки из нескольких tools.
4. Отделить текстовые рекомендации от правил, которые сервер обязан проверять.
5. Создать `instructions.py` и `build_instructions()`.
6. Передать результат в `FastMCP(..., instructions=...)`.
7. Переписать docstrings инструментов по шаблону из раздела 8.
8. Добавить описания всех параметров через `Annotated` и `Field`.
9. Добавить корректные `ToolAnnotations`.
10. Добавить `get_actor_context`.
11. Вынести длинную документацию в Resources.
12. При необходимости добавить `search_domain_docs`.
13. Добавить серверные проверки бизнес-правил.
14. Написать тесты metadata, tool schemas и бизнес-ограничений.
15. Проверить сервер через `fastmcp inspect` и целевые MCP-host.

## 14. Definition of Done

Задача выполнена, если:

- `fastmcp inspect` показывает непустые server instructions;
- инструкции короче полной доменной документации и содержат только правила маршрутизации;
- в instructions нет имён отключённых tools;
- каждый публичный параметр имеет понятное описание;
- каждый tool объясняет условия применения и необходимые соседние вызовы;
- read-only и destructive tools правильно аннотированы;
- динамический пользовательский контекст не хранится в instructions;
- подробная документация доступна как Resource или через поисковый tool;
- авторизация и переходы состояния проверяются в Python-коде;
- автоматические тесты проходят;
- инструкции фактически видны модели во всех поддерживаемых MCP-клиентах.

## 15. Ссылки на документацию

- [FastMCP Server](https://gofastmcp.com/servers/server)
- [FastMCP Tools](https://gofastmcp.com/servers/tools)
- [FastMCP Resources](https://gofastmcp.com/servers/resources)
- [FastMCP Resources as Tools](https://gofastmcp.com/servers/transforms/resources-as-tools)
- [FastMCP Client](https://gofastmcp.com/clients/client)
- [FastMCP Inspector](https://gofastmcp.com/cli/inspecting)
- [FastMCP HTTP deployment](https://gofastmcp.com/deployment/http)

