# AqDari Pharmacy IS — MIS Endterm Group Project (KBTU, Group 5)

Inventory management information system for a 6-branch pharmacy chain in Almaty: process redesign, database and architecture design, a working Streamlit prototype with a BI dashboard and SQL queries, and an AI demand-forecasting component.

**Team:** Dalishova Arai · Kaldanova Lina · Beloussova Darya · Kamaliyev Abylaikhan · Abilmazhin Arsen
**Instructor:** Saimasayeva Sholpan

**Live demo:** https://aqdari-pharmacy.streamlit.app

**Demo video (2 min):** [watch on Google Drive](https://drive.google.com/file/d/1iR0Cx4EAGWk68Sc1JywgBNYQ8TIoy_z8/view?usp=drivesdk) · [download from this repo](demo/prototype-demo.mp4) — point of sale → AI reorder → receiving → dashboard → SQL

## Contents

| Path | What it is |
| --- | --- |
| `Endterm Report - AqDari Pharmacy IS.docx / .pdf` | Final report |
| `Part 1 - Strategy and Requirements.docx` | Part 1 deliverable |
| `Presentation - AqDari Pharmacy IS (Canva).pptx` | Defense slides |
| `demo/prototype-demo.mp4` | 2-minute screen recording of the prototype |
| `Prototype/` | Streamlit app, SQLite database, dataset, SQL queries, AI notebook, diagrams, screenshots |

## Run the prototype

```bash
cd Prototype
pip install -r requirements.txt
streamlit run app.py
```

See `Prototype/README.md` for details and the demo script. All data is synthetic.
