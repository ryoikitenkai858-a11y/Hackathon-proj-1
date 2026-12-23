# Seed PDFs

Drop real, licensed course material here — **never commit files you do not
have redistribution rights for**.

Suggested seeds (spec §5 / §1):

| File | Source |
|---|---|
| `ncert_class10_ch12_electricity.pdf` | NCERT Class 10 Science — Ch. 12 Electricity ([ncert.nic.in](https://ncert.nic.in)) |
| `nptel_python_week1.pdf` | NPTEL / Swayam first-year Python week (optional pack) |

Then run:

```bash
# dry-run (parse + chunk stats only)
cd apps/api
../.venv/bin/python -m app.scripts.seed_textbooks \
  --pdf ../../data/seed_pdfs/ncert_class10_ch12_electricity.pdf \
  --title "NCERT Class 10 Science" --chapter "Ch. 12 Electricity" --dry-run

# full ingest (Postgres + Qdrant + embedder must be up)
../.venv/bin/python -m app.scripts.seed_textbooks \
  --pdf ../../data/seed_pdfs/ncert_class10_ch12_electricity.pdf \
  --title "NCERT Class 10 Science" --chapter "Ch. 12 Electricity" --subject Science
```
