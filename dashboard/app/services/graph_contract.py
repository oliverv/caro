"""Normalize scoped upstream graph data into Cytoscape elements."""
from collections import Counter
import json

def normalize_graph(raw):
    if not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list) or not isinstance(raw.get("edges"), list):
        raise ValueError("Invalid graph response")
    diagnostics = Counter()
    nodes, edges = [], []
    seen = {}
    ambiguous = set()

    def element(item):
        if not isinstance(item, dict):
            return {}
        data = item.get("data", item)
        return dict(data) if isinstance(data, dict) else {}

    def identifier(value):
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return str(value) if str(value).strip() else None
        return None

    for item in raw["nodes"]:
        d = element(item)
        ident = identifier(d.get("id"))
        if ident is None:
            diagnostics["invalid_node_id"] += 1
            continue
        d["id"] = ident
        if ident in seen:
            diagnostics["duplicate_node"] += 1
            if seen[ident] != d:
                ambiguous.add(ident)
                diagnostics["conflicting_node"] += 1
            continue
        seen[ident] = d
        nodes.append({"data": d})

    # Ambiguous identifiers cannot be attached to a chosen node safely.
    if ambiguous:
        nodes = [n for n in nodes if n["data"]["id"] not in ambiguous]
    node_ids = {n["data"]["id"] for n in nodes}
    used_ids = set(node_ids)
    signatures = set()
    for item in raw["edges"]:
        d = element(item)
        source = identifier(d.get("source"))
        target = identifier(d.get("target"))
        ident = identifier(d.get("id"))
        if source is None or target is None:
            diagnostics["missing_endpoint"] += 1
            continue
        if source not in node_ids or target not in node_ids:
            diagnostics["orphan_or_ambiguous_endpoint"] += 1
            continue
        d.update(source=source, target=target)
        if ident is None:
            diagnostics["missing_edge_id"] += 1
            ident = "edge:generated:" + str(len(edges))
        d["id"] = ident
        signature = json.dumps(d, sort_keys=True, default=str)
        if signature in signatures:
            diagnostics["duplicate_edge"] += 1
            continue
        signatures.add(signature)
        if ident in used_ids:
            diagnostics["edge_id_collision"] += 1
            base = ident
            n = 1
            while ident in used_ids:
                ident = f"{base}:duplicate:{n}"
                n += 1
            d["id"] = ident
        used_ids.add(ident)
        edges.append({"data": d})
    return {"ok": True, "nodes": nodes, "edges": edges,
            "contributors": raw.get("contributors", []), "tags": raw.get("tags", []),
            "types": raw.get("types", []), "clusters": raw.get("clusters", {}),
            "stats": {"nodes": len(nodes), "edges": len(edges)},
            "diagnostics": {"input_nodes": len(raw["nodes"]), "input_edges": len(raw["edges"]),
                            "issues": dict(diagnostics), "issue_count": sum(diagnostics.values())}}
