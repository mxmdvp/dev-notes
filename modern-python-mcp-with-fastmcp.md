# Building a Modern Python MCP Server with FastMCP

> A practical, production-minded guide for junior Python developers  
> Updated: 2026-08-26  
> Main examples: Python 3.11+ and `fastmcp==4.0.0b3` (beta)

## What you will learn

By the end of this guide, you will understand:

- what MCP is and what FastMCP does for you;
- when to expose a tool, resource, resource template, or prompt;
- how to design an LLM-friendly interface instead of blindly copying a REST API;
- how Python type hints and Pydantic become MCP schemas;
- how to build, run, inspect, and test a complete server;
- how to use async I/O, lifespan-managed connections, logging, progress, and errors;
- how to choose between STDIO and Streamable HTTP;
- how to secure and deploy a remote MCP server;
- how FastMCP 4 serves both modern sessionless and older handshake-era clients;
- which FastMCP 4 features currently work with Qwen Code;
- what to check before calling the server production-ready.

The worked example is a category-tree server. It is deliberately realistic: several trees exist, each can contain thousands of categories, and clients must navigate or search without loading the entire hierarchy into an LLM context.

The complete example and its tests were executed against Python 3.12 and `fastmcp==4.0.0b3` while this guide was prepared.

## 1. The mental model

MCP, the Model Context Protocol, is a standard way for an AI application to discover and call capabilities supplied by another process or service. MCP does not decide how an LLM reasons. It standardizes the boundary between the AI application and your code.

```mermaid
flowchart TD
    U["User"] --> H["MCP host: AI application"]
    H --> C["MCP client connection"]
    C --> S["Your FastMCP server"]
    S --> B["Database, REST API, files, services"]
```

The participants are:

- **Host**: the AI application the user interacts with.
- **Client**: the protocol connection created by the host for a particular MCP server.
- **Server**: your process exposing tools, resources, and prompts.
- **Backend**: the database or API where the real domain logic and data usually live.

