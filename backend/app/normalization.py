ALIASES = {
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "eggs": "egg",
    "soybean": "soy",
    "soybeans": "soy",
    "shellfishes": "shellfish",
}


def normalize_allergen(value: str) -> str:
    normalized = value.strip().lower()
    normalized = normalized.replace(" ", "_").replace("-", "_")
    return ALIASES.get(normalized, normalized)


def normalize_allergens(values: list[str]) -> set[str]:
    return {
        normalize_allergen(value)
        for value in values
        if isinstance(value, str) and value.strip()
    }
