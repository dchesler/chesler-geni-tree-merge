from collections import defaultdict, deque

def build_bipartite_graph(records):
    names = {}
    adj = defaultdict(list)  # node -> list of (neighbor, role_label)

    for rec in records:
        xref = rec["xref"]
        if not xref:
            continue
        if rec["tag"] == "INDI":
            nm = "(Unnamed)"
            for l in rec["lines"]:
                if l.startswith("1 NAME "):
                    nm = l[7:].replace("/", "").strip()
                    break
            names[xref] = nm
        elif rec["tag"] == "FAM":
            names[xref] = f"Family {xref.strip('@')}"
            for l in rec["lines"]:
                if l.startswith("1 HUSB @"):
                    p = f"@{l.split('@')[1]}@"
                    adj[p].append((xref, "husband in"))
                    adj[xref].append((p, "husband"))
                elif l.startswith("1 WIFE @"):
                    p = f"@{l.split('@')[1]}@"
                    adj[p].append((xref, "wife in"))
                    adj[xref].append((p, "wife"))
                elif l.startswith("1 CHIL @"):
                    c = f"@{l.split('@')[1]}@"
                    adj[c].append((xref, "child in"))
                    adj[xref].append((c, "child"))
    return names, adj

def find_biconnected_loops(adj):
    """Finds all biconnected components containing at least one cycle (size >= 4 in bipartite graph)."""
    visited, tin, low = set(), {}, {}
    timer = 0
    edge_stack, loops = [], []

    def dfs(u, parent=None):
        nonlocal timer
        visited.add(u)
        tin[u] = low[u] = timer
        timer += 1
        for v, _ in adj[u]:
            if v == parent:
                continue
            if v in visited:
                if tin[v] < tin[u]:
                    edge_stack.append((u, v))
                    low[u] = min(low[u], tin[v])
            else:
                edge_stack.append((u, v))
                dfs(v, u)
                low[u] = min(low[u], low[v])
                if low[v] >= tin[u]:
                    comp_nodes = set()
                    while True:
                        e = edge_stack.pop()
                        comp_nodes.update(e)
                        if e == (u, v):
                            break
                    if len(comp_nodes) >= 4:
                        loops.append(comp_nodes)

    for node in list(adj.keys()):
        if node not in visited:
            dfs(node)
    return loops

def shortest_path(adj, start, goals, allowed=None, blocked=None):
    """Finds shortest path from start to any node in goals within allowed nodes and avoiding blocked."""
    blocked = blocked or set()
    if start in blocked or (allowed is not None and start not in allowed):
        return None
    q = deque([(start, [(start, None)])])
    seen = {start} | blocked
    while q:
        curr, path = q.popleft()
        if curr in goals:
            return path
        for nxt, role in adj[curr]:
            if nxt not in seen and (allowed is None or nxt in allowed):
                seen.add(nxt)
                q.append((nxt, path + [(nxt, role)]))
    return None

def find_simple_paths(adj, start, goal, allowed=None, blocked=None, max_edges=36, max_results=500):
    """Finds shortest-first simple paths between start and goal up to max_edges."""
    blocked = set(blocked or ())
    if start not in adj or goal not in adj or start in blocked or goal in blocked:
        return []
    results = []
    q = deque([(start, [(start, None)], {start} | blocked)])
    while q:
        curr, path, seen = q.popleft()
        if len(path) - 1 > max_edges:
            continue
        if curr == goal and len(path) > 1:
            results.append(path)
            if len(results) >= max_results:
                break
            continue
        for nxt, role in adj[curr]:
            if nxt not in seen and (allowed is None or nxt in allowed):
                q.append((nxt, path + [(nxt, role)], seen | {nxt}))
    return results