FastMCP is a Python framework around the protocol. You write normal typed functions; FastMCP generates JSON Schemas, validates inputs and outputs, serializes results, runs transports, and provides client, authentication, middleware, and testing utilities. See the official [FastMCP overview](https://gofastmcp.com/getting-started/welcome) and [MCP architecture overview](https://modelcontextprotocol.io/docs/2026-07-28/learn/architecture).

### 1.1 Tools, resources, and prompts are not interchangeable

| Primitive | Think of it as | Usually controlled by | Good examples |
| --- | --- | --- | --- |
| Tool | An operation with typed arguments | The model | Search, calculate, create, update, start a job |
| Resource | Readable context with a URI | The host/application | Schema, configuration, a known document, a small catalog index |
| Resource template | A parameterized readable URI | The host/application | `catalog://trees/{tree_id}/categories/{category_id}` |
| Prompt | A reusable message/workflow template | The user | “Review this category”, “Prepare an incident analysis” |

The protocol describes tools as model-controlled, resources as application-driven, and prompts as user-controlled. A host may present them differently, and some clients support only a subset. Read the official MCP pages for [tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools), [resources](https://modelcontextprotocol.io/specification/2026-07-28/server/resources), and [prompts](https://modelcontextprotocol.io/specification/2026-07-28/server/prompts).

Use these rules of thumb:

- If arguments choose an action or perform a query, prefer a **tool**.
- If a stable URI identifies passive, read-only context, prefer a **resource**.
- If the URI needs variables, use a **resource template**.
- If the output is a message or workflow the user deliberately selects, use a **prompt**.
- When client support is uncertain, expose critical functionality as tools first. Tools have the widest practical support.

### 1.2 MCP is not your business layer

Keep this separation:

```text
MCP adapter -> application/service layer -> repository/API client -> backend
```

The MCP function should validate protocol-facing input, call domain code, translate domain errors into useful MCP errors, and return a compact result. It should not become a second copy of all your business rules.

## 2. Why this guide uses FastMCP 4

At the time of writing, FastMCP 4 is available as the `4.0.0b3` prerelease. This guide deliberately uses it because it is the current FastMCP architecture and supports the MCP `2026-07-28` protocol while continuing to serve older clients.

Pin it exactly:

```toml
fastmcp == 4.0.0b3
```

Do not silently turn that into `fastmcp>=4` or an unbounded prerelease range. FastMCP 4 is still beta, and FastMCP’s release policy permits some breaking changes as the protocol evolves. Commit `uv.lock`, review release notes before every upgrade, and keep a tested rollback version.

### 2.1 What FastMCP 4 changes

FastMCP 4 is built on the MCP Python SDK v2. Its most important changes are:

- one server can negotiate both the modern sessionless `2026-07-28` era and earlier handshake/session eras;
- Python protocol-object fields are now snake_case, such as `mime_type`, `input_schema`, `structured_content`, and `is_error`;
- tools can implement modern multi-round-trip input through `InputRequiredResult`;
- application state can be explicit through `UserSession` or `SessionId` instead of relying on a transport session;
- background work is supplied by the separately installed tasks extension;
- extensions, response caching, routing headers, and enterprise identity have first-class APIs;
- server-initiated `ctx.sample()`, `ctx.sample_step()`, and `ctx.list_roots()` are removed;
- legacy `ctx.elicit()` works only on handshake-era connections; modern connections use a returned input request instead.

Most ordinary `@mcp.tool`, `@mcp.resource`, `@mcp.prompt`, `Context`, authentication, and in-memory client code remains familiar. The official [What’s New in FastMCP 4](https://gofastmcp.com/getting-started/whats-new) and [FastMCP 3 upgrade guide](https://gofastmcp.com/getting-started/upgrading/from-fastmcp-3) explain the full compatibility boundary.

### 2.2 Server version and client capability are different

Installing FastMCP 4 does not upgrade the MCP host that connects to it. FastMCP negotiates the best protocol both sides support:

```mermaid
flowchart TD
    C{"Client capability"}
    C -->|"MCP 2026-07-28"| M["Modern sessionless path"]
    C -->|"Earlier MCP"| L["Handshake compatibility path"]
    M --> S["Same FastMCP 4 server"]
    L --> S
```

Therefore, expose your essential functionality through broadly supported tools, resources, and prompts. Treat MRTR, Apps/UI, tasks, cache hints, and other extensions as capability-negotiated enhancements rather than mandatory behavior unless you control every client.

### 2.3 Qwen Code compatibility

Qwen Code supports ordinary MCP tool discovery and calls, resources, prompts, STDIO, SSE, and Streamable HTTP. However, as of 2026-08-26, its current client is not yet compatible with the new MCP `2026-07-28` feature set. The work is tracked in [Qwen Code issue #8968](https://github.com/QwenLM/qwen-code/issues/8968).

| Capability | FastMCP 4 server | Qwen Code currently |
| --- | --- | --- |
| Standard tools | Yes | Yes |
| Resources and prompts | Yes | Yes, although tools are its primary interface |
| STDIO and Streamable HTTP | Yes | Yes |
| Older handshake-era MCP | Yes | Yes |
| Sessionless `2026-07-28` | Yes | No |
| `InputRequiredResult` / MRTR | Yes | No |
| MCP Apps/UI | Yes | No |
| Tasks and newer extensions | Yes, when installed/configured | Do not depend on them yet |

This is still a good combination for the category-tree server in this guide. Qwen Code connects through FastMCP 4’s compatibility path and can use `list_trees`, `get_tree_roots`, `get_subtree`, `get_category`, and `search_categories`. Do not make a v4-only interaction the only path to a required operation.

## 3. Design the MCP interface before writing code

The most important work is deciding what the model should see.

### 3.1 Design around user tasks, not backend endpoints

Suppose an existing backend has these endpoints:

- `GET /tree-list`
- `GET /tree/{id}`
- `GET /tree/{id}/category/{category_id}`

A mechanical conversion might expose three tools with the same names. That is easy but often poor for an LLM. If `get_tree` returns thousands of categories, every call is expensive, slow, and likely to bury the relevant data.

A better MCP surface is:

| Capability | Purpose |
| --- | --- |
| `list_trees` | Discover valid tree IDs and names |
| `get_tree_roots` | Start navigation with only top-level categories |
| `get_subtree` | Expand a chosen parent with bounded depth and size |
| `get_category` | Fetch detailed data only for one chosen category |
| `search_categories` | Find a category without walking the hierarchy |
| `catalog://trees` | Small resource index a host may offer for selection |
| Category resource template | Read one category by stable URI |

This is progressive disclosure: return the smallest useful view, then let the caller request detail.

FastMCP’s own [FastAPI integration guide](https://gofastmcp.com/integrations/fastapi) explicitly warns that curated MCP interfaces usually work better than mirroring a complex OpenAPI surface.

### 3.2 Tool design checklist

Each tool should have:

- one clear responsibility;
- a specific name, usually a verb plus noun;
- a description that says when to use it;
- typed parameters with descriptions, bounds, defaults, and enums;
- a predictable, structured return type;
- bounded response size;
- useful, recoverable error messages;
- correct read-only, destructive, idempotent, and open-world hints;
- explicit authorization for sensitive operations.

Avoid:

- generic tools such as `execute`, `request`, or `manage_data`;
- one tool containing an `action: str` switch for unrelated operations;
- raw SQL or arbitrary shell tools unless the product genuinely requires them and provides strong isolation;
- unbounded `list_all_*` responses;
- dozens of optional parameters describing many different modes;
- asking the LLM to supply user identity, authorization scope, credentials, or tenant ID when the server can derive them from trusted request context.

### 3.3 Read and write operations should look different

Prefer separate tools:

```text
get_category(...)       # read only
rename_category(...)    # writes
move_category(...)      # writes and may have wide impact
delete_category(...)    # destructive
```

This makes permissions, confirmation UI, audit logging, retries, and tool annotations much clearer. Do not hide destructive behavior inside a vague `update_category` tool if you can expose a safer, narrower operation.

For write tools, consider a two-step workflow:

1. `preview_category_move(...)` returns affected records and warnings.
2. `apply_category_move(..., expected_version=...)` performs the mutation.

Use an idempotency key for operations that might be retried, and optimistic concurrency (`expected_version`, ETag, or equivalent) to prevent lost updates.

## 4. Create the project

This guide uses [uv](https://docs.astral.sh/uv/) for Python and dependency management.

```bash
mkdir category-mcp
cd category-mcp
uv init --package
```

Because FastMCP 4 is a prerelease and `fastmcp-slim` is a transitive prerelease dependency, declare both the direct pin and uv constraint in `pyproject.toml` rather than enabling prereleases for the whole dependency graph.

A useful small-project layout is:

```text
category-mcp/
├── pyproject.toml
├── src/
│   └── category_mcp/
│       ├── __init__.py
│       └── server.py
└── tests/
    └── test_server.py
```

Use this `pyproject.toml` as a baseline:

```toml
[project]
name = "category-mcp"
version = "0.1.0"
description = "MCP server for navigating category trees"
requires-python = ">=3.11"
dependencies = [
    "fastmcp==4.0.0b3",
]

[project.scripts]
category-mcp = "category_mcp.server:main"

[dependency-groups]
dev = [
    "pytest>=8,<9",
    "pytest-asyncio>=0.24,<2",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.uv]
constraint-dependencies = [
    "fastmcp-slim==4.0.0b3",
]
```

Then resolve and install the exact graph:

```bash
uv lock
uv sync
```

FastMCP 4 requires Pydantic 2.12 or newer. If you mount it in FastAPI, use a FastAPI version compatible with Starlette 1.x; the FastMCP upgrade guide identifies FastAPI 0.133.0 as the first version accepting that dependency floor.

Run these checks after creating the environment:

```bash
uv run fastmcp version
uv run python -c "from fastmcp import FastMCP; print('FastMCP import works')"
```

## 5. Your first server

Create `src/category_mcp/server.py`:

```python
from fastmcp import FastMCP

mcp = FastMCP(
    name="Category Catalog",
    instructions="Use list_trees before requesting categories when the tree is unknown.",
)


@mcp.tool
def list_trees() -> list[dict[str, str]]:
    """List category trees available to this server."""
    return [
        {"id": "products", "name": "Product taxonomy"},
        {"id": "services", "name": "Service taxonomy"},
    ]


def main() -> None:
    mcp.run()  # STDIO by default


if __name__ == "__main__":
    main()
```

Run it:

```bash
uv run category-mcp
```

The process appears to wait because an STDIO MCP server is waiting for protocol messages on standard input. That is normal. Stop it with `Ctrl+C`.

You can also let the FastMCP CLI import the `mcp` object:

```bash
uv run fastmcp run src/category_mcp/server.py
```

Do not print ordinary messages to stdout in STDIO mode. Stdout carries protocol messages, so stray `print()` output can corrupt the connection. Use Python logging directed to stderr or MCP context logging.

## 6. Complete worked server

Replace `server.py` with the following example. It includes typed models, bounded navigation, structured output, a resource, a resource template, a prompt, logging, useful errors, and behavior annotations.

```python
from typing import Annotated, Literal

from fastmcp import FastMCP
from fastmcp.dependencies import CurrentContext
from fastmcp.exceptions import ToolError
from fastmcp.server.context import Context
from pydantic import BaseModel, Field


class TreeSummary(BaseModel):
    id: str
    name: str
    code: str


class CategorySummary(BaseModel):
    id: str
    name: str
    code: str
    parent_id: str | None = None


class CategoryDetails(CategorySummary):
    description: str | None = None
    attributes: dict[str, str] = Field(default_factory=dict)


class CategoryPage(BaseModel):
    tree_id: str
    parent_category_id: str | None
    items: list[CategorySummary]
    returned: int
    has_more: bool


class SearchResponse(BaseModel):
    tree_id: str
    query: str
    items: list[CategorySummary]


TREES = {
    "products": TreeSummary(
        id="products", name="Product taxonomy", code="PRODUCTS"
    ),
    "services": TreeSummary(
        id="services", name="Service taxonomy", code="SERVICES"
    ),
}

CATEGORIES = {
    "products": {
        "electronics": CategoryDetails(
            id="electronics",
            name="Electronics",
            code="ELEC",
            description="Electronic products",
        ),
        "phones": CategoryDetails(
            id="phones",
            name="Mobile phones",
            code="PHONES",
            parent_id="electronics",
            attributes={"warranty": "required"},
        ),
        "laptops": CategoryDetails(
            id="laptops",
            name="Laptops",
            code="LAPTOPS",
            parent_id="electronics",
        ),
    },
    "services": {
        "delivery": CategoryDetails(
            id="delivery",
            name="Delivery",
            code="DELIVERY",
            description="Delivery services",
        )
    },
}


mcp = FastMCP(
    name="Category Catalog",
    instructions=(
        "Use list_trees first when the tree is unknown. "
        "Use get_tree_roots or get_subtree to navigate. "
        "Use get_category only when full details are needed."
    ),
    mask_error_details=True,
)

READ_ONLY = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


def require_tree(tree_id: str) -> dict[str, CategoryDetails]:
    categories = CATEGORIES.get(tree_id)
    if categories is None:
        valid = ", ".join(sorted(TREES))
        raise ToolError(
            f"Unknown tree_id '{tree_id}'. Valid values: {valid}."
        )
    return categories


@mcp.tool(annotations=READ_ONLY)
def list_trees() -> list[TreeSummary]:
    """List category trees available to this server."""
    return list(TREES.values())


@mcp.tool(annotations=READ_ONLY)
def get_tree_roots(tree_id: str) -> CategoryPage:
    """Return only top-level categories for one tree.

    Args:
        tree_id: Exact tree ID returned by list_trees.
    """
    categories = require_tree(tree_id)
    items = [
        category
        for category in categories.values()
        if category.parent_id is None
    ]
    summaries = [CategorySummary(**item.model_dump()) for item in items]
    return CategoryPage(
        tree_id=tree_id,
        parent_category_id=None,
        items=summaries,
        returned=len(summaries),
        has_more=False,
    )


@mcp.tool(annotations=READ_ONLY)
def get_subtree(
    tree_id: str,
    parent_category_id: str,
    depth: Annotated[
        int, Field(ge=1, le=3, description="Levels to traverse")
    ] = 1,
    limit: Annotated[
        int,
        Field(ge=1, le=100, description="Maximum categories to return"),
    ] = 50,
) -> CategoryPage:
    """Return descendants below one parent, with bounded depth and size."""
    categories = require_tree(tree_id)
    if parent_category_id not in categories:
        raise ToolError(
            f"Category '{parent_category_id}' does not exist "
            f"in tree '{tree_id}'."
        )

    frontier = [parent_category_id]
    found: list[CategoryDetails] = []
    for _ in range(depth):
        next_frontier: list[str] = []
        for parent_id in frontier:
            children = [
                item
                for item in categories.values()
                if item.parent_id == parent_id
            ]
            found.extend(children)
            next_frontier.extend(item.id for item in children)
        frontier = next_frontier

    page = found[:limit]
    return CategoryPage(
        tree_id=tree_id,
        parent_category_id=parent_category_id,
        items=[CategorySummary(**item.model_dump()) for item in page],
        returned=len(page),
        has_more=len(found) > limit,
    )


@mcp.tool(annotations=READ_ONLY)
def get_category(tree_id: str, category_id: str) -> CategoryDetails:
    """Get full details for one category.

    Args:
        tree_id: Exact tree ID returned by list_trees.
        category_id: Exact ID returned by navigation or search tools.
    """
    categories = require_tree(tree_id)
    category = categories.get(category_id)
    if category is None:
        raise ToolError(
            f"Category '{category_id}' does not exist in tree '{tree_id}'."
        )
    return category


@mcp.tool(annotations=READ_ONLY)
async def search_categories(
    tree_id: str,
    query: Annotated[str, Field(min_length=2, max_length=100)],
    limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ctx: Context = CurrentContext(),
) -> SearchResponse:
    """Search category names and codes within one tree."""
    await ctx.info(f"Searching tree {tree_id}")
    categories = require_tree(tree_id)
    needle = query.casefold()
    matches = [
        item
        for item in categories.values()
        if needle in item.name.casefold()
        or needle in item.code.casefold()
    ][:limit]
    return SearchResponse(
        tree_id=tree_id,
        query=query,
        items=[CategorySummary(**item.model_dump()) for item in matches],
    )


@mcp.resource("catalog://trees", mime_type="application/json")
def trees_resource() -> list[dict[str, str]]:
    """Small, stable index of available category trees."""
    return [tree.model_dump() for tree in TREES.values()]


@mcp.resource(
    "catalog://trees/{tree_id}/categories/{category_id}",
    mime_type="application/json",
)
def category_resource(tree_id: str, category_id: str) -> dict:
    """Details for a category identified by tree and category IDs."""
    return get_category(tree_id, category_id).model_dump()


@mcp.prompt
def investigate_category(
    tree_id: str,
    category_id: str,
    focus: Literal["quality", "attributes", "placement"] = "quality",
) -> str:
    """Create a reusable workflow for investigating a category."""
    return (
        f"Investigate category '{category_id}' in tree '{tree_id}', "
        f"focusing on {focus}. Read its category resource, inspect its "
        "parent and children when relevant, then report findings, "
        "uncertainties, and recommended next steps."
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
```

In a real project, replace the in-memory dictionaries with a service/repository that calls your backend. Keep the MCP signatures and response models just as deliberate.

## 7. Understand what FastMCP generated

### 7.1 Function signatures become input schemas

This Python parameter:

```python
limit: Annotated[int, Field(ge=1, le=50)] = 20
```

communicates four things:

- the value must be an integer;
- it is optional because it has a default;
- the valid range is 1 through 50;
- the default is 20.

FastMCP converts that information into JSON Schema and validates incoming calls before your function runs.

Use:

- `Literal[...]` or an `Enum` for a small fixed choice;
- `Annotated[..., Field(description=..., ge=..., max_length=...)]` for constraints;
- Pydantic `BaseModel` for structured nested input and output;
- normal Python defaults for optional parameters;
- `T | None` only when `null` is truly meaningful.

Do not use `*args` or `**kwargs` in MCP component functions. FastMCP cannot produce a complete schema for arbitrary arguments.

### 7.2 Docstrings are part of the model interface

The LLM sees component and parameter descriptions, not your implementation. Treat docstrings like public API documentation.

Weak:

```python
def get_data(id: str):
    """Gets data."""
```

Better:

```python
def get_category(tree_id: str, category_id: str) -> CategoryDetails:
    """Get full details for one category.

    Use this after navigation or search has identified one category.

    Args:
        tree_id: Exact tree ID returned by list_trees.
        category_id: Exact category ID returned by navigation or search.
    """
```

Descriptions should explain when to call the tool, valid identifiers, important limits, side effects, and what the result contains. Do not waste tokens restating obvious Python types.

### 7.3 Return models produce structured output

Pydantic return models let FastMCP create and validate an output schema. On the wire, clients receive machine-readable `structuredContent` plus traditional content for compatibility; in FastMCP 4 Python code, read it as `result.structured_content`. This is much more reliable than returning prose such as:

```text
I found three categories. The first one is...
```

Prefer stable objects:

```json
{
  "tree_id": "products",
  "items": [
    {"id": "phones", "name": "Mobile phones", "code": "PHONES"}
  ],
  "returned": 1,
  "has_more": false
}
```

Keep field names consistent across tools. If one tool returns `category_id`, do not return the same concept as `idCategory` elsewhere.

### 7.4 Tool annotations are hints, not enforcement

The example tells clients that read tools are read-only, non-destructive, idempotent, and closed-world. Clients may use these hints for UI and confirmation decisions, but the MCP specification says clients must not blindly trust annotations from untrusted servers.

Annotations never replace server-side authorization or backend permission checks.

## 8. Async code, dependencies, and lifecycle

### 8.1 When to use `def` and `async def`

Use `async def` when the tool awaits async I/O, such as:

- `httpx.AsyncClient` requests;
- an async database driver;
- async file or object-storage APIs;
- queues or other network services.

Use normal `def` for small calculations or synchronous libraries. FastMCP normally dispatches synchronous tools without blocking the main event loop. Async I/O is still more efficient at high concurrency.

Never call blocking `requests.get()` or a synchronous database driver directly inside `async def`; it blocks the event loop. Use an async library, or keep the whole tool synchronous so FastMCP can dispatch it appropriately.

### 8.2 Reuse connections with a lifespan

Do not create a new HTTP client or database pool for every tool call. Create shared infrastructure once at startup and close it at shutdown.

```python
import os

import httpx
from fastmcp import FastMCP
from fastmcp.dependencies import CurrentContext
from fastmcp.server.context import Context
from fastmcp.server.lifespan import lifespan


@lifespan
async def app_lifespan(server):
    timeout = httpx.Timeout(10.0, connect=3.0)
    async with httpx.AsyncClient(
        base_url=os.environ["CATALOG_API_URL"],
        timeout=timeout,
    ) as api:
        yield {"catalog_api": api}


mcp = FastMCP("Category Catalog", lifespan=app_lifespan)


@mcp.tool
async def get_tree(tree_id: str, ctx: Context = CurrentContext()) -> dict:
    api: httpx.AsyncClient = ctx.lifespan_context["catalog_api"]
    response = await api.get(f"/trees/{tree_id}")
    response.raise_for_status()
    return response.json()
```

Use `try/finally` or an async context manager so cleanup still runs during cancellation or shutdown. Lifespans execute once per server process, not once per call.

### 8.3 Do not put user authorization in a global client

A shared client may safely contain a service base URL, timeout, TLS configuration, and connection pool. It must not permanently contain one user’s access token when the server handles multiple users.

Resolve the current identity/token per request, enforce authorization, and pass only the appropriate downstream credential. Otherwise one user’s credentials or tenant context can leak into another request.

## 9. Context: logging, progress, and request-scoped behavior

The modern FastMCP dependency form is:

```python
from fastmcp.dependencies import CurrentContext
from fastmcp.server.context import Context


@mcp.tool
async def rebuild_index(
    tree_id: str,
    ctx: Context = CurrentContext(),
) -> dict:
    await ctx.info(f"Rebuilding index for {tree_id}")

    for completed in range(1, 11):
        # Perform one chunk of work here.
        await ctx.report_progress(
            progress=completed,
            total=10,
            message=f"Completed chunk {completed} of 10",
        )

    return {"tree_id": tree_id, "status": "completed"}
```

Context dependencies are excluded from the tool schema, so the LLM does not supply them.

Use context for:

- client-visible debug, info, warning, and error messages;
- progress for long-running operations;
- request metadata and request-scoped state;
- reading registered resources or prompts from within server code;
- eliciting structured user input when the connected client supports it.

Do not rely on every MCP host displaying logs, progress, prompts, resources, or elicitation in the same way. Test against the actual clients you plan to support and provide a non-interactive fallback when it matters.

### 9.1 Request state is not persistent session state

In the modern protocol, each request is independent. Values stored with `ctx.set_state()` are available only while that request is being processed. They do not become conversation memory and are not available to the next tool call.

When an authenticated application genuinely needs state across calls, FastMCP 4 provides explicit session dependencies:

```python
from fastmcp import FastMCP
from fastmcp.server.sessions import UserSession

mcp = FastMCP("Category Catalog")


@mcp.tool
async def remember_active_tree(
    tree_id: str,
    session: UserSession,
) -> dict[str, str]:
    await session.set("active_tree_id", tree_id)
    return {"active_tree_id": tree_id}
```

`UserSession` is injected and does not appear in the tool schema. For authenticated HTTP requests, it is bound to the caller’s identity. A production multi-replica deployment needs an appropriate shared store rather than process-local persistence.

Do not add server-side memory merely because the model sometimes forgets a tree ID. Explicit parameters generally produce more predictable, auditable behavior. Use persistent session state only when the product actually needs it.

### 9.2 Interactive tools differ by protocol era

FastMCP 4 supports two incompatible interaction shapes:

| Interaction | Protocol era | How it works |
| --- | --- | --- |
| `await ctx.elicit(..., response_type=...)` | Handshake-era MCP | The running tool calls back into the connected client |
| Return `InputRequiredResult` | MCP `2026-07-28` | The request finishes; the client collects input and calls the tool again with responses |

The second form is called a multi-round-trip request, or MRTR. It is better suited to sessionless HTTP because the server does not keep one request open while waiting for a human. In a multi-replica deployment, configure FastMCP’s request-state security with the same secret key on every replica so a later round can be verified anywhere.

Do not use `ctx.elicit()` as if it were transport-independent: it raises on modern `2026-07-28` connections. Conversely, an `InputRequiredResult` requires a modern client that understands MRTR.

For the category server and Qwen Code, prefer an explicit portable workflow:

1. `preview_category_move(...)` returns the planned change and warnings.
2. The host/user reviews it.
3. `apply_category_move(..., expected_version=...)` performs the write.

Qwen Code does not currently support MRTR, so this two-tool design works more reliably than making `InputRequiredResult` mandatory. See FastMCP’s [elicitation documentation](https://gofastmcp.com/servers/elicitation) before adding protocol-specific interaction.

### 9.3 Removed server-to-client calls

FastMCP 4 removes `ctx.sample()`, `ctx.sample_step()`, and `ctx.list_roots()`. The modern sessionless protocol has no persistent server-to-client backchannel for these calls.

- If your server owns an LLM API key, call that model directly as an ordinary backend dependency.
- If using the caller’s model is essential, use a modern MRTR sampling request and require a compatible client.
- If neither is acceptable, keep that capability outside the server or remain on a compatible older stack until the target client supports the replacement.

## 10. Errors that an LLM can recover from

There are two broad error classes:

1. **Expected domain/tool errors**: unknown ID, invalid state transition, conflict, or missing prerequisite. The model may be able to correct the call.
2. **Unexpected internal errors**: programming bugs, database outages, secrets in an exception, or broken dependencies. Details belong in server logs, not necessarily in the model context.

Use `ToolError` for an expected, safe-to-show failure:

```python
from fastmcp.exceptions import ToolError


def require_tree(tree_id: str) -> Tree:
    tree = repository.find_tree(tree_id)
    if tree is None:
        raise ToolError(
            f"Unknown tree_id '{tree_id}'. Call list_trees to obtain a valid ID."
        )
    return tree
```

A good recoverable error says:

- what was wrong;
- which argument caused it;
- what the caller should do next;
- which values are valid, if the list is small and non-sensitive.

Bad:

```text
500 Internal Server Error
```

Better:

```text
Category 'phone' does not exist in tree 'products'. Use search_categories to find its exact category_id.
```

For production, `mask_error_details=True` prevents unexpected exceptions from exposing implementation details. Log the full exception server-side with a request/correlation ID, and return a safe message to the client.

Do not catch every exception and return `{"error": "..."}` as a successful result. That makes errors indistinguishable from valid data and may violate the declared output schema. Use FastMCP’s error path for failures.

## 11. Test through MCP, not only as Python functions

Unit tests for repositories and services are useful, but they do not verify generated schemas, serialization, component names, resource URIs, or MCP error behavior. Add protocol-level tests using FastMCP’s in-memory client.

Create `tests/test_server.py`:

```python
import json

import pytest
from fastmcp import Client

from category_mcp.server import mcp


@pytest.fixture
async def client():
    async with Client(mcp) as connected:
        yield connected


async def test_lists_expected_components(client: Client):
    tools = await client.list_tools()
    resources = await client.list_resources()
    templates = await client.list_resource_templates()
    prompts = await client.list_prompts()

    assert {tool.name for tool in tools} == {
        "list_trees",
        "get_tree_roots",
        "get_subtree",
        "get_category",
        "search_categories",
    }
    assert {str(item.uri) for item in resources} == {"catalog://trees"}
    assert len(templates) == 1
    assert {prompt.name for prompt in prompts} == {
        "investigate_category"
    }


async def test_calls_tool_and_reads_resource(client: Client):
    result = await client.call_tool(
        "get_category",
        {"tree_id": "products", "category_id": "phones"},
    )
    resource = await client.read_resource(
        "catalog://trees/products/categories/phones"
    )

    assert result.structured_content["name"] == "Mobile phones"
    assert resource[0].mime_type == "application/json"
    payload = json.loads(resource[0].text)
    assert payload["attributes"]["warranty"] == "required"


async def test_bad_tree_returns_tool_error(client: Client):
    result = await client.call_tool(
        "get_tree_roots",
        {"tree_id": "missing"},
        raise_on_error=False,
    )

    assert result.is_error is True
    assert "Unknown tree_id" in result.content[0].text
```

Run:

```bash
uv run pytest -q
```

### 11.1 What to test

At minimum, cover:

- the exact tool, resource, template, and prompt catalog;
- generated names, descriptions, required parameters, enums, and bounds;
- normal structured output;
- empty results;
- boundary values for limits and depths;
- invalid IDs and expected domain errors;
- authorization filtering and direct-call denial;
- timeouts and downstream failures;
- resource MIME types and URI templates;
- write idempotency and concurrency conflicts;
- client-specific smoke tests for every supported host.

Snapshot testing tool schemas can be valuable because a seemingly harmless type-hint or docstring change can alter what the LLM sees. Review snapshot updates rather than accepting them automatically.

FastMCP 4 temporarily bridges common camelCase Python attributes to their new snake_case names, but each bridged read warns and the compatibility layer will eventually be removed. Test the native v4 API in CI:

```bash
FASTMCP_MCP_CAMELCASE_COMPAT=false uv run pytest -q
```

The official [FastMCP testing guide](https://gofastmcp.com/servers/testing) uses the same in-memory `Client` pattern.

## 12. Inspect and call the server during development

### 12.1 FastMCP CLI

Useful commands include:

```bash
# Show tools, and optionally other components.
uv run fastmcp list src/category_mcp/server.py --resources --prompts

# Call a tool without an LLM.
uv run fastmcp call \
  src/category_mcp/server.py \
  get_category \
  tree_id=products \
  category_id=phones

# Run over STDIO.
uv run fastmcp run src/category_mcp/server.py

# Run HTTP locally with reload.
uv run fastmcp run \
  src/category_mcp/server.py \
  --transport http \
  --host 127.0.0.1 \
  --port 8000 \
  --reload
```

Use `fastmcp --help` and subcommand help for the exact options installed with your pinned version. The current command set is documented in the [FastMCP CLI overview](https://gofastmcp.com/cli/overview) and [running servers guide](https://gofastmcp.com/cli/running).

### 12.2 MCP Inspector

FastMCP can start the official Inspector for a local server:

```bash
uv run fastmcp dev inspector src/category_mcp/server.py
```

Or invoke the reference Inspector directly. The current Inspector requires Node 22.19 or newer:

```bash
npx @modelcontextprotocol/inspector
```

The Inspector lets you inspect component schemas, call tools manually, read resources, get prompts, and view protocol traffic. It also offers browser, CLI, and terminal interfaces; see the official [MCP Inspector guide](https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector).

### 12.3 Test what the model actually chooses

Protocol tests prove correctness but not tool usability. Give a real host representative user requests and observe:

- Did the model select the correct tool?
- Did it choose a valid tree first?
- Did it misuse category names as IDs?
- Did it request the whole hierarchy unnecessarily?
- Did it notice `has_more`?
- Did it retry a write operation unsafely?
- Did it understand an error and recover?

If the model repeatedly makes the same mistake, improve names, descriptions, schemas, result shapes, or server instructions before adding more prompting around the host.

## 13. Choose and run a transport

| Transport | Use it for | Characteristics |
| --- | --- | --- |
| STDIO | Local desktop/CLI integration | Host launches one subprocess; no listening port; inherits local OS security |
| Streamable HTTP | Remote, shared service | Network endpoint, authentication, TLS, multi-client access, load balancing concerns |
| SSE | Legacy compatibility only | Deprecated/legacy; do not choose for a new server unless a client requires it |

Transport and protocol era are related but not identical. An HTTP endpoint can serve both modern sessionless requests and older handshake/session requests. FastMCP 4 negotiates the best mutual protocol rather than forcing every client onto `2026-07-28`.

### 13.1 STDIO

The default call is enough:

```python
if __name__ == "__main__":
    mcp.run()
```

Generic local MCP client configuration looks like this:

```json
{
  "mcpServers": {
    "category-catalog": {
      "command": "uv",
      "args": [
        "run",
        "--project",
        "/absolute/path/to/category-mcp",
        "category-mcp"
      ]
    }
  }
}
```

Use absolute paths because GUI applications may start with a different working directory and a smaller `PATH` than your terminal.

FastMCP also provides client-specific install commands. For example:

```bash
uv run fastmcp install claude-desktop \
  src/category_mcp/server.py \
  --project /absolute/path/to/category-mcp
```

Check the integration guide for the host you use; config location, supported primitives, environment handling, and restart behavior differ.

### 13.2 Direct HTTP for development or a simple service

```python
if __name__ == "__main__":
    mcp.run(
        transport="http",
        host="127.0.0.1",
        port=8000,
    )
```

The default endpoint is normally:

```text
http://127.0.0.1:8000/mcp
```

Bind to `127.0.0.1` during local development. Binding `0.0.0.0` exposes the server on network interfaces and must be a deliberate deployment decision.

For Qwen Code, Streamable HTTP configuration uses `httpUrl`:

```json
{
  "mcpServers": {
    "category-catalog": {
      "httpUrl": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

After restarting or reloading Qwen Code, check its MCP status and call `list_trees` and `get_subtree` as smoke tests. Qwen Code will currently negotiate an older MCP era with the FastMCP 4 server. That is expected; do not attempt to solve it by changing the server back to FastMCP 3.

### 13.3 ASGI for production control

Create `src/category_mcp/app.py`:

```python
from category_mcp.server import mcp

app = mcp.http_app()
```

Run it:

```bash
uv run uvicorn category_mcp.app:app \
  --host 0.0.0.0 \
  --port 8000
```

ASGI is useful when you need process-manager settings, middleware, custom routes, or integration into FastAPI/Starlette. If you mount the MCP app inside another ASGI app, pass the MCP app’s lifespan as shown in the official [HTTP deployment guide](https://gofastmcp.com/deployment/http); otherwise its session manager may not initialize.

### 13.4 Health route

For a standalone HTTP server:

```python
from starlette.requests import Request
from starlette.responses import JSONResponse


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})
```

Keep liveness cheap. Use a separate readiness check if you must verify a database or backend dependency, and bound its timeout.

### 13.5 Container baseline

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_NO_DEV=1

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY src ./src

USER 65532:65532

EXPOSE 8000

CMD ["uv", "run", "--no-sync", "uvicorn", \
     "category_mcp.app:app", "--host", "0.0.0.0", "--port", "8000"]
```

If `uvicorn` is not already a transitive, pinned dependency you intentionally rely on, add it explicitly to the project. Build with a locked dependency graph and run as a non-root user.

### 13.6 Multiple workers and horizontal scaling

Modern `2026-07-28` requests are sessionless: every request contains the protocol information required to route and handle it, so ordinary load balancing does not need connection affinity. Explicit application state must still use a shared store if it needs to survive process or replica changes.

Older clients can negotiate the handshake-era protocol and may still depend on transport sessions or backchannel behavior. You therefore need to test scaling with every client era you support.

For a server such as the read-only category catalog that does not depend on connection state, you can also enable stateless HTTP explicitly:

```python
app = mcp.http_app(stateless_http=True)
```

The same option is available when calling `mcp.run(transport="http", stateless_http=True)`. Do not add `--workers 4` merely because it looks production-like. First verify protocol negotiation, authentication, progress, interaction style, state storage, and client compatibility under load balancing. In particular, run a real Qwen Code smoke test because it currently uses the older compatibility path.

## 14. Authentication and authorization

Authentication answers **who is calling**. Authorization answers **what that caller may do**. You usually need both for remote HTTP.

### 14.1 STDIO and HTTP differ

- STDIO normally inherits trust from the local user/process environment. Pass secrets through environment variables or an OS secret store, not tool parameters.
- HTTP should use TLS and protocol-compatible OAuth/bearer-token authentication. Authentication support applies to HTTP transports, not STDIO.

The current MCP authorization specification is based on OAuth-style protected-resource discovery for HTTP. Review the official [MCP authorization specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) and FastMCP’s [authentication overview](https://gofastmcp.com/servers/auth/authentication) before implementing a public server.

### 14.2 Internal JWT verification example

If an existing identity provider or gateway issues JWTs, FastMCP can operate as a resource server:

```python
import os

from fastmcp import FastMCP
from fastmcp.server.auth import require_scopes
from fastmcp.server.auth.providers.jwt import JWTVerifier


auth = JWTVerifier(
    jwks_uri=os.environ["OIDC_JWKS_URI"],
    issuer=os.environ["OIDC_ISSUER"],
    audience="category-mcp",
    required_scopes=["catalog.read"],
)

mcp = FastMCP("Category Catalog", auth=auth)


@mcp.tool(auth=require_scopes("catalog.read"))
async def get_category(tree_id: str, category_id: str) -> dict:
    ...


@mcp.tool(
    auth=require_scopes("catalog.write"),
    annotations={
        "readOnlyHint": False,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def rename_category(
    tree_id: str,
    category_id: str,
    new_name: str,
    expected_version: int,
) -> dict:
    ...
```

Validate at least:

- cryptographic signature and allowed algorithm;
- issuer;
- audience for this MCP service;
- expiration and not-before times;
- required scopes/roles;
- tenant or organization claims when relevant.

Never merely decode a JWT without verifying it.

FastMCP also offers remote OAuth, OIDC proxy, OAuth proxy, and provider-specific integrations. Choose based on whether your identity provider supports dynamic client registration and MCP-compatible discovery. Token verification alone is often practical for controlled internal systems, but public clients may require the full discovery flow. See FastMCP’s [token verification guide](https://gofastmcp.com/servers/auth/token-verification).

### 14.3 Enforce permissions in more than the tool list

Hiding a write tool from `tools/list` improves discovery, but it is not sufficient security. A malicious client can still attempt a direct call.

Enforce authorization:

- when listing components;
- when directly calling or reading a component;
- inside or immediately before the backend operation;
- in the backend itself when feasible.

FastMCP component auth checks can both filter visibility and reject access. Backend authorization remains valuable as defense in depth, especially if the backend is reachable through paths other than MCP.

### 14.4 Do not let the model choose identity

This is unsafe:

```python
@mcp.tool
def update_category(user_id: str, is_admin: bool, ...):
    ...
```

The LLM controls those arguments. Derive identity, tenant, roles, and scopes from a validated token or trusted execution context instead.

### 14.5 Human confirmation and write safety

The MCP specification recommends keeping a human in the loop for tool execution, especially impactful operations. Your server cannot assume every host will ask for confirmation, so also build safety into the operation:

- narrow write tools;
- preview before apply;
- explicit target IDs;
- optimistic concurrency;
- idempotency keys;
- bounded scope;
- audit logs;
- soft deletion or recovery where possible;
- server-side authorization regardless of client UI.

## 15. Security checklist beyond login

MCP exposes capabilities to an LLM that processes untrusted text. Treat tool arguments, resource content, prompt arguments, backend responses, and retrieved documents as untrusted input.

### 15.1 Validate and constrain every boundary

- Use allowlists for operations, fields, paths, domains, and file types.
- Bound string length, collection size, depth, date range, and result count.
- Resolve and validate filesystem paths against an allowed root; block traversal.
- Parameterize database queries; never concatenate model text into SQL.
- Do not build shell commands from model input.
- Use outbound network allowlists and block private/link-local metadata addresses when fetching URLs.
- Set connect, read, write, and total timeouts.
- Limit response/body sizes.
- Rate-limit by user, client, tool, and tenant as appropriate.

### 15.2 Protect secrets

- Keep secrets in environment variables or a secret manager.
- Never include credentials in tool schemas, descriptions, errors, resources, prompts, or logs.
- Redact authorization headers and tokens in tracing.
- Avoid static per-user tokens in global shared clients.
- Rotate keys and support revocation.
- Use short-lived, audience-bound downstream credentials when possible.

### 15.3 Prevent token passthrough mistakes

Do not accept any token that happens to work against a downstream API and blindly relay it. Validate that a token was issued for your MCP resource and perform a deliberate token exchange/on-behalf-of flow when the downstream service needs a different audience. Blind passthrough can create confused-deputy problems and bypass downstream controls.

### 15.4 HTTP protections

- Terminate TLS with a trusted certificate.
- Validate `Origin` and `Host` according to your deployment.
- Bind local development servers to loopback.
- Configure allowed proxy headers only for trusted reverse proxies.
- Keep OAuth discovery routes reachable at their required well-known paths.
- Apply CORS only when a browser client genuinely requires it; CORS is not authentication.
- Patch FastMCP and its auth dependencies promptly after reviewing release notes.

The current Streamable HTTP specification requires Origin validation and recommends authentication; see [Streamable HTTP security](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http). The official [MCP security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices) cover confused-deputy attacks, redirect security, audience validation, SSRF, and scope minimization in detail.

## 16. Integrate an existing FastAPI or OpenAPI service

FastMCP can bootstrap an MCP server from FastAPI:

```python
from fastmcp import FastMCP

from my_api import app

mcp = FastMCP.from_fastapi(app=app, name="Catalog MCP")
```

This is useful for:

- a prototype;
- a small, already-curated API;
- checking how existing operation schemas translate;
- bootstrapping before replacing weak endpoints with purpose-built tools.

It is usually not the final design for a large API. A generated surface can have too many tools, mechanical names, overly complex request models, backend-oriented errors, and operations that are unsafe or confusing for a model.

If you generate from FastAPI:

1. Give every route an intentional `operation_id`.
2. Exclude irrelevant/admin/debug routes.
3. Map read and write operations deliberately.
4. Rewrite component descriptions for LLM use.
5. Add bounds and structured output models.
6. Add MCP-level auth and verify backend auth propagation.
7. Test real user tasks, not only endpoint parity.
8. Gradually replace important generated tools with curated tools.

You may also mount a handcrafted FastMCP app inside an existing FastAPI service:

```python
from fastapi import FastAPI
from fastmcp import FastMCP

mcp = FastMCP("Catalog MCP")


@mcp.tool
async def search_categories(query: str) -> list[dict]:
    ...


mcp_app = mcp.http_app(path="/")
api = FastAPI(lifespan=mcp_app.lifespan)
api.mount("/mcp", mcp_app)
```

The exact external path depends on both the mount prefix and the path passed to `http_app()`. Test it rather than guessing. Authentication discovery routes need additional care when mounting under a prefix; follow the official [FastAPI integration](https://gofastmcp.com/integrations/fastapi) and [HTTP deployment](https://gofastmcp.com/deployment/http) guides.

## 17. Reliability, performance, and observability

### 17.1 Bound work and results

Every list/search/traversal tool should have a server-enforced maximum. For large catalogs, prefer cursor pagination over very high offsets, and return metadata such as:

```json
{
  "items": [],
  "next_cursor": "opaque-value-or-null",
  "has_more": false
}
```

Do not expose database offsets as opaque protocol cursors if records can change during navigation; use a stable key/version when possible.

### 17.2 Timeouts, retries, and cancellation

- Give external calls explicit timeouts.
- Retry only transient and safe failures.
- Add jittered backoff.
- Respect `Retry-After` where applicable.
- Do not automatically retry non-idempotent writes without an idempotency key.
- Make long loops cancellation-aware.
- Use a background-job pattern for work that exceeds normal request deadlines.

A portable long-running tool can return an application job ID and expose `get_job_status(job_id)` rather than holding an HTTP request for minutes. That design works even when the MCP client does not support the tasks extension.

### 17.3 FastMCP 4 background tasks extension

In FastMCP 4, protocol-level tasks are no longer part of core MCP. They use the `io.modelcontextprotocol/tasks` extension and a separate package. Add it only if every required client supports the extension:

```toml
[project]
dependencies = [
    "fastmcp[tasks]==4.0.0b3",
]

[tool.uv]
constraint-dependencies = [
    "fastmcp-slim==4.0.0b3",
    "fastmcp-tasks==4.0.0b3",
]
```

Register the extension before declaring task-enabled tools:

```python
from fastmcp import FastMCP
from fastmcp_tasks import TasksExtension

mcp = FastMCP("Category Catalog")
mcp.add_extension(TasksExtension())


@mcp.tool(task=True)
async def rebuild_search_index(tree_id: str) -> dict[str, str]:
    # Long-running work here.
    return {"tree_id": tree_id, "status": "complete"}
```

Without extension registration, a `task=True` tool causes a startup error. Tasks apply to tools, not resources or prompts, and are available only when a modern client negotiates the extension.

Qwen Code does not currently support this modern extension. For Qwen Code, keep the application-level job pattern: `start_rebuild(...)` returns a job ID and `get_rebuild_status(job_id)` polls it.

### 17.4 Logging

Log structured server-side events with fields such as:

- request/correlation ID;
- authenticated subject and tenant ID, avoiding unnecessary PII;
- tool/resource/prompt name;
- result status and error class;
- latency;
- downstream dependency and status;
- item count, not full sensitive payloads;
- idempotency key and target version for writes.

Use MCP context logging for messages useful to the interactive client. Use normal application logging for operations and diagnostics. They serve different audiences.

### 17.5 Metrics and traces

Useful metrics include:

- calls by component and result status;
- latency percentiles by component;
- validation and authorization failures;
- downstream latency/error rates;
- timeouts and cancellations;
- response sizes and returned item counts;
- active requests and connection-pool saturation;
- write conflicts and idempotent replays.

Trace the MCP request through the service/repository and downstream API or database. Redact tool arguments and results by default; opt in to safe fields rather than capturing entire payloads.

### 17.6 Cache deliberately

Small stable indexes such as the list of trees may be cached. User-specific category details may not be safely shareable between authorization contexts. Cache keys must include every dimension affecting authorization and output: tenant, subject/role when relevant, locale, backend version, filters, and resource ID.

Never mark private or permission-dependent results as public cacheable data.

## 18. Production structure as the project grows

Once the single-file example becomes crowded, split it by responsibility:

```text
src/category_mcp/
├── app.py                 # ASGI application
├── server.py              # FastMCP creation and registration
├── settings.py            # validated environment configuration
├── domain/
│   ├── models.py          # domain objects
│   └── errors.py
├── services/
│   └── catalog.py         # use cases/business orchestration
├── adapters/
│   ├── backend_api.py     # HTTP integration
│   └── repository.py      # database integration
└── mcp_components/
    ├── tools.py
    ├── resources.py
    └── prompts.py
```

Good dependency direction:

```text
mcp_components -> services -> domain
adapters --------^ 
```

The domain and service layers should not import FastMCP. This keeps them testable and usable from REST endpoints, jobs, or command-line tools.

Avoid circular imports by creating dependencies first, then registering components in one composition root. A factory is useful:

```python
def create_server(settings: Settings) -> FastMCP:
    repository = BackendCatalogRepository(settings.catalog_api_url)
    service = CatalogService(repository)

    server = FastMCP("Category Catalog")
    register_tools(server, service)
    register_resources(server, service)
    register_prompts(server)
    return server
```

## 19. Common mistakes and fixes

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Client cannot start STDIO server | Relative path, missing `uv`, wrong GUI `PATH` | Use absolute paths and inspect client logs |
| Connection breaks after a `print()` | Stdout protocol corruption | Log to stderr or use context logging |
| Model calls wrong tool | Vague names/descriptions or overlapping responsibilities | Narrow tools and explain when each is used |
| Model invents IDs | No discovery/search path | Add small list/search tools and tell descriptions where IDs come from |
| Context becomes huge | Unbounded tree/list result | Add roots, subtree, search, detail, limits, and pagination |
| Input arrives as the wrong shape | Weak typing or nested JSON encoded as a string | Use Pydantic models and inspect generated schemas |
| Valid Python return fails | It violates the declared output model/schema | Make implementation and return annotation agree |
| Async server stalls | Blocking I/O inside `async def` | Use async libraries or a synchronous tool/thread pool |
| Database connections explode | Pool/client created per call | Use a lifespan-managed shared pool |
| Mounted HTTP endpoint fails | MCP lifespan not passed to parent ASGI app | Pass `mcp_app.lifespan` or combine lifespans |
| OAuth works at root but not under prefix | Missing/misplaced well-known discovery routes | Follow authenticated mounting instructions |
| Multi-worker deployment behaves randomly | In-memory sessions routed to different workers | Use sticky routing, shared state, or stateless mode |
| Unauthorized tool is hidden but callable | Visibility treated as security | Enforce component and backend authorization |
| Users see internal stack details | Raw exception propagation | Log internally and enable error masking |
| Works in Inspector but not target host | Different client feature support | Run client-specific integration tests |
| uv cannot resolve FastMCP 4 | Transitive `fastmcp-slim` beta was not allowed | Add the exact `constraint-dependencies` pin shown in section 4 |
| FastAPI and FastMCP pins conflict | Old FastAPI requires pre-1.0 Starlette | Upgrade FastAPI to a Starlette 1.x-compatible release |
| Python attribute emits a deprecation warning | Code reads SDK v1 camelCase such as `mimeType` | Change it to snake_case such as `mime_type` and disable the bridge in CI |
| `ctx.elicit()` fails only with a modern client | It requires the handshake backchannel | Use MRTR for compatible modern clients or a portable preview/apply flow |
| Server refuses to start with `task=True` | Tasks extension is not installed or registered | Install `fastmcp[tasks]` and add `TasksExtension`, or remove `task=True` |
| Qwen Code cannot use an interactive v4 feature | Qwen currently negotiates the older protocol era | Keep the required operation available through ordinary tools |

## 20. Definition of done

Before releasing, verify the following.

### Interface

- [ ] Each component maps to a real user task.
- [ ] Tool names are unique, specific, and stable.
- [ ] Descriptions explain when to use each component.
- [ ] IDs, enum values, formats, and units are unambiguous.
- [ ] Every large result is bounded or paginated.
- [ ] Outputs are typed and structurally consistent.
- [ ] Write tools are separate, narrow, and correctly annotated.

### Correctness

- [ ] Domain logic is outside the MCP adapter.
- [ ] Expected errors are safe and actionable.
- [ ] Unexpected errors are logged and masked.
- [ ] Async functions contain no accidental blocking I/O.
- [ ] Connections and pools use lifespan management.
- [ ] Cancellation, timeouts, and retry behavior are defined.

### Security

- [ ] HTTP uses TLS and validated authentication.
- [ ] Issuer, audience, signature, expiration, and scopes are checked.
- [ ] Authorization is enforced on listing, direct access, and backend operations.
- [ ] Identity is derived from trusted context, never model arguments.
- [ ] Input, path, query, URL, and response-size limits are enforced.
- [ ] Secrets and sensitive payloads are absent from schemas, errors, logs, and traces.
- [ ] Destructive operations have preview/confirmation/recovery safeguards.
- [ ] Origin, Host, proxy, CORS, and SSRF protections match the deployment.

### Testing and operations

- [ ] In-memory protocol tests cover every component.
- [ ] Schemas and permission-filtered catalogs are tested.
- [ ] Inspector smoke tests pass.
- [ ] Representative prompts pass in every supported host.
- [ ] Both modern and handshake-era behavior is tested when both are supported.
- [ ] Qwen Code discovers and calls the critical tools through its compatibility path.
- [ ] Tests pass with `FASTMCP_MCP_CAMELCASE_COMPAT=false`.
- [ ] Health/readiness checks and graceful shutdown work.
- [ ] Metrics, structured logs, and traces are available.
- [ ] Load tests cover expected concurrency and result sizes.
- [ ] The exact FastMCP version and dependency lockfile are committed.
- [ ] Upgrade and rollback procedures are documented.

## 21. Recommended learning path

For a junior developer, build capability in this order:

1. Run the minimal STDIO server.
2. Inspect its generated tool schema.
3. Add Pydantic input/output models.
4. Add recoverable errors and response bounds.
5. Add one resource and one prompt, then observe how your host exposes them.
6. Add in-memory protocol tests.
7. Replace fake data with a lifespan-managed API client or repository.
8. Run Streamable HTTP on loopback.
9. Add authentication and per-tool authorization.
10. Deploy one replica behind TLS and add observability.
11. Test concurrency, failure behavior, and real model choices.
12. Only then consider providers, proxies, transforms, dynamic component catalogs, MRTR, Apps/UI, session state, or background-task extensions.

## 22. Primary references

This guide was researched from first-party documentation and the maintained project repository:

- [FastMCP documentation](https://gofastmcp.com/getting-started/welcome)
- [FastMCP installation and versioning](https://gofastmcp.com/getting-started/installation)
- [What’s New in FastMCP 4](https://gofastmcp.com/getting-started/whats-new)
- [Upgrading from FastMCP 3](https://gofastmcp.com/getting-started/upgrading/from-fastmcp-3)
- [FastMCP changelog](https://gofastmcp.com/changelog)
- [FastMCP server](https://gofastmcp.com/servers/server)
- [FastMCP tools](https://gofastmcp.com/servers/tools)
- [FastMCP resources and templates](https://gofastmcp.com/servers/resources)
- [FastMCP prompts](https://gofastmcp.com/servers/prompts)
- [FastMCP context](https://gofastmcp.com/servers/context)
- [FastMCP elicitation](https://gofastmcp.com/servers/elicitation)
- [FastMCP background tasks](https://gofastmcp.com/servers/tasks)
- [FastMCP testing](https://gofastmcp.com/servers/testing)
- [FastMCP authentication](https://gofastmcp.com/servers/auth/authentication)
- [FastMCP authorization](https://gofastmcp.com/servers/authorization)
- [FastMCP HTTP deployment](https://gofastmcp.com/deployment/http)
- [FastMCP + FastAPI](https://gofastmcp.com/integrations/fastapi)
- [FastMCP GitHub repository](https://github.com/PrefectHQ/fastmcp)
- [MCP specification, 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28)
- [MCP architecture](https://modelcontextprotocol.io/docs/2026-07-28/learn/architecture)
- [MCP Inspector](https://modelcontextprotocol.io/docs/2026-07-28/tools/inspector)
- [MCP security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)
- [Qwen Code MCP server documentation](https://qwenlm.github.io/qwen-code-docs/en/developers/tools/mcp-server/)
- [Qwen Code MCP 2026-07-28 support issue](https://github.com/QwenLM/qwen-code/issues/8968)

Because both MCP and FastMCP evolve quickly, re-check the installation page, changelog, protocol specification, and client compatibility before starting a new production release.
