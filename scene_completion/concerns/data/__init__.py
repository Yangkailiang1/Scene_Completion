PATHS = ["input", "target_object", "single_entity"]
OBJECT_OPS = {"not_found": {"R.R_detail", "U", "D"}, "empty_list": {"R.R_list"}}


def effective_field(field):
    # A zero minimum length imposes no restriction. Numeric bounds can validly be zero.
    if field.get("min_length") == 0:
        return {k: v for k, v in field.items() if k != "min_length"}
    return field


def checks(fields):
    result = {}
    for f in map(effective_field, fields):
        for group, keys in {
            "required": ["required"],
            "type": ["type"],
            "format": ["format"],
            "length": ["min_length", "max_length"],
            "size": ["max_bytes"],
            "range": ["minimum", "maximum", "values"],
        }.items():
            if any(k in f and f[k] is not False for k in keys):
                result.setdefault(group, []).append(f["path"])
    return result
