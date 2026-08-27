import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

import httpx
from fastmcp import FastMCP
from fastmcp.resources import Resource
from fastmcp.server.providers import Provider


class CategoryTreeProvider(Provider):
    def __init__(self, api_base_url: str):
        super().__init__()
        self.api_base_url = api_base_url
        self.client: httpx.AsyncClient | None = None

    @asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        self.client = httpx.AsyncClient(
            base_url=self.api_base_url,
            timeout=30,
        )
        try:
            yield
        finally:
            await self.client.aclose()

    async def _list_resources(self) -> Sequence[Resource]:
        assert self.client is not None

        response = await self.client.get("/category-trees")
        response.raise_for_status()

        trees = response.json()

        return [
            self._create_tree_resource(tree)
            for tree in trees
        ]

    def _create_tree_resource(self, tree: dict) -> Resource:
        assert self.client is not None

        tree_id = str(tree["id"])
        tree_name = tree["name"]

        async def read_tree() -> str:
            assert self.client is not None

            response = await self.client.get(
                f"/category-trees/{tree_id}"
            )
            response.raise_for_status()

            return json.dumps(
                response.json(),
                ensure_ascii=False,
            )

        return Resource.from_function(
            read_tree,
            uri=f"category-tree://{tree_id}",
            name=tree_name,
            description=f"Category tree: {tree_name}",
            mime_type="application/json",
        )


mcp = FastMCP(
    "Category Service",
    providers=[
        CategoryTreeProvider(
            api_base_url="https://backend.example.com"
        )
    ],
)


if __name__ == "__main__":
    mcp.run()
