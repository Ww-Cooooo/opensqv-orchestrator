"""Run the same checks against a deliberately faulty control and the example."""
import copy
import sys

from palette import export_palette


def faulty_export(colors):
    return [{"name": row["name"], "alpha": row.get("alpha") or 255} for row in colors]


CASES = [
    ("empty", [], []),
    ("absent", [{"name": "sky"}], [{"name": "sky", "alpha": 255}]),
    ("transparent", [{"name": "sky", "alpha": 0}], [{"name": "sky", "alpha": 0}]),
    ("order", [{"name": "z", "note": "draft"}, {"name": "a"}, {"name": "z", "alpha": 1}],
     [{"name": "z", "alpha": 255}, {"name": "a", "alpha": 255}, {"name": "z", "alpha": 1}]),
]


def failures(export):
    failed = []
    for name, original, expected in CASES:
        sample = copy.deepcopy(original)
        actual = export(sample)
        if sample != original or expected != actual:
            failed.append(name)
            print(name, "expected", expected, "observed", actual, "input_changed", sample != original)
    return failed


def main():
    control = failures(faulty_export)
    candidate = failures(export_palette)
    print("Control failures:", control)
    print("Example failures:", candidate)
    return 0 if control == ["transparent"] and not candidate else 1


if __name__ == "__main__":
    sys.exit(main())
