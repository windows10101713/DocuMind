def apply_text_patches(original: str, patches: list[dict]) -> str:
    if not patches or len(patches) > 20:
        raise ValueError("INVALID_PATCH_COUNT")

    result = original
    for patch in patches:
        find_text = patch.get("find")
        replacement = patch.get("replacement")
        if not isinstance(find_text, str) or not find_text or not isinstance(replacement, str):
            raise ValueError("INVALID_PATCH")
        if result.count(find_text) != 1:
            raise ValueError("PATCH_TARGET_NOT_UNIQUE")
        result = result.replace(find_text, replacement, 1)
    return result