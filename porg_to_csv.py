import csv
import os
import pickle
import sys
import numpy as np


class CoreValoresProxy:
    def __new__(cls, *args):
        inst = super().__new__(cls)
        inst.args = args
        return inst


class DummyObject:
    def __new__(cls, *args, **kwargs):
        inst = super().__new__(cls)
        inst.args = args
        return inst

    def __setstate__(self, state):
        self.state = state


class SafeUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if name == "Core_Valores":
            return CoreValoresProxy
        try:
            return super().find_class(module, name)
        except Exception:
            return DummyObject


def convert_porg_to_csv(porg_path, csv_path=None):
    if csv_path is None:
        csv_path = os.path.splitext(porg_path)[0] + "_extracted.csv"

    with open(porg_path, "rb") as f:
        data = SafeUnpickler(f, encoding="latin1").load()

    peaks_dict = data.state[0]
    elements = ["C", "H", "N", "O", "S", "13C", "34S"]
    rows = []

    for cls_key, items in peaks_dict.items():
        cls_clean = cls_key.strip()
        is_radical = cls_clean.endswith("-R")
        ion_type = (
            "Radical (M+.)"
            if is_radical
            else ("Unassigned" if cls_clean == "No Hit" else "Protonated ([M+H]+)")
        )

        for item in items:
            a = item.args
            elem_counts = {}
            formulas = []

            if a[12]:
                for f_list in a[12]:
                    parts = []
                    for j in range(0, len(f_list), 2):
                        el, cnt = f_list[j], f_list[j + 1]
                        elem_counts[el] = cnt
                        if el == "HC":
                            continue
                        parts.append(f"{el}{cnt}" if cnt != 1 else f"{el}")
                    formulas.append("".join(parts))

            row = {
                "Heteroatom_Class": cls_clean,
                "Ion_Type": ion_type,
                "Neutral_Formula": "; ".join(formulas) if formulas else "",
                "Measured_mz": a[0],
                "Theoretical_mz": a[1] if a[1] is not None else "",
                "Mass_Error_ppm": a[13] if a[13] is not None else "",  # Original unflipped PetroOrg value
                "Relative_Abundance": float(a[3]) if a[3] is not None else "",
                "Charge": a[4],
                "DBE": a[11],
                "Kendrick_Mass": a[5],
                "Nominal_Mass": a[6],
                "Kendrick_Mass_Defect": (a[6] - a[5]) if (a[6] is not None and a[5] is not None) else "",
            }
            for el in elements:
                row[el] = elem_counts.get(el, "")
            rows.append(row)

    rows.sort(key=lambda r: r["Measured_mz"])

    fieldnames = [
        "Heteroatom_Class",
        "Ion_Type",
        "Neutral_Formula",
        "Measured_mz",
        "Theoretical_mz",
        "Mass_Error_ppm",
        "Relative_Abundance",
        "Charge",
        "DBE",
        "Kendrick_Mass",
        "Nominal_Mass",
        "Kendrick_Mass_Defect",
    ] + elements

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Exported {len(rows):,} peaks to {csv_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python porg_to_csv.py <input.porg> [output.csv]")
        sys.exit(1)

    porg_file = sys.argv[1]
    csv_file = sys.argv[2] if len(sys.argv) > 2 else None
    convert_porg_to_csv(porg_file, csv_file)