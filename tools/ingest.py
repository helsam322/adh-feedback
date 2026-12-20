"""Merge an attendance/feedback + projects export (.xlsx) into the encrypted store.

Rules (same as the first import):
  * students are keyed by Student ID; rows without a valid ID go to `pending` and never get a page
  * session date comes from the tab name ("Student Attendance 7 Nov,2026"), because cell dates are day/month swapped
  * a session is new if (ID, date, lesson, feedback) is new; exact duplicates are skipped
  * a project is identified by (ID, Uploaded At); re-importing refreshes its (expiring) links
"""
import csv, io, re, datetime
import openpyxl

ID_RE = re.compile(r"^[A-Z]{2,}\d*-S-\d+")
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
ALIASES = {
    "id": ["Student ID"], "name": ["Student Name"], "date": ["Start Date"], "lesson": ["Lesson Name", "Topic Covered"],
    "tutor": ["Tutor Name"], "tutor_id": ["Tutor ID"], "attended": ["Student Attended"], "score": ["Feedback Score"],
    "ratings": ["Tutor Skill Ratings"], "feedback": ["Tutor Feedback", "Tutor Comment"], "grade": ["Grade Name", "Grade"],
    "group": ["Group Slug"], "level": ["Level"], "cover": ["Cover"], "images": ["Images"], "file": ["File URL"],
    "uploaded": ["Uploaded At"], "title": ["Title"], "description": ["Description"], "url": ["URL"],
}


def norm(v):
    if v is None:
        return ""
    if isinstance(v, datetime.datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return re.sub(r"[​\s]+", " ", str(v)).strip()


def tab_date(title):
    m = re.search(r"(\d{1,2})\s*([A-Za-z]{3})[a-z]*[ ,]*(\d{4})", title)
    if not m or m.group(2).lower() not in MONTHS:
        return None
    return f"{m.group(3)}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"


def grade_of(v):
    return norm(v).replace(" Groups", "").replace("Grade ", "")


def sheets_of(data: bytes):
    """(title, rows) for every tab of an .xlsx, or the single table of a .csv export."""
    if data[:2] == b"PK":
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        return [(ws.title, list(ws.iter_rows(values_only=True))) for ws in wb.worksheets]
    text = data.decode("utf-8-sig")
    return [("Projects CSV", [tuple(r) for r in csv.reader(io.StringIO(text))])]


def ingest(store: dict, xlsx_bytes: bytes) -> dict:
    S, sessions, projects = store["students"], store["sessions"], store["projects"]
    ses_keys = {(x["id"], x["date"], x["lesson"] or "", x["feedback"] or "") for x in sessions}
    prj_idx = {(p["id"], p["uploaded_at"]): i for i, p in enumerate(projects)}
    pen_keys = {tuple(p) for p in store["pending"]}
    tutor_by_id, group_grade = {}, {}
    grade_group = {}
    for st in S.values():                                   # grade → group from students in one group
        if st.get("grade") and "," not in st["grade"] and st.get("group") and "," not in st["group"]:
            grade_group.setdefault(st["grade"], st["group"])
    stats = dict(held_sessions=0, tabs=0, new_sessions=0, new_projects=0, refreshed_projects=0, new_students=0, pending=0, changed=set())

    tables = sheets_of(xlsx_bytes)
    for title, rows in tables:                             # grade → group from every tab first
        if len(rows) < 2:
            continue
        h = [norm(x) for x in rows[0]]
        gi = next((h.index(n) for n in ALIASES["grade"] if n in h), None)
        si = h.index("Group Slug") if "Group Slug" in h else None
        if gi is not None and si is not None and "Cover" not in h:
            for r in rows[1:]:
                if gi < len(r) and si < len(r) and norm(r[gi]) and norm(r[si]):
                    grade_group[grade_of(r[gi])] = norm(r[si])
    for title, rows in tables:
        if len(rows) < 2:
            continue
        head = [norm(h) for h in rows[0]]
        col = {}
        for k, names in ALIASES.items():
            for n in names:
                if n in head:
                    col[k] = head.index(n)
                    break
        if "id" not in col:
            continue
        stats["tabs"] += 1
        g = lambda r, k: norm(r[col[k]]) if k in col and col[k] < len(r) else ""
        for r in rows[1:]:
            if g(r, "tutor_id") and g(r, "tutor"):
                tutor_by_id[g(r, "tutor_id")] = g(r, "tutor")
            if g(r, "group") and g(r, "grade"):
                group_grade[g(r, "group")] = grade_of(g(r, "grade"))
                grade_group[grade_of(g(r, "grade"))] = g(r, "group")
        is_projects = "cover" in col and "uploaded" in col
        tdate = tab_date(title)
        seen_here = set()
        # A group whose session has no score and no comment for ANY student has not been filled in by
        # the tutor yet (attendance then defaults to "No"): hold it back until feedback is entered.
        unfilled = set()
        if not is_projects and "group" in col:
            filled = {}
            for r in rows[1:]:
                grp = (g(r, "group"), g(r, "lesson"))
                sc = r[col["score"]] if "score" in col and col["score"] < len(r) else None
                filled[grp] = filled.get(grp, False) or isinstance(sc, (int, float)) or bool(g(r, "feedback"))
            unfilled = {k for k, v in filled.items() if not v}
        for r in rows[1:]:
            if not any(v not in (None, "") for v in r):
                continue
            sid, name = g(r, "id"), g(r, "name")
            if not ID_RE.match(sid):
                pr = (sid, name, title, g(r, "feedback"))
                if pr not in pen_keys:
                    store["pending"].append(list(pr)); pen_keys.add(pr); stats["pending"] += 1
                continue
            if sid not in S:
                S[sid] = dict(name=name, grade=grade_of(g(r, "grade")), group=g(r, "group"), status="Needs summary",
                              summary=None, summary_hash="", notes="Added by import " + datetime.date.today().isoformat())
                stats["new_students"] += 1
            st = S[sid]
            for fld, val in (("group", g(r, "group")), ("grade", grade_of(g(r, "grade")) if "grade" in col else "")):
                vals = [x for x in st[fld].split(", ") if x]
                if val and val != "Review" and val not in vals:
                    st[fld] = ", ".join(sorted(vals + [val], key=lambda v: (len(v), v)))
            if not is_projects and (g(r, "group"), g(r, "lesson")) in unfilled:
                stats["held_sessions"] += 1
                continue
            if is_projects:
                up = g(r, "uploaded")
                p = dict(id=sid, level=g(r, "level"), cover=g(r, "cover"), file_url=g(r, "file") or None,
                         images=len([u for u in g(r, "images").split(",") if u.strip()]), uploaded_at=up)
                for k in ("title", "description", "url"):        # only some exports have these columns
                    if k in col:
                        raw = r[col[k]] if col[k] < len(r) else ""
                        v = re.sub(r"[ \t\u200b]+", " ", str(raw or "")).strip()
                        p[k] = v or None
                if p.get("url") and not re.match(r"^https?://", p["url"]):
                    p["url"] = None
                if (sid, up) in prj_idx:
                    old = projects[prj_idx[(sid, up)]]
                    for k in ("title", "description", "url"):
                        if k not in p and old.get(k):
                            p[k] = old[k]
                    projects[prj_idx[(sid, up)]] = p; stats["refreshed_projects"] += 1
                else:
                    prj_idx[(sid, up)] = len(projects); projects.append(p)
                    stats["new_projects"] += 1; stats["changed"].add(sid)
            else:
                date = tdate or g(r, "date")[:10]
                score = r[col["score"]] if "score" in col else None
                grp = g(r, "group") or grade_group.get(grade_of(g(r, "grade"))) or None
                x = dict(id=sid, date=date, group=grp, lesson=g(r, "lesson") or None,
                         tutor=g(r, "tutor") or tutor_by_id.get(g(r, "tutor_id")) or None, attended=g(r, "attended"),
                         score=float(score) if isinstance(score, (int, float)) else None,
                         ratings=g(r, "ratings") or None, feedback=g(r, "feedback") or None)
                key = (sid, date, x["lesson"] or "", x["feedback"] or "")
                if key in ses_keys:
                    continue
                ses_keys.add(key); sessions.append(x)
                stats["new_sessions"] += 1; stats["changed"].add(sid)
    for st in S.values():                                   # learn group → grade from existing students too
        if st.get("grade") and "," not in st["grade"] and st.get("group") and "," not in st["group"]:
            group_grade.setdefault(st["group"], st["grade"])
    for sid, st in S.items():
        if not st.get("grade"):
            st["grade"] = ", ".join(sorted({group_grade[g] for g in st["group"].split(", ") if g in group_grade}))
    from enrolment import apply_enrolment
    stats["enrolment_dropped"] = apply_enrolment(store)
    stats["changed"] = sorted(stats["changed"])
    return stats
