"""Build the GitHub Pages site (docs/) from the encrypted store.

  python tools/build.py              # import data/inbox/*.enc, write AI summaries for changed students (if key), rebuild docs/
  python tools/build.py --no-inbox   # rebuild only

Logs print counts only: Action logs of a public repository are public.
"""
import argparse, datetime, glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(__file__))
import pcrypto as C
from ingest import ingest
from summarize import summarize_changed, data_hash, data_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = "helsam322/adh-feedback"
T = lambda name: open(os.path.join(ROOT, "tools", "templates", name), encoding="utf-8").read()


def display_name(n):
    n = re.sub(r"\s+", " ", n or "").strip()
    return re.sub(r"\b([a-z])", lambda m: m.group(1).upper(), n) if re.search(r"(^|\s)[a-z]", n) else n


def status_of(store, sid):
    st = store["students"][sid]
    if st["status"] in ("Pending", "Hidden"):
        return st["status"]
    if not st.get("summary"):
        return "Needs summary"
    return "Generated" if st.get("summary_hash") == data_hash(store, sid) else "Generated (summary out of date)"


def payload(store, sid, today):
    st, (s, p) = store["students"][sid], data_of(store, sid)
    return {
        "name": display_name(st["name"]), "student_id": sid, "school": store["school"], "grade": st["grade"], "group": st["group"],
        "sessions": [{k: x[k] for k in ("date", "lesson", "tutor", "attended", "score", "feedback")} for x in s],
        "projects": [{k: x.get(k) for k in ("level", "cover", "file_url", "images", "uploaded_at", "title", "description", "url")} for x in p],
        "summary": st.get("summary") or {}, "updated": today, "default_lang": store["settings"].get("default_lang", "en"),
    }


def build_site(store, out, sec=None):
    today = datetime.date.today().isoformat()
    page_tpl = T("portfolio.html").replace("{{STYLE}}", T("portfolio.css"))
    os.makedirs(os.path.join(out, "p"), exist_ok=True)
    keep, directory = set(), []
    for sid in sorted(store["students"]):
        st, status = store["students"][sid], status_of(store, sid)
        url = ""
        if status not in ("Pending", "Hidden"):
            pid = C.page_id(sid, sec)
            body = json.dumps(payload(store, sid, today), ensure_ascii=False).encode()
            html = page_tpl.replace("{{ENC}}", C.encrypt(C.page_key(sid, sec), body))
            open(os.path.join(out, "p", pid + ".html"), "w", encoding="utf-8").write(html)
            keep.add(pid + ".html")
            url = C.page_url(sid, sec)
        directory.append(dict(id=sid, name=display_name(st["name"]), grade=st["grade"], group=st["group"], status=status,
                              projects=len(data_of(store, sid)[1]), url=url,
                              overview=(st.get("summary") or {}).get("overview", "")))
    for p in store["pending"]:
        directory.append(dict(id="—", name=display_name(p[1]), grade="", group="", status="Pending", projects=0, url="",
                              overview="No Student ID in the source data (" + p[2] + ")"))
    for f in os.listdir(os.path.join(out, "p")):            # pages of removed / hidden students
        if f not in keep:
            os.remove(os.path.join(out, "p", f))
    wrap_path = os.path.join(ROOT, "data", "staff_wrap.json")
    wrap = open(wrap_path).read().strip() if os.path.exists(wrap_path) else "null"
    d = dict(school=store["school"], generated=today, students=directory, inbox_key=C.b64u(C.derive("inbox", sec)))
    staff = (T("staff.html").replace("{{WRAP}}", wrap).replace("{{REPO}}", REPO)
             .replace("{{DIR}}", C.encrypt(C.derive("staff", sec), json.dumps(d, ensure_ascii=False).encode())))
    os.makedirs(os.path.join(out, "staff"), exist_ok=True)
    open(os.path.join(out, "staff", "index.html"), "w", encoding="utf-8").write(staff)
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(T("index.html"))
    open(os.path.join(out, "robots.txt"), "w").write("User-agent: *\nDisallow: /\n")
    open(os.path.join(out, ".nojekyll"), "w").write("")
    return directory


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-inbox", action="store_true")
    a = ap.parse_args()
    store_path = os.path.join(ROOT, "data", "store.enc")
    store = C.load_store(store_path)
    if not a.no_inbox:
        for f in sorted(glob.glob(os.path.join(ROOT, "data", "inbox", "*"))):
            if os.path.basename(f).startswith(".") or f.endswith(".md"):
                continue
            if not f.endswith(".enc"):
                print("Refusing a non-encrypted file in data/inbox (it was deleted). Encrypt reports on the staff page.")
                os.remove(f)
                continue
            try:
                stats = ingest(store, C.decrypt(C.derive("inbox"), open(f).read()))
                print(f"Imported report: {stats['tabs']} tabs, {stats['new_sessions']} new sessions, {stats['new_projects']} new projects, "
                      f"{stats['refreshed_projects']} project links refreshed, {stats['new_students']} new students, "
                      f"{stats['pending']} rows without Student ID, {len(stats['changed'])} students changed, "
                      f"{stats['held_sessions']} sessions held (no scores or comments entered yet).")
            except Exception as e:
                print("Could not read an inbox file (wrong key or not a valid report):", type(e).__name__)
                sys.exit(1)
            os.remove(f)
    done, flagged = summarize_changed(store, log=lambda m: print("  ! a summary failed"))
    print(f"AI summaries written: {len(done)}; students still needing a new summary: {len(flagged)}"
          + ("" if os.environ.get("ANTHROPIC_API_KEY") else " (no ANTHROPIC_API_KEY secret set)"))
    d = build_site(store, os.path.join(ROOT, "docs"))
    C.save_store(store, store_path)
    counts = {}
    for x in d:
        counts[x["status"]] = counts.get(x["status"], 0) + 1
    print("Pages built:", sum(1 for x in d if x["url"]), "| statuses:", counts)


if __name__ == "__main__":
    main()
