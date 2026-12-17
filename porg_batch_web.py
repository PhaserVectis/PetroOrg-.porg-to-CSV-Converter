import configparser
import csv
import html
import http.server
import os
import pickle
import socketserver
import threading
import tkinter as tk
from tkinter import filedialog
import urllib.parse
import webbrowser
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
INI_PATH = os.path.join(SCRIPT_DIR, "porg_converter.ini")


# --- INI persistence ---
def load_last_dir():
  config = configparser.ConfigParser()
  if os.path.exists(INI_PATH):
    config.read(INI_PATH, encoding="utf-8")
    last_dir = config.get("Paths", "last_directory", fallback="")
    if last_dir and os.path.isdir(last_dir):
      return last_dir
  return os.path.expanduser("~")


def save_last_dir(folder_path):
  if not folder_path or not os.path.isdir(folder_path):
    return
  config = configparser.ConfigParser()
  if os.path.exists(INI_PATH):
    config.read(INI_PATH, encoding="utf-8")
  if "Paths" not in config:
    config["Paths"] = {}
  config["Paths"]["last_directory"] = os.path.abspath(folder_path)
  with open(INI_PATH, "w", encoding="utf-8") as f:
    config.write(f)


# --- Native OS File Picker starting at last_directory ---
def browse_porg_files(initial_dir):
  root = tk.Tk()
  root.withdraw()
  root.attributes("-topmost", True)
  file_paths = filedialog.askopenfilenames(
      parent=root,
      title="Select one or more PetroOrg (.porg) files",
      initialdir=initial_dir,
      filetypes=[("PetroOrg files", "*.porg"), ("All files", "*.*")],
  )
  root.destroy()
  return list(file_paths)


# --- PetroOrg Unpickler & CSV Writer ---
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


def convert_porg_file_to_csv(porg_path):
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
          "Mass_Error_ppm": (
              a[13] if a[13] is not None else ""
          ),  # Original unflipped PetroOrg value
          "Relative_Abundance": float(a[3]) if a[3] is not None else "",
          "Charge": a[4],
          "DBE": a[11],
          "Kendrick_Mass": a[5],
          "Nominal_Mass": a[6],
          "Kendrick_Mass_Defect": (
              (a[6] - a[5]) if (a[6] is not None and a[5] is not None) else ""
          ),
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

  out_csv_path = os.path.splitext(porg_path)[0] + "_extracted.csv"
  with open(out_csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)

  return out_csv_path, len(rows)


# --- Web UI ---
def render_page(selected_files=None, results_html=""):
  last_dir = load_last_dir()
  selected_files = selected_files or []

  if selected_files:
    items_html = "\n".join(
        f'<label class="file-item"><input type="checkbox" name="selected_paths"'
        f' value="{html.escape(p)}" checked>'
        f" <strong>{html.escape(os.path.basename(p))}</strong>"
        f' <span class="dim">({html.escape(os.path.dirname(p))})</span></label>'
        for p in selected_files
    )
    queue_section = f"""
        <div class="card">
            <h3>Selected Files Ready to Convert ({len(selected_files)})</h3>
            <div class="file-list">{items_html}</div>
            <div style="margin-top: 14px;">
                <button type="submit" name="action" value="convert">Convert Checked Files to CSV</button>
            </div>
        </div>
        """
  else:
    queue_section = ""

  return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>PetroOrg (.porg) Batch CSV Converter</title>
