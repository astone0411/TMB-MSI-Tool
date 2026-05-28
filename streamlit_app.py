###########################################################
# Simplified Streamlit Version of TMB / MSI Extraction Tool
# version 1 - May 28, 2026
# Written by Amy Stone, PhD
###########################################################

import streamlit as st
import pandas as pd
import json
import re
from typing import Any, Dict, List, Optional, Tuple
from io import BytesIO

# ---------------- Filename parsing ----------------

FILENAME_RE = re.compile(
    r"^(?P<accession>\d{6})-(?P<attempt>\d+)(?P<repeat>rpt)?_(?P<date>\d{8})_L(?P<library>\d+)_Pool(?P<pool>\d+)"
)

def parse_filename(fname: str) -> Dict[str, Any]:
    m = FILENAME_RE.match(fname)

    out = {
        'accession': None,
        'attempt_number': None,
        'attempt_is_repeat': None,
        'attempt_label': None,
        'date_yyyymmdd': None,
        'date_iso': None,
        'library': None,
        'pool': None,
    }

    if not m:
        return out

    accession = m.group('accession')
    attempt_number = int(m.group('attempt'))
    is_repeat = bool(m.group('repeat'))
    date_yyyymmdd = m.group('date')

    return {
        'accession': accession,
        'attempt_number': attempt_number,
        'attempt_is_repeat': is_repeat,
        'attempt_label': 'repeat' if is_repeat else (
            'first' if attempt_number == 1 else f'attempt_{attempt_number}'
        ),
        'date_yyyymmdd': date_yyyymmdd,
        'date_iso': f"{date_yyyymmdd[:4]}-{date_yyyymmdd[4:6]}-{date_yyyymmdd[6:8]}",
        'library': int(m.group('library')),
        'pool': int(m.group('pool')),
    }

# ---------------- Helpers ----------------

def get_nested(d: Dict[str, Any], path: Optional[str]) -> Any:
    if not path:
        return None
    cur = d
    for part in path.split('.'):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur

def coerce_number(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return None
        s = re.sub(r'[^0-9eE+.\-]', '', s)
        try:
            return float(s)
        except ValueError:
            return None
    return None

# ---------------- Deep search ----------------

DEFAULT_TMB_KEYS = [
    'tmb', 'tmbScore', 'TMB', 'tmb_score', 'tumorMutationalBurden',
    ('tmb','score'), ('clinical','tmb'), ('results','tmb'),
    ('analysis','tmb'), ('summary','tmb')
]

DEFAULT_MSI_KEYS = [
    'msi', 'msiScore', 'MSI', 'msi_score', 'microsatelliteInstability',
    ('msi','score'), ('clinical','msi'), ('results','msi'),
    ('analysis','msi'), ('summary','msi')
]

def search_keys(d: Any, target_keys: List[Any]) -> Optional[float]:

    for k in target_keys:
        if isinstance(k, tuple):
            cur = d
            for part in k:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    cur = None
                    break
            num = coerce_number(cur)
            if num is not None:
                return num
        else:
            if isinstance(d, dict) and k in d:
                num = coerce_number(d[k])
                if num is not None:
                    return num

    def _walk(obj):
        if isinstance(obj, dict):
            for k in target_keys:
                if isinstance(k, str) and k in obj:
                    n = coerce_number(obj[k])
                    if n is not None:
                        return n
            for v in obj.values():
                n = _walk(v)
                if n is not None:
                    return n
        elif isinstance(obj, list):
            for item in obj:
                n = _walk(item)
                if n is not None:
                    return n
        return None

    return _walk(d)

# ---------------- Regex fallback ----------------

TMB_REGEXES = [
    r"tmb[^\n\r]*score[^0-9eE+.\-]*([0-9eE+.\-]+)"
]

MSI_REGEXES = [
    r"msi[^\n\r]*score[^0-9eE+.\-]*([0-9eE+.\-]+)"
]

def regex_extract_scores(text: str) -> Tuple[Optional[float], Optional[float]]:
    tmb = None
    msi = None

    for pat in TMB_REGEXES:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            tmb = coerce_number(m.group(1))
            break

    for pat in MSI_REGEXES:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            msi = coerce_number(m.group(1))
            break

    return tmb, msi

# ---------------- File extraction ----------------

def extract_scores_from_uploaded_file(file):

    try:
        # IMPORTANT: reset pointer + read correctly
        file.seek(0)
        text = file.read().decode("utf-8")

        try:
            data = json.loads(text)

            tmb = search_keys(data, DEFAULT_TMB_KEYS)
            msi = search_keys(data, DEFAULT_MSI_KEYS)

            return tmb, msi, None

        except Exception:
            # fallback to regex
            tmb, msi = regex_extract_scores(text)
            return tmb, msi, "json_parse_failed"

    except Exception as e:
        return None, None, str(e)

# ---------------- Processing ----------------

def process_uploaded_files(files):
    rows = []

    for file in files:
        tmb, msi, err = extract_scores_from_uploaded_file(file)
        meta = parse_filename(file.name)

        rows.append({
            'file': file.name,
            'accession': meta['accession'],
            'attempt_number': meta['attempt_number'],
            'attempt_is_repeat': meta['attempt_is_repeat'],
            'attempt_label': meta['attempt_label'],
            'date_yyyymmdd': meta['date_yyyymmdd'],
            'date_iso': meta['date_iso'],
            'library': meta['library'],
            'pool': meta['pool'],
            'tmb_score': tmb,
            'msi_score': msi,
            'error': err,
        })

    return pd.DataFrame(rows)

# ---------------- UI ----------------

st.title("🧬 Compile TMB / MSI 🧪")

st.write("This tool will extract and TMB and MSI values from a batch of NGS secondary output files")

uploaded_files = st.file_uploader(
    "Upload JSON files",
    type=["json"],
    accept_multiple_files=True
)

# ✅ NEW: filename input
output_filename = st.text_input(
    "Output Excel filename",
    value="tmb_msi_scores.xlsx"
)

if uploaded_files:
    if st.button("Process Files"):

        df = process_uploaded_files(uploaded_files)

        st.success(f"Processed {len(df)} files")

        st.dataframe(df)

        # Ensure valid filename
        if not output_filename.endswith(".xlsx"):
            output_filename += ".xlsx"

        output_filename = re.sub(r'[^\w\-.]', '_', output_filename)

        # Create Excel file in memory
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='scores')

        st.download_button(
            label="Download Excel",
            data=output.getvalue(),
            file_name=output_filename,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )