# server.py
"""
Production Flask server for College Timetable Scheduler
- Endpoints:
  GET  /api/load-assignments           -> returns teaching_assignments.json
  POST /api/generate                   -> runs solver (OR-Tools) and returns schedule JSON
  POST /api/export-xlsx                -> returns an .xlsx file for provided schedule (or last one)
  POST /api/export-pdf                 -> returns a .pdf file for provided schedule (or last one)
  GET  /downloads/<filename>           -> serve generated exports (optional)
  GET  /                                  -> serves frontend (if frontend placed at ../frontend)

Notes:
- Requires solver module solver_or_tools.py providing solve_timetable_or_tools(payload, ...)
- Requires Python packages: flask, flask_cors, pandas, openpyxl, reportlab, ortools (for solver)
"""

import os
import json
import logging
import tempfile
import datetime
from pathlib import Path
from flask import Flask, request, jsonify, send_file, send_from_directory, abort
from flask_cors import CORS
from typing import Dict, Any, Optional

# Import your solver module (should be in backend/ as solver_or_tools.py)
# The function signature expected: solve_timetable_or_tools(payload, time_limit_seconds=30, debug=False)
try:
    from solver_or_tools import solve_timetable_or_tools
except Exception as e:
    # If solver not present, we'll still run for client/generators but log the import error.
    solve_timetable_or_tools = None
    solver_import_error = e

# Excel & PDF helpers
import pandas as pd
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.styles import Alignment, Font, Border, Side
from reportlab.lib.pagesizes import landscape, A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet

# -----------------------
# Configuration & Setup
# -----------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = (BASE_DIR / 'data').resolve()
FRONTEND_DIR = (BASE_DIR / '..' / 'frontend').resolve()
EXPORTS_DIR = (BASE_DIR / 'exports').resolve()
EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

LOG_LEVEL = logging.INFO

logging.basicConfig(level=LOG_LEVEL,
                    format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger("timetable-server")

app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path='/')
CORS(app)

# Keep last generated schedule in memory for quick export if user doesn't supply it
LAST_GENERATED = {
    "timestamp": None,
    "payload": None,
    "result": None  # the solver's returned dict
}


# -----------------------
# Utility helpers
# -----------------------
def load_json_file(fname: str) -> Any:
    path = DATA_DIR / fname
    if not path.exists():
        logger.warning("Data file not found: %s", path)
        return None
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def safe_filename(prefix: str, ext: str = "xlsx") -> str:
    now = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{now}.{ext}"


def validate_generate_payload(payload: dict) -> Optional[str]:
    # very light validation: require branch and section OR allow global run (no branch/section)
    if not isinstance(payload, dict):
        return "Payload must be JSON object."
    # Accept requests to produce global schedule if they set global=true or omit branch/section
    # But when specifying a section, require branch, section, year, sem present
    if payload.get("global", False):
        return None
    # If user wants a single-section schedule:
    if not payload.get("branch") or not payload.get("section") or 'year' not in payload or 'sem' not in payload:
        return "Please provide 'branch', 'section', 'year', and 'sem' (or set 'global': true)."
    return None


# -----------------------
# Endpoints
# -----------------------
@app.route('/api/load-assignments', methods=['GET'])
def api_load_assignments():
    """Return teaching_assignments.json (semester-fixed teacher -> subject assignments)."""
    data = load_json_file('teaching_assignments.json')
    if data is None:
        return jsonify({"error": "teaching_assignments.json not found on server."}), 404
    return jsonify(data)


