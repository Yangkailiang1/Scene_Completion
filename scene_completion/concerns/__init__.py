from . import data, external, human, internal, relations

ROUTES = {
    "human": human.PATHS,
    "external": external.PATHS,
    "data": data.PATHS,
    "relations": relations.PATHS,
    "internal": internal.PATHS,
}
CONCERNS = sorted({c for group in ROUTES.values() for c in group})


def targets(row):
    groups = {}
    for pair in row["operations"]:
        t = pair["target"]
        groups.setdefault((pair["operation"], t.split(".")[0]), []).append(t)
    return groups
