import httpx
from typing import Literal, Optional
from fastapi import HTTPException
from app.config import settings
from app.auth import MemberContext

# Shared HTTP client — reused for all Memlord API calls
_http_client = httpx.AsyncClient(timeout=15.0)

class MemlordGatewayClient:
    def require_memory_write_enabled(self):
        if not settings.CAROLINA_MEMORY_WRITE_ENABLED:
            raise HTTPException(
                status_code=403,
                detail="Modo de prueba inicial activo: acceso a memorias de Memlord en solo lectura (CAROLINA_MEMORY_WRITE_ENABLED=false)."
            )

    async def list_memories(self, ctx: MemberContext, scope: Literal["project", "personal"], page: int, page_size: int, created_by_user_id: Optional[int] = None, memory_type: Optional[str] = None, tag: Optional[str] = None, q: Optional[str] = None) -> dict:
        cookies = {"memlord_session": ctx.memlord_session}

        # Base call to get items
        base_url = f"{settings.MEMLORD_BASE_URL}/memory/carolina/api/memories"
        base_data = {"page": page, "page_size": page_size, "scope": scope}
        if q:
            base_data["q"] = q

        base_resp = await _http_client.post(base_url, json=base_data, cookies=cookies)
        if base_resp.status_code != 200:
            raise HTTPException(status_code=base_resp.status_code, detail="Error retrieving memories")

        base_result = base_resp.json()

        # Enrichment call
        target_ws = settings.CAROLINA_WORKSPACE_NAME if scope == "project" else "__personal__"
        enrich_url = f"{settings.MEMLORD_BASE_URL}/api/memories"
        enrich_data = {
            "workspace": target_ws,
            "page": 1,
            "page_size": 1000,
            "created_by_user_id": created_by_user_id,
            "memory_type": memory_type,
            "tag": tag,
            "q": q
        }

        enrich_resp = await _http_client.post(enrich_url, json=enrich_data, cookies=cookies)

        if enrich_resp.status_code == 200:
            enrich_result = enrich_resp.json()
            enrich_items = {item["id"]: item for item in enrich_result.get("items", [])}

            # Filter and enrich base items
            filtered_items = []
            for item in base_result.get("items", []):
                if (not created_by_user_id and not memory_type and not tag) or item["id"] in enrich_items:
                    if item["id"] in enrich_items:
                        enrich_item = enrich_items[item["id"]]
                        item["tags"] = enrich_item.get("tags", [])
                        item["memory_type"] = enrich_item.get("memory_type", item.get("memory_type"))
                    filtered_items.append(item)

            base_result["items"] = filtered_items
            if (created_by_user_id or memory_type or tag):
                base_result["total"] = enrich_result.get("total", len(filtered_items))

        return base_result

    async def get_memory_detail(self, ctx: MemberContext, memory_id: int) -> dict:
        cookies = {"memlord_session": ctx.memlord_session}

        # First try project workspace
        url = f"{settings.MEMLORD_BASE_URL}/api/memories/{settings.CAROLINA_WORKSPACE_ID}/{memory_id}"
        resp = await _http_client.get(url, cookies=cookies)

        if resp.status_code == 404 and ctx.personal_workspace_id:
            # Fallback to personal workspace
            url = f"{settings.MEMLORD_BASE_URL}/api/memories/{ctx.personal_workspace_id}/{memory_id}"
            resp = await _http_client.get(url, cookies=cookies)

        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Memory not found or access denied")

        return resp.json()

    async def list_attachments(self, ctx: MemberContext, memory_id: int) -> list[dict]:
        cookies = {"memlord_session": ctx.memlord_session}
        url = f"{settings.MEMLORD_BASE_URL}/api/attachments/memories/{memory_id}/attachments"
        resp = await _http_client.get(url, cookies=cookies)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail="Error fetching attachments")

        attachments = resp.json()
        # Rewrite download URLs to proxy through local API
        for att in attachments:
            if "download_url" in att:
                att["download_url"] = f"/api/attachments/memories/{memory_id}/attachments/{att['id']}/download"

        return attachments

    async def get_graph(self, ctx: MemberContext, scope: Literal["project", "personal"], include_documents: bool, include_kg: bool, include_semantic: bool, similarity_threshold: float) -> dict:
        cookies = {"memlord_session": ctx.memlord_session}

        # 1. Base portal graph
        base_url = f"{settings.MEMLORD_BASE_URL}/memory/carolina/api/graph"
        base_resp = await _http_client.get(base_url, params={"scope": scope}, cookies=cookies)
        base_graph = base_resp.json() if base_resp.status_code == 200 else {"nodes": [], "edges": []}

        # 2. Advanced data graph
        target_ws = settings.CAROLINA_WORKSPACE_ID if scope == "project" else ctx.personal_workspace_id
        if target_ws:
            data_url = f"{settings.MEMLORD_BASE_URL}/api/graph/data"
            params = {"workspace_id": target_ws, "include_kg": str(include_kg).lower()}
            data_resp = await _http_client.get(data_url, params=params, cookies=cookies)
            data_graph = data_resp.json() if data_resp.status_code == 200 else {"nodes": [], "edges": []}
        else:
            data_graph = {"nodes": [], "edges": []}

        # Merge
        nodes_by_id = {n["id"]: n for n in base_graph.get("nodes", [])}
        edges_by_id = {f"{e['source']}-{e['target']}-{e.get('label', '')}": e for e in base_graph.get("edges", [])}

        for n in data_graph.get("nodes", []):
            nid = n["id"]
            if nid in nodes_by_id:
                nodes_by_id[nid].update(n)
            elif n.get("type") == "document" and include_documents:
                nodes_by_id[nid] = n
            elif n.get("type") == "kg_entity" and include_kg:
                nodes_by_id[nid] = n
            elif n.get("type") not in ("document", "kg_entity"):
                nodes_by_id[nid] = n

        for e in data_graph.get("edges", []):
            eid = f"{e['source']}-{e['target']}-{e.get('label', '')}"
            if eid not in edges_by_id:
                if e.get("relation_kind") == "inferred" and not include_semantic:
                    continue
                if e.get("relation_kind") == "inferred" and e.get("similarity", 0) < similarity_threshold:
                    continue
                edges_by_id[eid] = e

        return {
            "nodes": list(nodes_by_id.values()),
            "edges": list(edges_by_id.values())
        }

    async def call_mcp_tool(self, tool_name: str, arguments: dict, ctx: Optional[MemberContext] = None) -> dict:
        if tool_name in ("store_memory", "update_memory", "delete_memory", "move_memory", "upload_document"):
            self.require_memory_write_enabled()

        headers = {"Content-Type": "application/json"}
        if ctx:
            headers["Authorization"] = f"Bearer {ctx.memlord_session}"
        elif settings.MEMLORD_API_KEY.get_secret_value():
            headers["Authorization"] = f"Bearer {settings.MEMLORD_API_KEY.get_secret_value()}"

        # Connect using Streamable HTTP JSON-RPC
        url = settings.MEMLORD_MCP_URL
        try:
            payload = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments
                }
            }
            resp = await _http_client.post(url, json=payload, headers=headers)
            if resp.status_code == 404 or resp.status_code == 502:
                # Fallback to local
                url = settings.MEMLORD_LOCAL_MCP_URL
                resp = await _http_client.post(url, json=payload, headers=headers)

            resp.raise_for_status()
            return resp.json()

        except Exception as e:
            raise HTTPException(status_code=500, detail=f"MCP Error: {str(e)}")

memlord_client = MemlordGatewayClient()
