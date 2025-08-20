# solver_or_tools.py
# OR-Tools CP-SAT based scheduler with:
# - binary start variables y[task, start_slot, room]
# - room assignment & no-room conflict
# - consecutive placement for labs (length L)
# - soft objective: minimize teacher gaps (approx via 1-0-1 patterns)
#
# Expected data files in data/:
# - timetable_project_structure.json  (contains periods / days / rooms)
# - teaching_assignments.json         (mapping key -> list of assignments)
#
# Usage:
#   from solver_or_tools import solve_timetable_or_tools
#   result = solve_timetable_or_tools({"branch":"CSE","section":"CSE-A","year":4,"sem":1})
#   result is a dict: {"status": "OPTIMAL"/"FEASIBLE", "schedule": {section: {day: {period: [items]}}}, ...}


import os
import json
from ortools.sat.python import cp_model
from collections import defaultdict


DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')


def load_json(fname):
    with open(os.path.join(DATA_DIR, fname), 'r', encoding='utf-8') as f:
        return json.load(f)


def build_tasks_from_assignments(assignments_map):
    """
    assignments_map: dict key -> list of assignment entries:
    { "CSE-CSE-A-4-1": [ {subjectCode, faculty, type, hoursPerWeek}, ... ], ...}
    We'll convert each subject assignment into one or more *tasks*:
      - For THEORY/PROJECT (no consecutive required): create `hoursPerWeek` tasks each length 1
      - For LAB (consecutive_required): create `hoursPerWeek // lab_block` tasks of length lab_block
        (lab_block=2 by default, meaning labs occupy 2 consecutive periods)
    Each task has:
      - id (string)
      - section_key (the map key)
      - subjectCode, faculty, length (in contiguous periods), type
    """

    tasks = []
    for section_key, arr in assignments_map.items():
        for subj_index, entry in enumerate(arr):
            code = entry.get('subjectCode') or entry.get('code') or entry.get('subject') or 'UNK'
            faculty = entry.get('faculty') or entry.get('teacher') or 'TBA'
            typ = (entry.get('type') or '').upper() or 'THEORY'
            hours = int(entry.get('hours_per_week', 0) or entry.get('hoursPerWeek', 0) or 1)

            # Decide block length for task chunk
            if typ == 'LAB' or entry.get('consecutive_required', False):
                # We'll assume labs are 2-period blocks by default
                block = 2
                # If odd hours, create floor(hours/block) full blocks then one single-hour task
                full_blocks = hours // block
                remainder = hours % block
                for b in range(full_blocks):
                    tid = f"{section_key}__{code}__{faculty}__{subj_index}__blk{b}"
                    tasks.append({
                        'id': tid,
                        'section': section_key,
                        'subject': code,
                        'faculty': faculty,
                        'length': block,
                        'type': typ
                    })
                if remainder > 0:
                    # leftover single-hour task
                    tid = f"{section_key}__{code}__{faculty}__{subj_index}__rem"
                    tasks.append({
                        'id': tid,
                        'section': section_key,
                        'subject': code,
                        'faculty': faculty,
                        'length': remainder,
                        'type': typ
                    })
            else:
                # THEORY/PROJECT -> split into single-period tasks
                for h in range(hours):
                    tid = f"{section_key}__{code}__{faculty}__{subj_index}__p{h}"
                    tasks.append({
                        'id': tid,
                        'section': section_key,
                        'subject': code,
                        'faculty': faculty,
                        'length': 1,
                        'type': typ
                    })
    return tasks


