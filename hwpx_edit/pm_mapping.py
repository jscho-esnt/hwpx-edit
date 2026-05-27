PM_LIST_KEYS = ("pms", "pm_list", "products", "items", "list", "rows", "data", "result", "results")


def extract_pm_list(data):
    """Extract PM dictionaries from several known API response shapes."""
    if isinstance(data, list):
        return [item for item in data if _is_pm_item(item)]

    if not isinstance(data, dict):
        return []

    direct_pm = data.get("pm")
    if isinstance(direct_pm, dict):
        return [direct_pm]
    if isinstance(direct_pm, list):
        return [item for item in direct_pm if isinstance(item, dict)]

    for key in PM_LIST_KEYS:
        value = data.get(key)
        if isinstance(value, list):
            pm_items = [item for item in value if _is_pm_item(item)]
            if pm_items:
                return pm_items
        if isinstance(value, dict):
            nested = extract_pm_list(value)
            if nested:
                return nested

    if isinstance(data.get("content"), list):
        return [data]

    return []


def pm_label(pm, index):
    name = pm.get("name") or pm.get("title") or pm.get("product_name") or pm.get("pm_name")
    if name:
        return str(name)
    return f"이름 없는 PM {index}"


def field_candidates_from_pm(pm):
    content_list = pm.get("content", [])
    if not isinstance(content_list, list):
        return []

    candidates = []
    seen = set()
    for item in content_list:
        if not isinstance(item, dict):
            continue

        field_name, field_text = field_candidate_from_content_item(item)
        if not field_name or field_name in seen:
            continue

        candidates.append((field_name, field_text))
        seen.add(field_name)
    return candidates


def field_candidate_from_content_item(item):
    if item.get("field_name"):
        field_name = str(item.get("field_name")).strip()
    else:
        name = str(item.get("name", "")).strip()
        type1 = str(item.get("type1", "")).strip()
        field_name = f"{type1}_{name}" if type1 and name else name

    field_text = item.get("field_text", item.get("label", item.get("spec", item.get("value", ""))))
    if field_text is None:
        field_text = ""
    field_text = str(field_text).strip()
    if not field_text and field_name:
        field_text = f"{field_name}을 입력하세요"
    return field_name, field_text


def mapping_from_field_list(items):
    mapping = {}
    for item in items:
        if not isinstance(item, dict):
            continue

        if item.get("field_name"):
            field_name = str(item.get("field_name")).strip()
            value = item.get("value", item.get("content", item.get("spec", "")))
        elif item.get("name"):
            name = str(item.get("name")).strip()
            type1 = str(item.get("type1", "")).strip()
            field_name = f"{type1}_{name}" if type1 else name
            value = item.get("spec", item.get("value", item.get("content", name)))
        elif len(item) == 1:
            field_name, value = next(iter(item.items()))
            field_name = str(field_name).strip()
        else:
            continue

        if field_name:
            mapping[field_name] = "" if value is None else str(value)
    return mapping


def mapping_from_pm_data(pm_data):
    content_list = pm_data.get("content", [])
    if not isinstance(content_list, list):
        return {}
    return mapping_from_field_list(content_list)


def _is_pm_item(item):
    return isinstance(item, dict) and isinstance(item.get("content"), list)
