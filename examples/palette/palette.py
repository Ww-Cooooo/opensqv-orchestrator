"""Synthetic example. The public output intentionally omits all other fields."""


def export_palette(colors):
    return [{"name": row["name"], "alpha": row.get("alpha", 255)} for row in colors]
