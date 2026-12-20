"""Write Arabic feedback summaries with Claude for students whose data changed.
Needs env ANTHROPIC_API_KEY; without it, changed students keep their current summary and are flagged."""
import hashlib, json, os, time, urllib.request, urllib.error

RULES = """You write the feedback section of a student portfolio for iSchool, a coding school in Egypt. Readers: the student and parents.
Write ONLY in Modern Standard Arabic, warm, encouraging and plain. Return ONLY a JSON object, no prose, no code fences.
Use ONLY facts in the data. Never invent achievements, skills, projects or feedback. Do not exaggerate.
Look for patterns across ALL entries instead of repeating each one; remove duplicates; keep lesson/topic names exact (they may stay in English).
Tutor comments are sometimes templated and use the wrong gender. Decide the student's gender from the first name and the majority of the tutor wording; use it consistently.
Respect chronology: progress follows the session dates. Absences are facts; mention them neutrally.
Scores are out of 5; count only attended sessions with a score above 0. Skill ratings list Homework, Understanding, Participation, Practical Skills.
If there are 0-1 written feedback entries, set "limited": true and keep it short.
Schema: {"g":"m|f","overview":"2 sentences: attendance (x of y), average score if any (1 decimal), number of uploaded projects, recurring tutor praise",
 "strengths":["2-4 items"],"improve":["1-3 items; if none recorded, say so"],
 "progress":[{"date":"YYYY-MM-DD","text":"one short line per session"}],
 "final":"3-4 sentences addressed to the student by first name written in Arabic script, encouraging and specific",
 "tags":["2-4 short strength labels"],"limited":false}"""

AR_MONTHS = "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر".split()


def data_of(store, sid):
    s = sorted((x for x in store["sessions"] if x["id"] == sid), key=lambda x: x["date"])
    p = sorted((x for x in store["projects"] if x["id"] == sid), key=lambda x: x["uploaded_at"])
    return s, p


def data_hash(store, sid):
    s, p = data_of(store, sid)
    s = [{k: v for k, v in x.items() if k != "group"} for x in s]
    return hashlib.md5(json.dumps([s, [[x["level"], x["uploaded_at"]] for x in p]], sort_keys=True,
                                  ensure_ascii=False).encode()).hexdigest()


def intro(female, grade, sessions, projects):
    mods = []
    for p in projects:
        m = p["level"].split(":", 1)[-1].strip() if p["level"].startswith("M") else p["level"]
        if m and m != "Review" and m not in mods:
            mods.append(m)
    t = ("طالبة" if female else "طالب") + f" في الصف {grade}"
    if mods:
        t += f"، {'تدرس' if female else 'يدرس'} في iSchool {'وحدتَي' if len(mods) > 1 else 'وحدة'} {' و'.join(mods)}"
    t += "."
    if sessions:
        a, b = sessions[0]["date"].split("-"), sessions[-1]["date"].split("-")
        t += (f" تجمع هذه الصفحة {'مشاريعها' if female else 'مشاريعه'} وملاحظات المدرب خلال الفترة من "
              f"{int(a[2])} {AR_MONTHS[int(a[1]) - 1]} إلى {int(b[2])} {AR_MONTHS[int(b[1]) - 1]} {b[0]}.")
    return t


def call_claude(key, model, payload):
    body = json.dumps({"model": model, "max_tokens": 2500, "system": RULES,
                       "messages": [{"role": "user", "content": "Student data (JSON):\n" + json.dumps(payload, ensure_ascii=False)}]}).encode()
    for attempt in range(4):
        req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, method="POST",
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                out = json.loads(r.read())
            text = "".join(c.get("text", "") for c in out["content"])
            return json.loads(text[text.index("{"): text.rindex("}") + 1])
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 529) or attempt == 3:
                raise RuntimeError(f"API {e.code}: {e.read()[:200]!r}")
            time.sleep(5 * (attempt + 1))


def summarize_changed(store, log=print):
    key, model = os.environ.get("ANTHROPIC_API_KEY", "").strip(), store["settings"].get("ai_model", "claude-sonnet-5-5")
    done, flagged = [], []
    for sid, st in sorted(store["students"].items()):
        if st["status"] in ("Pending", "Hidden"):
            continue
        h = data_hash(store, sid)
        if st.get("summary") and st.get("summary_hash") == h:
            continue
        if not key:
            flagged.append(sid)
            continue
        s, p = data_of(store, sid)
        try:
            sm = call_claude(key, model, {"name": st["name"], "grade": st["grade"], "group": st["group"], "sessions": s,
                                          "projects": [{"level": x["level"], "uploaded_at": x["uploaded_at"]} for x in p]})
            for k in ("overview", "final"):
                if not isinstance(sm.get(k), str) or not sm[k]:
                    raise ValueError("missing " + k)
            sm["intro"] = intro(sm.pop("g", "m") == "f", st["grade"], s, p)
            st.update(summary=sm, summary_hash=h, status="Generated", notes="AI summary " + time.strftime("%Y-%m-%d"))
            done.append(sid)
        except Exception as e:  # keep the old summary, report the error
            st["notes"] = f"AI error: {e}"
            flagged.append(sid)
            log(f"  ! {sid}: {e}")
    return done, flagged