<style>
    body {{ font-family: Calibri, -apple-system, BlinkMacSystemFont, sans-serif; max-width: 860px; margin: 40px auto; padding: 0 20px; color: #1f2937; background: #f9fafb; }}
    h1 {{ font-size: 1.6rem; margin-bottom: 0.3rem; }}
    .subtitle {{ color: #4b5563; margin-bottom: 1.5rem; }}
    .card {{ background: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 20px; margin-bottom: 16px; box-shadow: 0 1px 2px rgba(0,0,0,0.04); }}
    h3 {{ margin-top: 0; font-size: 1.1rem; }}
    .path {{ font-size: 0.92rem; color: #374151; margin-bottom: 14px; }}
    .dim {{ color: #6b7280; font-size: 0.85rem; }}
    code {{ background: #f3f4f6; padding: 2px 6px; border-radius: 4px; font-size: 0.88rem; }}
    .file-list {{ max-height: 280px; overflow-y: auto; border: 1px solid #e5e7eb; border-radius: 6px; padding: 10px; background: #fafafa; }}
    .file-item {{ display: block; padding: 6px 4px; cursor: pointer; font-size: 0.95rem; }}
    .file-item:hover {{ background: #eff6ff; }}
    button {{ background: #2563eb; color: #fff; border: none; padding: 10px 18px; border-radius: 6px; font-size: 1rem; cursor: pointer; font-weight: 600; }}
    button:hover {{ background: #1d4ed8; }}
    button.browse {{ background: #0f766e; }}
    button.browse:hover {{ background: #115e59; }}
    .result-ok {{ color: #065f46; background: #ecfdf5; border: 1px solid #a7f3d0; padding: 10px 14px; border-radius: 6px; margin-bottom: 8px; }}
    .result-err {{ color: #991b1b; background: #fef2f2; border: 1px solid #fecaca; padding: 10px 14px; border-radius: 6px; margin-bottom: 8px; }}
</style>
</head>
<body>
    <h1>PetroOrg (.porg) Batch CSV Converter</h1>
    <p class="subtitle">Exports raw PetroOrg tables (preserving original unflipped ppm errors) into each source file's folder.</p>
    {results_html}
    <form method="POST">
        <div class="card">
            <h3>Select Files</h3>
            <p class="path">Last used folder: <code>{html.escape(last_dir)}</code></p>
            <button type="submit" name="action" value="browse" class="browse">Browse for .porg Files...</button>
        </div>
        {queue_section}
    </form>
</body>
</html>"""


class ConverterHandler(http.server.BaseHTTPRequestHandler):

  def do_GET(self):
    page = render_page().encode("utf-8")
    self.send_response(200)
    self.send_header("Content-Type", "text/html; charset=utf-8")
    self.send_header("Content-Length", str(len(page)))
    self.end_headers()
    self.wfile.write(page)

  def do_POST(self):
    content_length = int(self.headers.get("Content-Length", 0))
    raw_body = self.rfile.read(content_length).decode("utf-8", errors="replace")
    params = urllib.parse.parse_qs(raw_body)
    action = params.get("action", [""])[0]

    if action == "browse":
      last_dir = load_last_dir()
      chosen = browse_porg_files(last_dir)
      if chosen:
        save_last_dir(os.path.dirname(chosen[0]))
      page = render_page(selected_files=chosen).encode("utf-8")
      self.send_response(200)
      self.send_header("Content-Type", "text/html; charset=utf-8")
      self.send_header("Content-Length", str(len(page)))
      self.end_headers()
      self.wfile.write(page)
      return

    if action == "convert":
      selected_paths = params.get("selected_paths", [])
      messages = []
      if not selected_paths:
        messages.append(
            '<div class="result-err">No files were checked for'
            " conversion.</div>"
        )
      else:
        for porg_path in selected_paths:
          try:
            out_csv, count = convert_porg_file_to_csv(porg_path)
            save_last_dir(os.path.dirname(porg_path))
            messages.append(
                '<div'
                f' class="result-ok"><strong>{html.escape(os.path.basename(porg_path))}</strong>'
                f" → <code>{html.escape(out_csv)}</code> ({count:,}"
                " rows)</div>"
            )
          except Exception as e:
            messages.append(
                '<div'
                f' class="result-err"><strong>{html.escape(os.path.basename(porg_path))}</strong>'
                f" failed: {html.escape(str(e))}</div>"
            )

      page = render_page(
          selected_files=[], results_html="\n".join(messages)
      ).encode("utf-8")
      self.send_response(200)
      self.send_header("Content-Type", "text/html; charset=utf-8")
      self.send_header("Content-Length", str(len(page)))
      self.end_headers()
      self.wfile.write(page)

  def log_message(self, format, *args):
    pass


if __name__ == "__main__":
  with socketserver.TCPServer(("127.0.0.1", 0), ConverterHandler) as httpd:
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    print(f"PetroOrg CSV Converter running at {url}")
    print(f"Settings INI: {INI_PATH}")
    print("Press Ctrl+C to stop.")
    threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
      httpd.serve_forever()
    except KeyboardInterrupt:
      print("\nStopped.")