def solve_timetable_or_tools(request_payload,
                             time_limit_seconds=30,
                             lab_block=2,
                             debug=False):
    """
    request_payload example: {"branch":"CSE","section":"CSE-A","year":4,"sem":1}
    This function:
     - loads project structure and teaching_assignments.json
     - builds tasks across all assignments (global schedule) to avoid teacher cross-section clashes
     - solves a CP-SAT model with room allocation and consecutive constraints
     - returns schedule dictionary; the caller can pick the requested section to export
    """

    # Load data
    try:
        structure = load_json('timetable_project_structure.json')
        assignments_map = load_json('teaching_assignments.json')
    except Exception as e:
        return {"status": "ERROR", "message": f"Failed to load data files: {str(e)}"}

    if debug:
        print(f"📊 Loaded {len(assignments_map)} sections from assignments")

    days = structure['time_structure']['days']  # e.g. ["Monday", ...]
    periods_meta = structure['time_structure']['periods']  # list of dicts with id, start_time etc.
    working_periods = structure['time_structure']['working_periods']

    if debug:
        print(f"📅 {len(days)} days, {len(working_periods)} working periods")

    # Build an ordered list of slots (index -> (day, periodId))
    periods_per_day = len(working_periods)
    slot_list = []
    for d in days:
        for p in working_periods:
            slot_list.append((d, p))
    T = len(slot_list)

    # ✅ FIXED: Rooms list from structure - correct keys
    rooms = []
    r_struct = structure.get('rooms', {})
    
    # ✅ Use correct keys from your JSON structure
    for r in r_struct.get('regular', []):
        rooms.append({'name': r, 'type': 'REGULAR'})
    for r in r_struct.get('lab', []):
        rooms.append({'name': r, 'type': 'LAB'})
    for r in r_struct.get('special', []):
        rooms.append({'name': r, 'type': 'SPECIAL'})

    if debug:
        regular_count = len(r_struct.get('regular', []))
        lab_count = len(r_struct.get('lab', []))
        special_count = len(r_struct.get('special', []))
        print(f"🏢 Loaded {len(rooms)} total rooms: {regular_count} regular, {lab_count} lab, {special_count} special")

    # Check if we have rooms
    if not rooms:
        return {"status": "ERROR", "message": "No rooms found in structure file - cannot generate schedule"}

    # Tasks
    tasks = build_tasks_from_assignments(assignments_map)
    if debug:
        print(f"📋 Generated {len(tasks)} tasks from assignments")
        
    if not tasks:
        return {"status": "ERROR", "message": "No tasks found - check teaching assignments data"}

    # Map slot indices that are valid start positions for a given length:
    # start positions must not cross day boundaries. We'll compute for each day the start indices.
    day_start_indices = {}
    idx = 0
    for d in days:
        day_start_indices[d] = idx
        idx += periods_per_day

    # Pre-calc permitted starts per task length: for each day d, starts in [dstart, dstart + periods_per_day - length]
    valid_starts_for_length = {}
    for L in set(t['length'] for t in tasks):
        valid = []
        for d_idx, d in enumerate(days):
            day_start = d_idx * periods_per_day
            last_start = day_start + (periods_per_day - L)
            for s in range(day_start, last_start + 1):
                valid.append(s)
        valid_starts_for_length[L] = valid

    if debug:
        print(f"🔧 Building CP-SAT model with {len(tasks)} tasks and {len(rooms)} rooms...")

    # Create CP model
    model = cp_model.CpModel()

    # y_vars[(task_idx, start_slot, room_idx)] = Bool
    y_vars = {}
    task_index_of_id = {}
    for ti, task in enumerate(tasks):
        task_index_of_id[task['id']] = ti
        L = task['length']
        valid_starts = valid_starts_for_length[L]
        for s in valid_starts:
            for r_idx, room in enumerate(rooms):
                # Simple heuristic: if room is LAB but task length==1 and task type not LAB, we still allow (lab can host theory)
                # If room is REGULAR and task length>1 (lab block) allow but ideally we prefer lab rooms; leave all allowed
                key = (ti, s, r_idx)
                y_vars[key] = model.NewBoolVar(f"y_t{ti}_s{s}_r{r_idx}")

    if debug:
        print(f"🔢 Created {len(y_vars)} decision variables")

    # Each task must be scheduled exactly once (select exactly one start & room)
    for ti, task in enumerate(tasks):
        relevant = [y_vars[k] for k in y_vars if k[0] == ti]
        if not relevant:
            # no placement possible for this task (e.g. length>periods_per_day)
            return {"status": "ERROR", "message": f"No valid start positions for task {task['id']} (length {task['length']})"}
        model.Add(sum(relevant) == 1)

    # Teacher conflict: for each teacher and each slot ensure they teach at most one task
    # For a teacher, slot t_idx, any y_vars that imply occupying slot t_idx contribute
    teacher_task_idx = defaultdict(list)
    for ti, task in enumerate(tasks):
        teacher_task_idx[task['faculty']].append(ti)

    # Build helper: for each slot index s_idx, list all y_vars that occupy it
    slot_occupancy_vars = defaultdict(list)  # slot_idx -> [bool vars]
    for (ti, start, r_idx), y in y_vars.items():
        L = tasks[ti]['length']
        for k in range(L):
            slot_idx = start + k
            slot_occupancy_vars[slot_idx].append(y)

    # For each teacher and slot index -> sum of y for tasks taught by the teacher occupying slot <= 1
    for teacher, t_idxs in teacher_task_idx.items():
        for slot_idx in range(T):
            contributing = []
            for ti in t_idxs:
                # find y_vars for task ti that occupy slot_idx
                for s in valid_starts_for_length[tasks[ti]['length']]:
                    # the start s occupies slot_idx if s <= slot_idx < s+L
                    L = tasks[ti]['length']
                    if s <= slot_idx < s + L:
                        for r_idx in range(len(rooms)):
                            key = (ti, s, r_idx)
                            if key in y_vars:
                                contributing.append(y_vars[key])
            if contributing:
                model.Add(sum(contributing) <= 1)

    # Room conflict: for each room and slot index sum tasks occupying that room/slot <= 1
    for r_idx in range(len(rooms)):
        for slot_idx in range(T):
            contributing = []
            # iterate over all tasks and possible starts that would occupy slot_idx in r_idx
            for ti, task in enumerate(tasks):
                L = task['length']
                valid_starts = valid_starts_for_length[L]
                for s in valid_starts:
                    if s <= slot_idx < s + L:
                        key = (ti, s, r_idx)
                        if key in y_vars:
                            contributing.append(y_vars[key])
            if contributing:
                model.Add(sum(contributing) <= 1)

    # Section conflict: tasks belonging to the same section should not overlap either
    section_tasks = defaultdict(list)
    for ti, task in enumerate(tasks):
        section_tasks[task['section']].append(ti)

    for section, tlist in section_tasks.items():
        for slot_idx in range(T):
            contributing = []
            for ti in tlist:
                L = tasks[ti]['length']
                for s in valid_starts_for_length[L]:
                    if s <= slot_idx < s + L:
                        for r_idx in range(len(rooms)):
                            key = (ti, s, r_idx)
                            if key in y_vars:
                                contributing.append(y_vars[key])
            if contributing:
                model.Add(sum(contributing) <= 1)

    # Soft objective: minimize teacher gaps using local pattern detection
    # We'll construct b_teacher_slot[teacher, slot] boolean = 1 if teacher assigned at slot
    teachers = list(teacher_task_idx.keys())
    teacher_index = {t: i for i, t in enumerate(teachers)}
    b_teacher_slot = {}
    for tname in teachers:
        for slot_idx in range(T):
            b_teacher_slot[(tname, slot_idx)] = model.NewBoolVar(f"b_{tname}_s{slot_idx}")

    # Link b_teacher_slot to y_vars: sum of y_vars for tasks by teacher occupying slot >= b and <= bigM * b
    BIG = 1000
    for tname in teachers:
        for slot_idx in range(T):
            contributing = []
            for ti in teacher_task_idx[tname]:
                L = tasks[ti]['length']
                for s in valid_starts_for_length[L]:
                    if s <= slot_idx < s + L:
                        for r_idx in range(len(rooms)):
                            key = (ti, s, r_idx)
                            if key in y_vars:
                                contributing.append(y_vars[key])
            if contributing:
                model.Add(sum(contributing) >= b_teacher_slot[(tname, slot_idx)])
                model.Add(sum(contributing) <= BIG * b_teacher_slot[(tname, slot_idx)])
            else:
                # no contributing -> force b to 0
                model.Add(b_teacher_slot[(tname, slot_idx)] == 0)

    # Now define gap detection per teacher per day using 1-0-1 pattern approximation:
    # For each teacher and each day, for i in 0..P-3:
    # gap_i = b[i] AND (1 - b[i+1]) AND (OR_{j>i+1} b[j])
    gap_vars = []
    for tname in teachers:
        for d_idx, d in enumerate(days):
            day_base = d_idx * periods_per_day
            for i in range(periods_per_day - 2):
                s0 = day_base + i
                s1 = day_base + i + 1
                # later_any = OR_{j = i+2 .. end} b[j]
                later_any = model.NewBoolVar(f"later_any_{tname}_{d}_{i}")
                later_list = [b_teacher_slot[(tname, day_base + j)] for j in range(i+2, periods_per_day)]
                if later_list:
                    # sum >= later_any and sum <= BIG * later_any
                    model.Add(sum(later_list) >= later_any)
                    model.Add(sum(later_list) <= BIG * later_any)
                else:
                    model.Add(later_any == 0)

                gap = model.NewBoolVar(f"gap_{tname}_{d}_{i}")
                # gap <= b[s0], gap <= 1-b[s1], gap <= later_any
                model.Add(gap <= b_teacher_slot[(tname, s0)])
                # 1 - b[s1] is non-linear; but b[s1] is bool so (1 - b) is linear via transformation
                not_b_s1 = model.NewBoolVar(f"notb_{tname}_{d}_{i}")
                model.Add(not_b_s1 + b_teacher_slot[(tname, s1)] == 1)
                model.Add(gap <= not_b_s1)
                model.Add(gap <= later_any)
                # enforce gap >= b[s0] + not_b_s1 + later_any - 2   (if all 3 true then gap must be 1)
                model.Add(gap >= b_teacher_slot[(tname, s0)] + not_b_s1 + later_any - 2)
                gap_vars.append(gap)

    # Objective: primary minimize total gaps
    total_gaps = sum(gap_vars)
    # Also optional second objective: minimize number of room changes or balance load
    # We'll set solver objective to minimize total_gaps
    model.Minimize(total_gaps)

    if debug:
        print(f"🎯 Added {len(teachers)} teachers, {len(gap_vars)} gap variables")
        print("🚀 Starting solver...")

    # Solve
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = max(1, os.cpu_count() - 1)
    status = solver.Solve(model)

    status_str = {cp_model.OPTIMAL: "OPTIMAL",
                  cp_model.FEASIBLE: "FEASIBLE",
                  cp_model.INFEASIBLE: "INFEASIBLE",
                  cp_model.MODEL_INVALID: "MODEL_INVALID",
                  cp_model.UNKNOWN: "UNKNOWN"}.get(status, str(status))

    if debug:
        print(f"✅ Solver status: {status_str}")
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            print(f"📊 Total gaps (objective): {solver.ObjectiveValue()}")
        else:
            print("❌ No solution found - check constraints or increase time limit")

    # Build human-readable schedule: section -> day -> period -> list of items
    schedule = defaultdict(lambda: {d: {p: [] for p in working_periods} for d in days})

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # For each chosen y var = 1, mark occupied slots
        assigned_count = 0
        for (ti, s, r_idx), yvar in y_vars.items():
            if solver.Value(yvar) == 1:
                assigned_count += 1
                task = tasks[ti]
                L = task['length']
                room = rooms[r_idx]['name']
                for k in range(L):
                    slot_idx = s + k
                    day, pid = slot_list[slot_idx]
                    schedule[task['section']][day][pid].append({
                        'task_id': task['id'],
                        'subject': task['subject'],
                        'faculty': task['faculty'],
                        'room': room,
                        'length': L
                    })
        
        if debug:
            print(f"📅 Assigned {assigned_count} tasks to schedule")
            sections_with_schedule = [k for k, v in schedule.items() if any(any(periods.values()) for periods in v.values())]
            print(f"📚 Generated schedules for {len(sections_with_schedule)} sections: {sections_with_schedule}")
    else:
        return {"status": status_str, "message": "No feasible solution found within time limit."}

    return {
        "status": status_str,
        "objective_gaps": solver.ObjectiveValue() if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else None,
        "schedule": schedule,
        "meta": {
            "days": days,
            "working_periods": working_periods,
            "rooms": rooms,
            "total_tasks": len(tasks),
            "total_sections": len(assignments_map)
        }
    }


if __name__ == "__main__":
    # quick local test
    out = solve_timetable_or_tools({}, time_limit_seconds=20, debug=True)
    import pprint
    pprint.pprint({k: {d: {p: v for p, v in schedule_d.items() if v} for d, schedule_d in v.items()} for k, v in out['schedule'].items()})