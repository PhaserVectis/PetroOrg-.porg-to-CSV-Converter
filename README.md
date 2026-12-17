# PetroOrg (`.porg`) to CSV Converter

A standalone Python 3 utility for extracting assigned and unassigned peak tables from legacy PetroOrg `.porg` files (Python 2 Pickle protocol 2 streams) into standard CSV format—without requiring a PetroOrg installation or the original `yec.nhmfl.icr.PetroImage` dependencies.

Includes both a **command-line script** (`porg_to_csv.py`) for batch scripting and a **local browser-based UI** (`porg_batch_web.py`) with persistent folder memory via an `.ini` file.

---

## Why This Tool Exists

1. **Legacy file access:** `.porg` files are serialized with Python 2 `pickle` (protocol 2) and reference proprietary classes (`yec.nhmfl.icr.PetroImage.Output.PorgtoPickle.Wrap_Pickle` and `Core_Valores`). Opening them in modern Python 3 environments can fail with `ModuleNotFoundError` and `UnicodeDecodeError`.
2. **Transparent auditing of calibration & reporting artifacts:** When inspecting `.porg` datasets directly, two important behaviors are preserved *as stored* rather than silently altered:
   * **Inverted `Mass_Error_ppm` sign convention:** PetroOrg stores the calibration residual as `(Theoretical_mz - Measured_mz) / Theoretical_mz * 1e6` rather than the IUPAC reporting convention `(Measured_mz - Theoretical_mz) / Theoretical_mz * 1e6`. This tool exports the exact raw value stored inside `Core_Valores` (`arg[13]`) untouched so you can audit and verify the original data directly.
   * **Upstream `m/z` quantization:** Peak `Measured_mz` values are exported at the exact double-precision value serialized in the `.porg` stream. If an upstream peak list was truncated (e.g., to 5 decimal places / `0.01 mDa`), the resulting `10 / (m/z) ppm` quantization ("striping") remains visible rather than being masked.

---

## Requirements

* **Python 3.10+** (tested on Python 3.12 / 3.13)
* **NumPy** (required to unpickle `numpy.core.multiarray.scalar` abundance values)

Install the single dependency:

```bash
pip install numpy