@app.route('/api/generate', methods=['POST'])
def api_generate():
    """
    Run the solver (OR-Tools backend) and return schedule JSON.
    Request JSON:
      {
        "branch": "CSE",
        "section": "CSE-A",
        "year": 4,
        "sem": 1,
        "mode": "backend" | "client",   # optional; default backend
        "time_limit_seconds": 30,      # optional
        "global": false                # optional, run global schedule if true
      }
    Response: solver output dictionary with keys "status", "schedule", "meta", ...
    """
    payload = request.get_json(force=True, silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON payload"}), 400

    err = validate_generate_payload(payload)
    if err:
        return jsonify({"error": err}), 400

    mode = payload.get('mode', 'backend')

    # If user asked for client mode, run a simple server-side greedy algorithm (fallback)
    if mode == 'client' or solve_timetable_or_tools is None:
        if solve_timetable_or_tools is None:
            logger.warning("OR-Tools solver not available: %s", solver_import_error)
        logger.info("Running lightweight (server) greedy scheduler (mode=client).")
        try:
            schedule_res = run_lightweight_server_greedy(payload)
        except Exception as e:
            logger.exception("Client-mode generation failed: %s", e)
            return jsonify({"error": "Client-mode generation failed", "detail": str(e)}), 500
    else:
        # Backend mode: use OR-Tools solver. This solver expects to find data/teaching_assignments.json etc.
        if not callable(solve_timetable_or_tools):
            return jsonify({"error": "Backend solver not available on server."}), 500

        time_limit = int(payload.get('time_limit_seconds', 30))
        try:
            logger.info("Calling backend solver (OR-Tools) with time_limit=%ss", time_limit)
            schedule_res = solve_timetable_or_tools(payload, time_limit_seconds=time_limit, debug=True)
            logger.info(f"🔍 SOLVER RESULT: {schedule_res}")

        except Exception as e:
            logger.exception("Backend solver encountered an error: %s", e)
            return jsonify({"error": "Backend solver failed", "detail": str(e)}), 500

    # Save last result for quick export
    LAST_GENERATED['timestamp'] = datetime.datetime.utcnow().isoformat()
    LAST_GENERATED['payload'] = payload
    LAST_GENERATED['result'] = schedule_res

    return jsonify({
        "status": "ok",
        "solver": "backend" if mode == 'backend' else 'client',
        "timestamp": LAST_GENERATED['timestamp'],
        "result": schedule_res
    })


@app.route('/api/export-xlsx', methods=['POST'])
def api_export_xlsx():
    """
    Exports an XLSX for a requested section or for a supplied schedule.
    Accepts JSON body:
      {
        "section_key": "CSE-CSE-A-4-1",   # optional; if present pick that section from schedule
        "schedule": { ... }               # optional: pass a schedule object instead of using last generated
      }
    Returns: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet
    """
    payload = request.get_json(force=True, silent=True) or {}
    schedule = payload.get('schedule') or (LAST_GENERATED.get('result') and LAST_GENERATED['result'].get('schedule'))
    if not schedule:
        return jsonify({"error": "No schedule provided and no generated schedule found. Run /api/generate first or pass schedule in request."}), 400

    section_key = payload.get('section_key')  # e.g. "CSE-CSE-A-4-1"
    # If section_key provided, narrow down schedule to that section only for the sheet name
    try:
        # load structure for periods/days metadata
        structure = load_json_file('timetable_project_structure.json') or {}
        days = structure.get('time_structure', {}).get('days', [])
        working_periods = structure.get('time_structure', {}).get('working_periods', [])
    except Exception as e:
        logger.warning("Could not load timetable_project_structure.json: %s", e)
        days, working_periods = [], []

    # If schedule is nested as section->day->period, leave as-is.
    # If schedule is in another format, attempt to transform (best-effort)
    try:
        # generate a workbook in temp file
        tmpf = tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx")
        tmp_path = tmpf.name
        tmpf.close()
        create_excel_from_schedule(schedule, tmp_path, days=days, periods=working_periods, section_key=section_key)
        filename = os.path.basename(tmp_path)
        resp = send_file(tmp_path, as_attachment=True, attachment_filename=(payload.get('filename') or safe_filename('timetable', 'xlsx')))
        # schedule file will remain on disk (we don't delete immediately so client can download). Periodic cleanup can be implemented.
        logger.info("Generated XLSX: %s", tmp_path)
        return resp
    except Exception as e:
        logger.exception("Failed to export XLSX: %s", e)
        return jsonify({"error": "Failed to export XLSX", "detail": str(e)}), 500


@app.route('/api/export-pdf', methods=['POST'])
def api_export_pdf():
    """
    Exports schedule as a printable PDF. Accepts same payload as /api/export-xlsx
    """
    payload = request.get_json(force=True, silent=True) or {}
    schedule = payload.get('schedule') or (LAST_GENERATED.get('result') and LAST_GENERATED['result'].get('schedule'))
    if not schedule:
        return jsonify({"error": "No schedule provided and no generated schedule found. Run /api/generate first or pass schedule in request."}), 400

    section_key = payload.get('section_key')
    structure = load_json_file('timetable_project_structure.json') or {}
    days = structure.get('time_structure', {}).get('days', [])
    working_periods = structure.get('time_structure', {}).get('working_periods', [])

    try:
        tmpf = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
        tmp_path = tmpf.name
        tmpf.close()
        create_pdf_from_schedule(schedule, tmp_path, days=days, periods=working_periods, section_key=section_key)
        logger.info("Generated PDF: %s", tmp_path)
        return send_file(tmp_path, as_attachment=True, attachment_filename=(payload.get('filename') or safe_filename('timetable', 'pdf')))
    except Exception as e:
        logger.exception("Failed to export PDF: %s", e)
        return jsonify({"error": "Failed to export PDF", "detail": str(e)}), 500


@app.route('/downloads/<path:filename>', methods=['GET'])
def downloads(filename):
    """Serve files from exports directory (optional)."""
    path = EXPORTS_DIR / filename
    if not path.exists():
        abort(404)
    return send_from_directory(str(EXPORTS_DIR), filename, as_attachment=True)


@app.route('/', methods=['GET'])
def index():
    """Serve frontend index.html if the frontend directory exists."""
    if FRONTEND_DIR.exists():
        return send_from_directory(str(FRONTEND_DIR), 'index.html')
    return "Frontend not found on server. Place files under ../frontend", 404


# -----------------------
# Supporting helper functions
# -----------------------
def run_lightweight_server_greedy(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    A simple server-side greedy scheduler for quick responses when OR-Tools is not available
    The algorithm mirrors the client greedy approach: fills first-available day/period slots,
    uses lab rooms for LAB subjects, and avoids teacher/room conflicts using an in-memory busy map.
    This function operates on data/teaching_assignments.json and data/timetable_project_structure.json
    Returns a structure similar to the OR-Tools solver output:
      { "status": "FEASIBLE", "schedule": { section_key: { day: { period: [item,...] } } }, "meta": {...} }
    """
    structure = load_json_file('timetable_project_structure.json') or {}
    assignments_map = load_json_file('teaching_assignments.json') or {}

    days = structure.get('time_structure', {}).get('days', [])
    working_periods = structure.get('time_structure', {}).get('working_periods', [])
    rooms_struct = structure.get('rooms', {})
    regular_rooms = rooms_struct.get('regular_classrooms', []) or []
    lab_rooms = rooms_struct.get('lab_rooms', []) or []
    all_rooms = regular_rooms + lab_rooms + (rooms_struct.get('special_rooms') or [])

    # Build teacher/room busy maps across all assignments we know so teacher clashes across sections avoided
    teacher_busy = {d: {p: set() for p in working_periods} for d in days}
    room_busy = {d: {p: set() for p in working_periods} for d in days}
    schedule = {}

    # We'll place tasks for all sections present in assignments_map, but user may request just one section
    for section_key, assign_list in assignments_map.items():
        # initialize schedule grid for section
        schedule[section_key] = {d: {p: [] for p in working_periods} for d in days}
        for a in assign_list:
            subj = a.get('subjectCode') or a.get('code') or a.get('subject')
            faculty = a.get('faculty') or a.get('teacher') or 'TBA'
            typ = (a.get('type') or 'THEORY').upper()
            hours = int(a.get('hoursPerWeek', 1))
            if typ == 'LAB':
                block = 2
                to_place = hours
                # For labs place as many 2-period blocks as possible
                while to_place >= block:
                    placed = False
                    for d in days:
                        for idx in range(len(working_periods)-1):
                            p1 = working_periods[idx]; p2 = working_periods[idx+1]
                            if p1 == 'LUNCH' or p2 == 'LUNCH': continue
                            if schedule[section_key][d][p1] or schedule[section_key][d][p2]: continue
                            # find free lab room
                            room = next((r for r in lab_rooms if r not in room_busy[d][p1] and r not in room_busy[d][p2]), None)
                            if room is None:
                                room = next((r for r in all_rooms if r not in room_busy[d][p1] and r not in room_busy[d][p2]), None)
                            if room is None:
                                continue
                            if faculty in teacher_busy[d][p1] or faculty in teacher_busy[d][p2]:
                                continue
                            # assign
                            schedule[section_key][d][p1] = [{'subject': subj, 'faculty': faculty, 'room': room, 'length': 2}]
                            schedule[section_key][d][p2] = [{'spanCont': True}]
                            teacher_busy[d][p1].add(faculty); teacher_busy[d][p2].add(faculty)
                            room_busy[d][p1].add(room); room_busy[d][p2].add(room)
                            placed = True
                            break
                        if placed:
                            break
                    if not placed:
                        # cannot place this block: break to avoid infinite loop
                        break
                    to_place -= block
                # if remainder 1 hour, treat as single slot below
                if to_place == 1:
                    hours = 1
                else:
                    continue  # all hours handled
            # THEORY / PROJECT single-slot placements
            remaining = hours
            for d in days:
                if remaining <= 0: break
                for p in working_periods:
                    if p == 'LUNCH': continue
                    if schedule[section_key][d][p]: continue
                    # pick a free regular room
                    room = next((r for r in regular_rooms if r not in room_busy[d][p]), None)
                    if room is None:
                        room = next((r for r in all_rooms if r not in room_busy[d][p]), None)
                    if room is None: continue
                    if faculty in teacher_busy[d][p]: continue
                    schedule[section_key][d][p] = [{'subject': subj, 'faculty': faculty, 'room': room, 'length': 1}]
                    teacher_busy[d][p].add(faculty)
                    room_busy[d][p].add(room)
                    remaining -= 1
                    if remaining <= 0: break
            if remaining > 0:
                logger.warning("Could not place all hours for %s in section %s (left %s)", subj, section_key, remaining)
    return {"status": "FEASIBLE", "schedule": schedule, "meta": {"method": "greedy_server"}}


def create_excel_from_schedule(schedule: Dict[str, Any], out_path: str, days=None, periods=None, section_key: Optional[str] = None):
    """
    Create an XLSX file at out_path from schedule dict.
    schedule: either dict(section_key->{day->{period: [items...]}}) OR dict(day->{period:items}) for single section
    days, periods: lists from timetable_project_structure.json (if None will infer)
    section_key: optional preferred section key to put as sheet name
    """
    # If schedule is a dict of sections, select one if section_key provided
    if section_key:
        if section_key in schedule:
            schedule_to_use = {section_key: schedule[section_key]}
        else:
            # maybe server returned nested object with single key; find matching
            schedule_to_use = {k: v for k, v in schedule.items() if k == section_key}
            if not schedule_to_use:
                # fallback: use whole schedule as-is
                schedule_to_use = schedule
    else:
        schedule_to_use = schedule

    # We'll write one sheet per top-level key (section)
    wb = Workbook()
    # remove default sheet
    default = wb.active
    wb.remove(default)

    # Determine days/periods if not passed
    if not days or not periods:
        structure = load_json_file('timetable_project_structure.json') or {}
        days = days or structure.get('time_structure', {}).get('days', [])
        periods = periods or structure.get('time_structure', {}).get('working_periods', [])

    for sec_key, sec_sched in schedule_to_use.items():
        ws = wb.create_sheet(title=(sec_key[:31] if len(sec_key) > 31 else sec_key))
        # Header rows like your sample
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=1 + len(periods))
        ws.cell(row=1, column=1, value="HYDERABAD INSTITUTE OF TECHNOLOGY & MANAGEMENT")
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=1 + len(periods))
        ws.cell(row=2, column=1, value=f"CLASS TIME TABLE – A.Y – {datetime.date.today().year}-{str(datetime.date.today().year+1)[-2:]}")
        ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=1 + len(periods))
        ws.cell(row=3, column=1, value=f"{sec_key}")

        # Period row (heading)
        ws.cell(row=4, column=1, value="PERIOD / DAY")
        for j, pid in enumerate(periods):
            ws.cell(row=4, column=2 + j, value=str(pid))

        # Now day rows starting at row 5
        row_idx = 5
        for d in days:
            ws.cell(row=row_idx, column=1, value=d)
            for j, pid in enumerate(periods):
                target_cell = ws.cell(row=row_idx, column=2 + j)
                # sec_sched might be dictionary day->period->list OR already single cell strings
                cell_val = ""
                period_slot = None
                if isinstance(sec_sched, dict):
                    period_slot = sec_sched.get(d, {}).get(pid)
                if period_slot is None:
                    cell_val = ""
                else:
                    # slot could be list (multiple items) or single dict or marker spanCont
                    if isinstance(period_slot, list):
                        parts = []
                        for it in period_slot:
                            if isinstance(it, dict):
                                subj = it.get('subject') or it.get('subjectCode') or ''
                                fac = it.get('faculty') or it.get('facultyName') or ''
                                room = it.get('room') or it.get('roomNumber') or it.get('room', '')
                                parts.append(" / ".join([p for p in [subj, fac, room] if p]))
                            else:
                                parts.append(str(it))
                        cell_val = "\n".join(parts)
                    elif isinstance(period_slot, dict):
                        if period_slot.get('spanCont'):
                            cell_val = ""
                        else:
                            subj = period_slot.get('subject') or ''
                            fac = period_slot.get('faculty') or period_slot.get('faculty', '') or ''
                            room = period_slot.get('room') or (period_slot.get('room', {}) .get('number') if isinstance(period_slot.get('room'), dict) else '')
                            cell_val = "\n".join([p for p in [subj, fac, room] if p])
                    else:
                        cell_val = str(period_slot)
                target_cell.value = cell_val
                target_cell.alignment = Alignment(wrap_text=True, horizontal='center', vertical='center')
            row_idx += 1

        # Styling: column widths
        ws.column_dimensions[get_column_letter(1)].width = 18
        for j in range(len(periods)):
            ws.column_dimensions[get_column_letter(2 + j)].width = 28

        # Thin borders around used range
        thin = Side(border_style="thin", color="000000")
        max_row = row_idx - 1
        max_col = 1 + len(periods)
        for r in range(4, max_row + 1):
            for c in range(1, max_col + 1):
                ws.cell(row=r, column=c).border = Border(top=thin, left=thin, right=thin, bottom=thin)

    wb.save(out_path)
    logger.debug("Saved Excel to %s", out_path)


def create_pdf_from_schedule(schedule: Dict[str, Any], out_path: str, days=None, periods=None, section_key: Optional[str] = None):
    """
    Create a simple multi-page PDF using ReportLab. One section per page.
    This produces a readable table landscape A4.
    """
    if section_key:
        if section_key in schedule:
            schedule_to_use = {section_key: schedule[section_key]}
        else:
            schedule_to_use = schedule
    else:
        schedule_to_use = schedule

    if not days or not periods:
        structure = load_json_file('timetable_project_structure.json') or {}
        days = days or structure.get('time_structure', {}).get('days', [])
        periods = periods or structure.get('time_structure', {}).get('working_periods', [])

    doc = SimpleDocTemplate(out_path, pagesize=landscape(A4), rightMargin=18, leftMargin=18, topMargin=18, bottomMargin=18)
    style = getSampleStyleSheet()
    elems = []

    for sec_key, sec_sched in schedule_to_use.items():
        elems.append(Paragraph("Hyderabad Institute of Technology & Management", style['Title']))
        elems.append(Paragraph(f"Class Time Table — {sec_key}", style['Heading3']))
        elems.append(Spacer(1, 6))

        # Build table: header row + day rows
        header = ['DAY'] + [str(p) for p in periods]
        data = [header]
        for d in days:
            row = [d]
            for p in periods:
                cell_val = ""
                period_slot = None
                if isinstance(sec_sched, dict):
                    period_slot = sec_sched.get(d, {}).get(p)
                if period_slot is None:
                    cell_val = ""
                else:
                    if isinstance(period_slot, list):
                        parts = []
                        for it in period_slot:
                            if isinstance(it, dict):
                                subj = it.get('subject') or ''
                                fac = it.get('faculty') or ''
                                room = it.get('room') or ''
                                parts.append(", ".join([x for x in [subj, fac, room] if x]))
                            else:
                                parts.append(str(it))
                        cell_val = "\n".join(parts)
                    elif isinstance(period_slot, dict):
                        if period_slot.get('spanCont'):
                            cell_val = ""
                        else:
                            subj = period_slot.get('subject') or ''
                            fac = period_slot.get('faculty') or ''
                            room = period_slot.get('room') or (period_slot.get('room', {}).get('number') if isinstance(period_slot.get('room'), dict) else '')
                            cell_val = "\n".join([x for x in [subj, fac, room] if x])
                    else:
                        cell_val = str(period_slot)
                row.append(cell_val)
            data.append(row)

        # Table styling
        tbl = Table(data, repeatRows=1)
        tbl_style = TableStyle([
            ('GRID', (0,0), (-1,-1), 0.5, colors.black),
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e0e0e0')),
            ('VALIGN', (0,0), (-1,-1), 'TOP'),
            ('ALIGN', (0,0), (-1,0), 'CENTER'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('LEFTPADDING', (0,0), (-1,-1), 4),
            ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ])
        tbl.setStyle(tbl_style)
        elems.append(tbl)
        elems.append(Spacer(1, 18))
        # Force page break between sections
    doc.build(elems)
    logger.debug("Saved PDF to %s", out_path)


# -----------------------
# Run the app
# -----------------------
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Run timetable backend server")
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', default=5000, type=int)
    parser.add_argument('--debug', action='store_true')
    args = parser.parse_args()

    if solve_timetable_or_tools is None:
        logger.warning("solver_or_tools not importable: %s. Backend solver endpoints will fallback to client greedy or return errors.", solver_import_error)

    logger.info("Starting server on %s:%s", args.host, args.port)
    app.run(host=args.host, port=args.port, debug=args.debug)
