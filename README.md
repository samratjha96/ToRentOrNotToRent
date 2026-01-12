# To Rent or Not to Rent

A sleek, modern web app to help you decide whether to **rent** or **buy** a home.

## Quick Start

### Option 1: Docker (Recommended for deployment)

```bash
docker compose up -d
```

Then open **http://localhost:8739**

### Option 2: Using uv (Recommended for development)

```bash
uv run app.py
```

Then open **http://localhost:8000**

### Option 3: Traditional pip

```bash
pip install fastapi uvicorn pydantic
python app.py
```

Then open **http://localhost:8000**

You'll see a clean form where you can enter your financial details and get instant analysis.

---

## What This Tool Does

This calculator compares the total cost of homeownership versus renting over a 20-year period, taking into account:

- **Mortgage payments** and interest
- **Property taxes** and home maintenance
- **Tax deductions** from mortgage interest
- **Home appreciation** over time
- **Opportunity cost** of your down payment (what it could earn if invested)
- **Rent increases** over time

The tool shows you a year-by-year breakdown and tells you exactly when buying becomes financially better than renting (the "crossover year").

---

## Understanding the Results

### The Verdict

At the top of your results, you'll see one of two outcomes:

- **"Buying Becomes Better in Year X"** – After X years of ownership, buying beats renting financially
- **"Renting is Better"** – For the entire 20-year analysis, renting comes out ahead

### The Ledger Table

Each row shows one year of comparison:

| Column | What It Means |
|--------|---------------|
| **Decision** | BUY or RENT – which is better at that point |
| **RE Cost (PV)** | Present value of all homeownership costs |
| **Rent (PV)** | Present value of all rent paid |
| **Difference** | Rent minus RE Cost (positive = buying is better) |
| **Equity Built** | How much of the home you own outright |
| **Tax Savings** | Money saved from itemizing deductions |
| **Home Value** | What your home would be worth |

---

## Tips for Best Results

1. **Be realistic about home appreciation** – Historical average is ~3-4% nationally, but varies by location
2. **Include all rent costs** – Add utilities, renter's insurance, etc.
3. **Consider your timeline** – If you might move in 2-3 years, pay close attention to those early years
4. **Compare similar properties** – Enter rent for a home similar to what you'd buy

---

## Technical Details

- **API Endpoint:** `POST /api/analyze` – accepts JSON, returns analysis results
- **Built with:** FastAPI, vanilla HTML/CSS/JavaScript (no frameworks needed)
- **Based on:** HOMEBUYER.BAS by Steven H. Rossi, PE (1984-1998)
- **Tax brackets:** 2026 federal and Virginia state rates (estimated based on IRS inflation adjustments)
