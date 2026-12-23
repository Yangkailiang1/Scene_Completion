PATHS = ["inter_entity"]
PARENT_OPS = {"C", "R.R_list", "R.R_detail", "U"}


def ancestry(edges, entity, path=()):
    """Return all distinct evidence paths, including paths to shared ancestors."""
    for ref, edge in edges:
        if edge["type"] == "contains" and edge["target"] == entity:
            chain = path + (ref,)
            yield edge["source"], chain
            yield from ancestry(edges, edge["source"], chain)
