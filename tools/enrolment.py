"""Enrolment corrections from tutors (e.g. a student registered in two grades who attends only one).

store["enrolment"] = {Student ID: {"exclude_groups": [...],         # drop every session of these groups
                                   "exclude_absent_groups": [...],  # drop only the absences in these groups
                                   "grade": "9", "group": "G-98167", "note": "..."}}
Applied after every import, so re-importing a report never brings the dropped sessions back.
"""


def apply_enrolment(store) -> int:
    rules, dropped = store.get("enrolment", {}), 0
    keep = []
    for x in store["sessions"]:
        r = rules.get(x["id"])
        g = x.get("group")
        if r and g and (g in r.get("exclude_groups", []) or
                        (g in r.get("exclude_absent_groups", []) and x["attended"] != "Yes")):
            dropped += 1
            continue
        keep.append(x)
    store["sessions"] = keep
    for sid, r in rules.items():
        st = store["students"].get(sid)
        if st:
            for k in ("grade", "group"):
                if r.get(k):
                    st[k] = r[k]
    return dropped
