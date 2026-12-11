import plotly.express as px
import streamlit as st
import analytics, database
from auth_backend import client, sidebar
from header import render_header, A

st.set_page_config(page_title="MPLADS Intelligence", layout="wide")
db = client()
user = sidebar(db)
role = user["role"] if user else "public"
render_header()
df, source = database.projects(db)
df = analytics.risk(df)

pages = ["Dashboard", "Projects", "Districts", "Funds", "AI Intelligence", "Gallery", "Feedback", "Reports"]
if role in ("admin", "officer"):
    pages.append("Inspections")
if role == "admin":
    pages.append("Administration")
page = st.sidebar.radio("Navigate", pages)
for col, label in [("district", "District"), ("status", "Status"), ("category", "Category")]:
    pick = st.sidebar.multiselect(label, sorted(df[col].dropna().unique()))
    if pick:
        df = df[df[col].isin(pick)]
st.caption(f"{len(df):,} works | Source: {source}")
GREEN = ["#173D32", "#D6B56D", "#6B8F71", "#B5562B"]

def chart(fig):
    st.plotly_chart(fig.update_layout(colorway=GREEN), use_container_width=True)

def table(data):
    st.dataframe(data, hide_index=True, use_container_width=True)

def save(query):
    try:
        query.execute()
        st.success("Saved")
    except Exception as e:
        st.error(f"Not saved: {e}")

if df.empty:
    st.info("No records match these filters.")
elif page == "Dashboard":
    for c, (k, v) in zip(st.columns(4), analytics.summary(df).items()):
        c.metric(k, v)
    chart(px.pie(df, names="status", title="Project status", color_discrete_sequence=GREEN))
    monthly = df.dropna(subset=["completion_date"]).groupby(df.completion_date.dt.strftime("%Y-%m")).size()
    chart(px.line(x=monthly.index, y=monthly.values, title="Works completed per month", labels={"x": "Month", "y": "Works"}))
elif page == "Projects":
    q = st.text_input("Search by ID or name")
    view = df[df.name.str.contains(q, case=False, regex=False) | df.id.astype(str).str.contains(q, regex=False)] if q else df
    table(view.drop(columns="officer_id"))
    if role in ("admin", "officer"):
        mine = view if role == "admin" else view[view.officer_id == user["id"]]
        if len(mine):
            pid = st.selectbox("Update project", mine.id)
            status = st.selectbox("New status", ["Proposed", "Submitted", "Approved", "Ongoing", "Completed", "Delayed", "On Hold", "Rejected"])
            prog = st.number_input("Progress %", 0, 100)
            if st.button("Save update"):
                save(db.table("projects").update({"status": status, "progress": prog}).eq("id", int(pid)))
elif page == "Districts":
    g = df.groupby("district").agg(works=("id", "count"), completed=("status", lambda s: (s == "Completed").sum()),
                                   sanctioned=("sanctioned_amount", "sum")).reset_index()
    g["completion_%"] = (g.completed / g.works * 100).round(1)
    chart(px.bar(g, x="district", y=["works", "completed"], barmode="group", title="District comparison"))
    table(g)
elif page == "Funds":
    g = df.groupby("district")[["recommended_amount", "sanctioned_amount", "actual_cost"]].sum().reset_index()
    chart(px.bar(g, x="district", y=g.columns[1:], barmode="group", title="Amounts by district (Rs)"))
    rel, used = df.released_amount.sum(), df.utilised_amount.sum()
    if rel:
        st.metric("Utilisation of released funds", f"{used / rel:.1%}")
        st.metric("Remaining (Rs)", f"{rel - used:,.0f}")
    else:
        st.info("Released and utilised amounts are not in the source data.")
    if role == "admin":
        pid = st.selectbox("Project ID", df.id)
        r = st.number_input("Released (Rs)", 0.0)
        u = st.number_input("Utilised (Rs)", 0.0, max_value=r) if r else 0.0
        if st.button("Save funds"):
            save(db.table("projects").update({"released_amount": r, "utilised_amount": u}).eq("id", int(pid)))
elif page == "AI Intelligence":
    st.caption("Preliminary rule-based screening with anomaly detection. Review each flag.")
    chart(px.histogram(df, x="risk", title="Risk distribution"))
    table(df[df.risk != "Low"].sort_values("risk_score", ascending=False)[["id", "name", "district", "risk", "risk_score", "reason"]])
    ask = st.selectbox("Ask about the data", ["Ongoing projects", "Districts with high risk", "Completion rate"])
    if ask == "Ongoing projects":
        st.write(f"{(df.status == 'Ongoing').sum():,} works are ongoing.")
    elif ask == "Completion rate":
        st.write(f"{(df.status == 'Completed').mean():.1%} of works are completed.")
    else:
        st.write(df[df.risk == "High"].district.value_counts())
elif page == "Gallery":
    pics = sorted(A.glob("infrastructure_*"))
    for i, p in enumerate(pics):
        if i % 3 == 0:
            cols = st.columns(3)
        cols[i % 3].image(str(p), caption="Illustrative infrastructure photo")
    st.caption(f"{len(pics)} of 9 photos added")
elif page == "Feedback":
    if not user:
        st.info("Log in to submit or track complaints.")
    else:
        pid = st.selectbox("Project", df.id)
        text = st.text_area("Describe the problem")
        if st.button("Submit") and text.strip():
            save(db.table("citizen_feedback").insert({"project_id": int(pid), "description": text,
                 "district": df.loc[df.id == pid, "district"].iloc[0]}))
        rows = db.table("citizen_feedback").select("*").order("id", desc=True).execute().data
        table(rows)
        if role == "admin" and rows:
            fid = st.selectbox("Reference ID", [x["id"] for x in rows])
            stt = st.selectbox("Status", ["Under Review", "In Progress", "Resolved", "Rejected"])
            reply = st.text_input("Response")
            if st.button("Update complaint"):
                save(db.table("citizen_feedback").update({"status": stt, "response": reply}).eq("id", fid))
elif page == "Reports":
    st.download_button("CSV", df.to_csv(index=False), "report.csv")
    st.download_button("Excel", analytics.excel(df), "report.xlsx")
    st.download_button("PDF summary", analytics.pdf(df, "MPLADS Karnataka Report"), "report.pdf")
elif page == "Inspections":
    mine = df if role == "admin" else df[df.officer_id == user["id"]]
    pid = st.selectbox("Project", mine.id)
    day = st.date_input("Inspection date")
    obs = st.text_area("Observations")
    act = st.text_input("Corrective action")
    if st.button("Save inspection") and pid and obs.strip():
        save(db.table("inspections").insert({"project_id": int(pid), "inspected_on": str(day), "observations": obs, "action": act}))
    table(db.table("inspections").select("*").execute().data)
elif page == "Administration":
    if st.button("Import CSV data into Supabase"):
        try:
            st.success(f"Processed {database.import_csv(db):,} records")
        except Exception as e:
            st.error(str(e))
    people = db.table("profiles").select("*").execute().data
    table(people)
    who = st.selectbox("User", people, format_func=lambda p: p["email"])
    new_role = st.selectbox("Role", ["citizen", "officer", "admin"])
    if st.button("Change role"):
        save(db.table("profiles").update({"role": new_role}).eq("id", who["id"]))
    pid = st.number_input("Assign project ID", 0, step=1)
    if st.button("Assign to selected user"):
        save(db.table("projects").update({"officer_id": who["id"]}).eq("id", int(pid)))
