# Solid Blend (`creo_loft`) & Seed Reuse (`creo_new_loft_part`)

## 1. Existing Part Solid Blend (`creo_loft`)
- Appends a native solid Blend using independent MCP-owned XY sketches ordered by increasing Z (`mode="add"`, default body only; `cut`/`surface`/`new_body` are rejected).
- Requires a verified resident callback: query `creo_callback_status` first. Missing/mismatched callbacks reject before mutation with `BLEND_CALLBACK_SETUP_REQUIRED` and point to `creo_new_loft_part`.

## 2. Callback-Free New Part Blend (`creo_new_loft_part`)
- Creates a **new** metric part by rebinding a hash-verified bundled Blend seed (2–20 XY sketch sections with strictly increasing Z offsets).
- Omit `seed_file` and `seed_feature_id` to auto-select a bundled seed matching section count and `interpolation` (`"straight"` or `"smooth"`). Call `creo_list_seeds` for the verified matrix.
- Does not append to existing parts and does not expose tangent end conditions (use `creo_surface_loft` for tangent quilt boundaries).
