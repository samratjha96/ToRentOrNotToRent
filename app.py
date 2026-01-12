#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "fastapi>=0.115.0",
#     "uvicorn>=0.32.0",
#     "pydantic>=2.10.0",
# ]
# ///
"""
FastAPI server for the Home Purchase vs. Rent Financial Analysis tool.
Provides a clean, user-friendly web interface for non-technical users.

Usage:
    uv run app.py
    
Then open http://localhost:8000 in your browser.
"""

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import List, Optional
import math

app = FastAPI(
    title="To Rent or Not to Rent",
    description="Compare the financial implications of buying vs. renting a home",
)


# =============================================================================
# DATA MODELS
# =============================================================================


class AnalysisInput(BaseModel):
    """Input parameters for the rent vs buy analysis."""

    # Income
    gross_income: float = Field(..., description="Adjusted Gross Income ($)", ge=0)
    filing_status: int = Field(
        ..., description="1=Single, 2=Married Joint, 3=Married Sep, 4=Head of Household"
    )
    exemptions: int = Field(..., description="Number of exemptions", ge=1)

    # House
    purchase_price: float = Field(..., description="Home purchase price ($)", gt=0)
    down_payment: float = Field(..., description="Down payment ($)", ge=0)
    property_tax_rate: float = Field(
        ..., description="Property tax rate (% per year)", ge=0
    )

    # Mortgage
    interest_rate: float = Field(..., description="Mortgage interest rate (%)", gt=0)
    loan_term: int = Field(..., description="Loan term in years", ge=1)

    # Escalation rates
    home_appreciation: float = Field(
        ..., description="Home value appreciation (% per year)"
    )
    income_growth: float = Field(..., description="Income growth (% per year)")
    expense_growth: float = Field(..., description="Home expense growth (% per year)")

    # Rent
    monthly_rent: float = Field(..., description="Monthly rent + utilities ($)", ge=0)
    rent_escalation: float = Field(..., description="Rent escalation (% per year)")

    # Other deductions
    medical_expenses: float = Field(0, description="Medical expenses ($)", ge=0)
    personal_property_tax: float = Field(0, description="Personal property tax ($)", ge=0)
    charitable_contributions: float = Field(
        0, description="Charitable contributions ($)", ge=0
    )

    # Investment
    investment_return: float = Field(
        ..., description="After-tax investment return (%)"
    )


class YearResult(BaseModel):
    """Results for a single year of analysis."""

    year: int
    decision: str  # "BUY" or "RENT"
    re_cost_pv: float  # Present value of real estate costs
    rent_pv: float  # Present value of cumulative rent
    difference: float  # rent_pv - re_cost_pv
    equity: float  # Cumulative principal paid
    tax_savings: float  # Annual tax savings from itemizing
    home_value: float  # Appreciated home value
    loan_balance: float  # Remaining mortgage balance


class AnalysisResult(BaseModel):
    """Complete analysis results."""

    monthly_payment: float
    annual_payment: float
    loan_amount: float
    closing_costs: float
    annual_maintenance: float
    crossover_year: Optional[int]
    years: List[YearResult]


# =============================================================================
# TAX CALCULATION FUNCTIONS (2026 Tax Brackets - Estimated)
# Based on IRS inflation adjustments (~2.8% annually from 2024)
# =============================================================================


def calc_tax_single(income: float) -> float:
    """Federal tax for single filers - 2026 estimated brackets."""
    if income < 0:
        income = 0
    if income <= 12250:
        return 0.10 * income
    if income <= 49850:
        return 1225 + 0.12 * (income - 12250)
    if income <= 106300:
        return 5737 + 0.22 * (income - 49850)
    if income <= 203000:
        return 18156 + 0.24 * (income - 106300)
    if income <= 257750:
        return 41364 + 0.32 * (income - 203000)
    if income <= 644500:
        return 58884 + 0.35 * (income - 257750)
    return 194246.50 + 0.37 * (income - 644500)


def calc_tax_married_joint(income: float) -> float:
    """Federal tax for married filing jointly - 2026 estimated brackets."""
    if income < 0:
        income = 0
    if income <= 24550:
        return 0.10 * income
    if income <= 99750:
        return 2455 + 0.12 * (income - 24550)
    if income <= 212600:
        return 11479 + 0.22 * (income - 99750)
    if income <= 406050:
        return 36306 + 0.24 * (income - 212600)
    if income <= 515550:
        return 82734 + 0.32 * (income - 406050)
    if income <= 773550:
        return 117774 + 0.35 * (income - 515550)
    return 208074 + 0.37 * (income - 773550)


def calc_tax_married_sep(income: float) -> float:
    """Federal tax for married filing separately - 2026 estimated brackets."""
    if income < 0:
        income = 0
    if income <= 12250:
        return 0.10 * income
    if income <= 49850:
        return 1225 + 0.12 * (income - 12250)
    if income <= 106300:
        return 5737 + 0.22 * (income - 49850)
    if income <= 203000:
        return 18156 + 0.24 * (income - 106300)
    if income <= 257750:
        return 41364 + 0.32 * (income - 203000)
    if income <= 386750:
        return 58884 + 0.35 * (income - 257750)
    return 104034 + 0.37 * (income - 386750)


def calc_tax_head_household(income: float) -> float:
    """Federal tax for head of household - 2026 estimated brackets."""
    if income < 0:
        income = 0
    if income <= 17500:
        return 0.10 * income
    if income <= 66750:
        return 1750 + 0.12 * (income - 17500)
    if income <= 106300:
        return 7660 + 0.22 * (income - 66750)
    if income <= 203000:
        return 16361 + 0.24 * (income - 106300)
    if income <= 257750:
        return 39569 + 0.32 * (income - 203000)
    if income <= 644500:
        return 57089 + 0.35 * (income - 257750)
    return 192451.50 + 0.37 * (income - 644500)


def calc_federal_tax(income: float, status: int) -> float:
    """Calculate federal tax based on filing status."""
    tax_functions = {
        1: calc_tax_single,
        2: calc_tax_married_joint,
        3: calc_tax_married_sep,
        4: calc_tax_head_household,
    }
    return tax_functions.get(status, calc_tax_single)(income)


def calc_state_tax(income: float) -> float:
    """Virginia state income tax - 2026 (brackets unchanged, not indexed)."""
    if income < 0:
        income = 0
    if income <= 3000:
        return 0.02 * income
    if income <= 5000:
        return 60 + 0.03 * (income - 3000)
    if income <= 17000:
        return 120 + 0.05 * (income - 5000)
    return 720 + 0.0575 * (income - 17000)


# =============================================================================
# ANALYSIS ENGINE
# =============================================================================


def run_analysis(params: AnalysisInput) -> AnalysisResult:
    """Run the complete rent vs buy analysis."""

    # Standard deduction by status (2026 estimated - ~2.8% annual increase from 2024)
    standard_deductions = {1: 15450, 2: 30900, 3: 15450, 4: 23200}
    DS = standard_deductions.get(params.filing_status, 15450)

    # Calculate taxable income (personal exemptions eliminated federally in 2018,
    # but we keep a simplified model - exemptions now only affect state taxes)
    S = params.gross_income - DS
    S1 = S

    # House setup
    SP = params.purchase_price
    DP = params.down_payment
    loan_amount = SP - DP

    # Closing costs: 2.5% of price + 1% points on loan
    closing_costs = SP * 0.025 + 0.01 * loan_amount

    # Annual maintenance = 3% of home value
    annual_maintenance = SP * 0.03

    # Convert rates from percentage to decimal
    I = params.interest_rate / 100
    E = params.home_appreciation / 100
    E1 = params.income_growth / 100
    E2 = params.rent_escalation / 100
    E3 = params.expense_growth / 100
    RTP = params.property_tax_rate / 100
    DISC = 1 + params.investment_return / 100

    T = params.loan_term
    K = min(T, 20)  # Analyze up to 20 years

    # Calculate amortization
    EQ = [0.0] * 51  # Principal paid each year
    IN = [0.0] * 51  # Interest paid each year

    months_remaining = T * 12
    principal_balance = loan_amount
    monthly_rate = I / 12

    for year in range(1, K + 1):
        for _ in range(12):
            if months_remaining <= 0:
                break
            rate_factor = (1 + monthly_rate) ** months_remaining
            payment = principal_balance * monthly_rate * rate_factor / (rate_factor - 1)
            interest_portion = principal_balance * monthly_rate
            principal_portion = payment - interest_portion
            EQ[year] += principal_portion
            IN[year] += interest_portion
            months_remaining -= 1
            principal_balance -= principal_portion

    monthly_payment = loan_amount * monthly_rate * (1 + monthly_rate) ** (T * 12) / (
        (1 + monthly_rate) ** (T * 12) - 1
    )

    # Year-by-year analysis
    results = []
    RT = params.monthly_rent * 12  # Annual rent
    RT1 = RT
    TS = 0  # Cumulative tax savings
    EX = annual_maintenance
    EX1 = annual_maintenance
    EQ_total = 0
    RTAX1 = 0
    TOT = monthly_payment * 12
    TOT1 = TOT
    DPL = DP + closing_costs
    S_current = S

    REALTOR_FEE = 0.06

    for R in range(1, K + 1):
        # Tax without house
        TAX1 = calc_federal_tax(S_current, params.filing_status)

        # Calculate state tax and itemized deductions
        # Virginia exemptions: ~$980 per person for 2026 (estimated)
        SV = params.gross_income
        BP = params.exemptions * 980
        BP1 = {1: 8500, 3: 8500}.get(params.filing_status, 17000)  # VA standard deduction 2026 est.
        SV = SV - BP - BP1
        VTAX = calc_state_tax(SV)

        # Property tax (escalated)
        escalated_price = SP * ((1 + E) ** R)
        RTAX = RTP * escalated_price

        # Itemized deductions
        AGI = params.gross_income
        medical_floor = AGI * 0.075
        D1 = max(0, params.medical_expenses - medical_floor)
        D2 = VTAX + RTAX + params.personal_property_tax
        D3 = IN[R]
        D4 = params.charitable_contributions
        total_itemized = D1 + D2 + D3 + D4
        Z = max(total_itemized, DS)

        RTAX1 = RTAX + RTAX1 * DISC

        # Tax with house
        S_adjusted = S_current - Z + DS
        TAX = calc_federal_tax(S_adjusted, params.filing_status) if Z != DS else TAX1

        tax_savings_year = TAX1 - TAX
        TS = TS + tax_savings_year

        EQ_total += EQ[R]
        BOL = loan_amount - EQ_total

        DPL = DPL * DISC
        SP1 = SP * ((1 + E) ** R) * (1 - REALTOR_FEE)

        TOT = TOT * DISC
        EX = EX * DISC

        PROF2 = -(SP1 + TS - TOT - BOL - DPL - EX - RTAX1)
        PROF3 = PROF2 / (1.05**R)

        TOT = TOT + TOT1
        EX1 = EX1 * (1 + E3)
        RT1 = RT1 * (1 + E2)
        TS = TS * DISC
        EX = EX + EX1

        RT = RT * DISC
        RT2 = RT / (1.05**R)
        RT3 = RT2 - PROF3
        decision = "BUY" if RT3 >= 0 else "RENT"

        results.append(
            YearResult(
                year=R,
                decision=decision,
                re_cost_pv=round(PROF3, 2),
                rent_pv=round(RT2, 2),
                difference=round(RT3, 2),
                equity=round(EQ_total, 2),
                tax_savings=round(tax_savings_year, 2),
                home_value=round(SP * ((1 + E) ** R), 2),
                loan_balance=round(BOL, 2),
            )
        )

        RT = RT + params.monthly_rent * 12 * ((1 + E2) ** R)
        S_current = S_current * (1 + E1)

    # Find crossover year
    crossover = next((r.year for r in results if r.decision == "BUY"), None)

    return AnalysisResult(
        monthly_payment=round(monthly_payment, 2),
        annual_payment=round(monthly_payment * 12, 2),
        loan_amount=round(loan_amount, 2),
        closing_costs=round(closing_costs, 2),
        annual_maintenance=round(annual_maintenance, 2),
        crossover_year=crossover,
        years=results,
    )


# =============================================================================
# API ENDPOINTS
# =============================================================================


@app.post("/api/analyze", response_model=AnalysisResult)
async def analyze(params: AnalysisInput):
    """Run the rent vs buy analysis with the given parameters."""
    return run_analysis(params)


@app.get("/", response_class=HTMLResponse)
async def home():
    """Serve the main application page."""
    return get_html_template()


def get_html_template() -> str:
    """Return the complete HTML template for the application."""
    return '''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Rent vs Buy Calculator | To Rent or Not to Rent | Free Home Purchase Analysis</title>
    <meta name="description" content="Free rent vs buy calculator. Compare the true cost of renting versus buying a home over 20 years. Includes mortgage payments, tax deductions, home appreciation, and opportunity cost analysis.">
    <meta name="keywords" content="rent vs buy calculator, buy vs rent, should I buy a house, rent or buy calculator, home affordability calculator, mortgage calculator, first time home buyer, renting vs owning, home purchase analysis">
    <meta name="author" content="To Rent or Not to Rent">
    <meta name="robots" content="index, follow">
    <link rel="canonical" href="https://torentornot.com/">
    
    <!-- Open Graph / Facebook -->
    <meta property="og:type" content="website">
    <meta property="og:title" content="Rent vs Buy Calculator | Should You Buy or Keep Renting?">
    <meta property="og:description" content="Free calculator to compare renting vs buying a home. See exactly when buying becomes financially better than renting.">
    <meta property="og:site_name" content="To Rent or Not to Rent">
    
    <!-- Twitter -->
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="Rent vs Buy Calculator | Should You Buy or Keep Renting?">
    <meta name="twitter:description" content="Free calculator to compare renting vs buying a home. See exactly when buying becomes financially better than renting.">
    
    <!-- Schema.org structured data -->
    <script type="application/ld+json">
    {
        "@context": "https://schema.org",
        "@type": "WebApplication",
        "name": "To Rent or Not to Rent",
        "alternateName": "Rent vs Buy Calculator",
        "description": "Free rent vs buy calculator to compare the true cost of renting versus buying a home",
        "applicationCategory": "FinanceApplication",
        "operatingSystem": "Any",
        "offers": {
            "@type": "Offer",
            "price": "0",
            "priceCurrency": "USD"
        },
        "featureList": [
            "Rent vs buy comparison",
            "20-year financial analysis",
            "Mortgage payment calculation",
            "Tax deduction analysis",
            "Home appreciation modeling",
            "Opportunity cost calculation"
        ]
    }
    </script>
    <style>
        :root {
            --primary: #00c805;
            --primary-hover: #00a804;
            --bg: #0a0a0a;
            --card-bg: #141414;
            --card-bg-hover: #1a1a1a;
            --text: #ffffff;
            --text-secondary: #a3a3a3;
            --text-muted: #737373;
            --border: #262626;
            --border-subtle: #1f1f1f;
            --success: #00c805;
            --warning: #ffb800;
            --danger: #ff5000;
            --input-bg: #0d0d0d;
            --shine: linear-gradient(90deg, transparent, rgba(255,255,255,0.03), transparent);
        }
        
        * { box-sizing: border-box; margin: 0; padding: 0; }
        
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', Roboto, sans-serif;
            background: var(--bg);
            color: var(--text);
            line-height: 1.5;
            min-height: 100vh;
            -webkit-font-smoothing: antialiased;
        }
        
        .app {
            max-width: 1200px;
            margin: 0 auto;
            padding: 2rem 1.5rem;
        }
        
        .sections-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 1rem;
        }
        
        @media (max-width: 900px) {
            .sections-grid {
                grid-template-columns: repeat(2, 1fr);
            }
        }
        
        @media (max-width: 600px) {
            .sections-grid {
                grid-template-columns: 1fr;
            }
        }
        
        /* Header */
        header {
            margin-bottom: 2.5rem;
        }
        
        .logo {
            font-size: 1.5rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            margin-bottom: 0.25rem;
        }
        
        .tagline {
            color: var(--text-muted);
            font-size: 0.9rem;
        }
        
        /* Sections */
        .section {
            background: var(--card-bg);
            border: 1px solid var(--border);
            border-radius: 12px;
            padding: 1.25rem;
            position: relative;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }
        
        .section::before {
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 1px;
            background: linear-gradient(90deg, transparent, rgba(255,255,255,0.08), transparent);
        }
        
        .section-header {
            margin-bottom: 1rem;
            padding-bottom: 0.75rem;
            border-bottom: 1px solid var(--border);
        }
        
        .section-title {
            font-size: 0.85rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: var(--text);
            margin-bottom: 0.25rem;
        }
        
        .section-hint {
            font-size: 0.7rem;
            color: var(--text-muted);
            line-height: 1.4;
        }
        
        .section-content {
            flex: 1;
            display: flex;
            flex-direction: column;
            gap: 0.875rem;
        }
        
        /* Form Grid - now vertical within cards */
        .grid {
            display: flex;
            flex-direction: column;
            gap: 0.875rem;
        }
        
        /* Form Fields */
        .field {
            display: flex;
            flex-direction: column;
            gap: 0.375rem;
        }
        
        .field-label {
            display: flex;
            align-items: center;
            gap: 0.375rem;
            font-size: 0.8rem;
            color: var(--text-secondary);
        }
        
        .field-input {
            position: relative;
        }
        
        .field-input .prefix,
        .field-input .suffix {
            position: absolute;
            top: 50%;
            transform: translateY(-50%);
            color: var(--text-muted);
            font-size: 0.9rem;
            pointer-events: none;
        }
        
        .field-input .prefix { left: 0.875rem; }
        .field-input .suffix { right: 0.875rem; }
        
        input, select {
            width: 100%;
            padding: 0.75rem;
            background: var(--input-bg);
            border: 1px solid var(--border);
            border-radius: 8px;
            color: var(--text);
            font-size: 0.95rem;
            font-family: inherit;
            transition: border-color 0.15s, background 0.15s;
        }
        
        input:focus, select:focus {
            outline: none;
            border-color: var(--primary);
            background: var(--card-bg);
        }
        
        .has-prefix input { padding-left: 1.75rem; }
        .has-suffix input { padding-right: 2rem; }
        
        select {
            cursor: pointer;
            appearance: none;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' fill='%23737373' viewBox='0 0 16 16'%3E%3Cpath d='M8 11L3 6h10l-5 5z'/%3E%3C/svg%3E");
            background-repeat: no-repeat;
            background-position: right 0.75rem center;
            padding-right: 2rem;
        }
        
        /* Tooltips */
        .tip {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 14px;
            height: 14px;
            background: var(--border);
            color: var(--text-muted);
            border-radius: 50%;
            font-size: 0.65rem;
            font-weight: 600;
            cursor: help;
            position: relative;
        }
        
        .tip:hover { background: var(--primary); color: var(--bg); }
        
        .tip-content {
            position: absolute;
            bottom: calc(100% + 8px);
            left: 50%;
            transform: translateX(-50%);
            background: var(--text);
            color: var(--bg);
            padding: 0.625rem 0.75rem;
            border-radius: 6px;
            font-size: 0.75rem;
            font-weight: 400;
            line-height: 1.4;
            width: 220px;
            opacity: 0;
            visibility: hidden;
            transition: opacity 0.15s;
            z-index: 100;
            text-align: left;
        }
        
        .tip-content::after {
            content: '';
            position: absolute;
            top: 100%;
            left: 50%;
            transform: translateX(-50%);
            border: 5px solid transparent;
            border-top-color: var(--text);
        }
        
        .tip:hover .tip-content { opacity: 1; visibility: visible; }
        
        /* Button */
        .btn {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 0.5rem;
            padding: 0.875rem 2rem;
            font-size: 1rem;
            font-weight: 600;
            font-family: inherit;
            border: none;
            border-radius: 9999px;
            cursor: pointer;
            transition: all 0.15s;
        }
        
        .btn-primary {
            background: var(--primary);
            color: var(--bg);
        }
        
        .btn-primary:hover { background: var(--primary-hover); }
        .btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
        
        .actions {
            display: flex;
            justify-content: center;
            padding: 1.5rem 0;
        }
        
        /* Loading */
        .loading { display: none; align-items: center; gap: 0.5rem; }
        
        .spinner {
            width: 16px;
            height: 16px;
            border: 2px solid rgba(0,0,0,0.2);
            border-radius: 50%;
            border-top-color: var(--bg);
            animation: spin 0.6s linear infinite;
        }
        
        @keyframes spin { to { transform: rotate(360deg); } }
        
        /* Error */
        .error {
            background: rgba(255, 80, 0, 0.1);
            border: 1px solid var(--danger);
            color: var(--danger);
            padding: 0.75rem 1rem;
            border-radius: 8px;
            font-size: 0.875rem;
            margin-bottom: 1rem;
            display: none;
        }
        
        .error.visible { display: block; }
        
        /* Results */
        .results { display: none; }
        .results.visible { display: block; }
        
        /* Verdict Card */
        .verdict-card {
            background: var(--card-bg);
            border-radius: 12px;
            padding: 1.5rem;
            margin-bottom: 1.5rem;
            text-align: center;
        }
        
        .verdict-label {
            font-size: 0.75rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-muted);
            margin-bottom: 0.5rem;
        }
        
        .verdict-value {
            font-size: 2rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            margin-bottom: 0.25rem;
        }
        
        .verdict-value.buy { color: var(--success); }
        .verdict-value.rent { color: var(--warning); }
        
        .verdict-sub {
            color: var(--text-muted);
            font-size: 0.875rem;
        }
        
        /* Stats Row */
        .stats {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 1px;
            background: var(--border);
            border-radius: 12px;
            overflow: hidden;
            margin-bottom: 1.5rem;
        }
        
        @media (max-width: 640px) {
            .stats { grid-template-columns: repeat(2, 1fr); }
        }
        
        .stat {
            background: var(--card-bg);
            padding: 1rem;
            text-align: center;
        }
        
        .stat-value {
            font-size: 1.25rem;
            font-weight: 600;
            color: var(--text);
            margin-bottom: 0.125rem;
        }
        
        .stat-label {
            font-size: 0.7rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: var(--text-muted);
        }
        
        /* Ledger */
        .ledger-wrap {
            background: var(--card-bg);
            border-radius: 12px;
            overflow: hidden;
            margin-bottom: 1rem;
        }
        
        .ledger-header {
            padding: 1rem 1.25rem;
            border-bottom: 1px solid var(--border);
        }
        
        .ledger-title {
            font-size: 0.8rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--text-secondary);
        }
        
        .ledger-scroll {
            overflow-x: auto;
        }
        
        .ledger {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
            font-variant-numeric: tabular-nums;
        }
        
        .ledger th {
            padding: 0.75rem 1rem;
            text-align: right;
            font-weight: 500;
            font-size: 0.7rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: var(--text-muted);
            border-bottom: 1px solid var(--border);
            white-space: nowrap;
        }
        
        .ledger th:first-child { text-align: center; width: 50px; }
        .ledger th:nth-child(2) { text-align: center; width: 70px; }
        
        .ledger td {
            padding: 0.625rem 1rem;
            text-align: right;
            border-bottom: 1px solid var(--border);
            color: var(--text-secondary);
        }
        
        .ledger td:first-child {
            text-align: center;
            color: var(--text-muted);
            font-weight: 500;
        }
        
        .ledger td:nth-child(2) { text-align: center; }
        
        .ledger tr:last-child td { border-bottom: none; }
        .ledger tr:hover td { background: var(--card-bg-hover); }
        
        .badge {
            display: inline-block;
            padding: 0.2rem 0.5rem;
            border-radius: 4px;
            font-size: 0.65rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.03em;
        }
        
        .badge-buy { background: rgba(0, 200, 5, 0.15); color: var(--success); }
        .badge-rent { background: rgba(255, 184, 0, 0.15); color: var(--warning); }
        
        .positive { color: var(--success); }
        .negative { color: var(--danger); }
        
        /* Legend */
        .legend {
            padding: 1rem 1.25rem;
            border-top: 1px solid var(--border);
        }
        
        .legend-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 0.5rem 1.5rem;
        }
        
        .legend-item {
            font-size: 0.75rem;
            color: var(--text-muted);
        }
        
        .legend-item strong {
            color: var(--text-secondary);
            font-weight: 500;
        }
    </style>
</head>
<body>
    <div class="app">
        <header>
            <div class="logo">To Rent or Not to Rent</div>
            <p class="tagline">That is the question</p>
        </header>
        
        <form id="analysisForm">
            <div class="sections-grid">
                <!-- Income -->
                <div class="section">
                    <div class="section-header">
                        <div class="section-title">Income</div>
                        <div class="section-hint">Tax bracket affects mortgage deductions</div>
                    </div>
                    <div class="section-content">
                        <div class="field">
                            <label class="field-label">Annual Income</label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="grossIncome" value="100000" min="0" step="1000" required>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">Filing Status</label>
                            <div class="field-input">
                                <select id="filingStatus" required>
                                    <option value="1">Single</option>
                                    <option value="2" selected>Married Joint</option>
                                    <option value="3">Married Separate</option>
                                    <option value="4">Head of Household</option>
                                </select>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">
                                Exemptions
                                <span class="tip">?<span class="tip-content">Usually equals family size—yourself, spouse, and dependents.</span></span>
                            </label>
                            <div class="field-input">
                                <input type="number" id="exemptions" value="2" min="1" max="20" required>
                            </div>
                        </div>
                    </div>
                </div>
                
                <!-- Home -->
                <div class="section">
                    <div class="section-header">
                        <div class="section-title">Home Purchase</div>
                        <div class="section-hint">20% down avoids PMI</div>
                    </div>
                    <div class="section-content">
                        <div class="field">
                            <label class="field-label">Purchase Price</label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="purchasePrice" value="450000" min="0" step="5000" required>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">Down Payment</label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="downPayment" value="90000" min="0" step="1000" required>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">
                                Property Tax Rate
                                <span class="tip">?<span class="tip-content">Varies by county, typically 0.5–2% of home value per year.</span></span>
                            </label>
                            <div class="field-input has-suffix">
                                <input type="number" id="propertyTaxRate" value="1.2" min="0" max="10" step="0.1" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                    </div>
                </div>
                
                <!-- Mortgage -->
                <div class="section">
                    <div class="section-header">
                        <div class="section-title">Mortgage</div>
                        <div class="section-hint">30-year fixed is most common</div>
                    </div>
                    <div class="section-content">
                        <div class="field">
                            <label class="field-label">Interest Rate</label>
                            <div class="field-input has-suffix">
                                <input type="number" id="interestRate" value="6.5" min="0" max="20" step="0.125" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">Loan Term</label>
                            <div class="field-input">
                                <select id="loanTerm" required>
                                    <option value="15">15 years</option>
                                    <option value="20">20 years</option>
                                    <option value="30" selected>30 years</option>
                                </select>
                            </div>
                        </div>
                    </div>
                </div>
                
                <!-- Growth -->
                <div class="section">
                    <div class="section-header">
                        <div class="section-title">Growth Rates</div>
                        <div class="section-hint">Be conservative—compounds over time</div>
                    </div>
                    <div class="section-content">
                        <div class="field">
                            <label class="field-label">
                                Home Appreciation
                                <span class="tip">?<span class="tip-content">National avg: 3–4%. Hot markets: 5–8%. Be conservative.</span></span>
                            </label>
                            <div class="field-input has-suffix">
                                <input type="number" id="homeAppreciation" value="3" min="-10" max="20" step="0.5" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">Income Growth</label>
                            <div class="field-input has-suffix">
                                <input type="number" id="incomeGrowth" value="3" min="-10" max="20" step="0.5" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">
                                Expense Growth
                                <span class="tip">?<span class="tip-content">Maintenance, insurance, utilities—typically tracks inflation at 3%.</span></span>
                            </label>
                            <div class="field-input has-suffix">
                                <input type="number" id="expenseGrowth" value="3" min="-10" max="20" step="0.5" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                    </div>
                </div>
                
                <!-- Rent -->
                <div class="section">
                    <div class="section-header">
                        <div class="section-title">Rent</div>
                        <div class="section-hint">Compare similar properties</div>
                    </div>
                    <div class="section-content">
                        <div class="field">
                            <label class="field-label">Monthly Rent</label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="monthlyRent" value="2500" min="0" step="100" required>
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">Annual Increase</label>
                            <div class="field-input has-suffix">
                                <input type="number" id="rentEscalation" value="3" min="-10" max="20" step="0.5" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                    </div>
                </div>
                
                <!-- Additional -->
                <div class="section">
                    <div class="section-header">
                        <div class="section-title">Additional</div>
                        <div class="section-hint">Optional—affects deductions</div>
                    </div>
                    <div class="section-content">
                        <div class="field">
                            <label class="field-label">Medical Expenses</label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="medicalExpenses" value="0" min="0" step="100">
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">
                                Vehicle Tax
                                <span class="tip">?<span class="tip-content">In Virginia, personal property tax = vehicle tax. Check your county bill.</span></span>
                            </label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="personalPropertyTax" value="800" min="0" step="100">
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">Charitable Giving</label>
                            <div class="field-input has-prefix">
                                <span class="prefix">$</span>
                                <input type="number" id="charitableContributions" value="1000" min="0" step="100">
                            </div>
                        </div>
                        <div class="field">
                            <label class="field-label">
                                Investment Return
                                <span class="tip">?<span class="tip-content">If you invested your down payment instead. Index funds avg ~7% pre-tax, 5% after.</span></span>
                            </label>
                            <div class="field-input has-suffix">
                                <input type="number" id="investmentReturn" value="5" min="-10" max="30" step="0.5" required>
                                <span class="suffix">%</span>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            
            <div class="error" id="errorMessage"></div>
            
            <div class="actions">
                <button type="submit" class="btn btn-primary" id="submitBtn">
                    <span class="btn-text">Calculate</span>
                    <span class="loading"><span class="spinner"></span> Calculating</span>
                </button>
            </div>
        </form>
        
        <div class="results" id="results">
            <div class="verdict-card">
                <div class="verdict-label">Recommendation</div>
                <div class="verdict-value buy" id="verdictValue">Buy in Year 5</div>
                <div class="verdict-sub" id="verdictText">Buying becomes financially better after 5 years</div>
            </div>
            
            <div class="stats">
                <div class="stat">
                    <div class="stat-value" id="monthlyPayment">$2,275</div>
                    <div class="stat-label">Monthly Payment</div>
                </div>
                <div class="stat">
                    <div class="stat-value" id="loanAmount">$360,000</div>
                    <div class="stat-label">Loan Amount</div>
                </div>
                <div class="stat">
                    <div class="stat-value" id="closingCosts">$14,850</div>
                    <div class="stat-label">Closing Costs</div>
                </div>
                <div class="stat">
                    <div class="stat-value" id="annualMaintenance">$13,500</div>
                    <div class="stat-label">Annual Upkeep</div>
                </div>
            </div>
            
            <div class="ledger-wrap">
                <div class="ledger-header">
                    <span class="ledger-title">Year-by-Year Breakdown</span>
                </div>
                <div class="ledger-scroll">
                    <table class="ledger">
                        <thead>
                            <tr>
                                <th>Yr</th>
                                <th></th>
                                <th>Own Cost</th>
                                <th>Rent Cost</th>
                                <th>Diff</th>
                                <th>Equity</th>
                                <th>Tax Save</th>
                                <th>Home Value</th>
                            </tr>
                        </thead>
                        <tbody id="ledgerBody"></tbody>
                    </table>
                </div>
                <div class="legend">
                    <div class="legend-grid">
                        <div class="legend-item"><strong>Own Cost</strong> – Present value of homeownership</div>
                        <div class="legend-item"><strong>Rent Cost</strong> – Present value of renting</div>
                        <div class="legend-item"><strong>Diff</strong> – Positive = buying wins</div>
                        <div class="legend-item"><strong>Equity</strong> – Principal paid into home</div>
                        <div class="legend-item"><strong>Tax Save</strong> – From mortgage deduction</div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <script>
        const form = document.getElementById('analysisForm');
        const submitBtn = document.getElementById('submitBtn');
        const btnText = submitBtn.querySelector('.btn-text');
        const loading = submitBtn.querySelector('.loading');
        const results = document.getElementById('results');
        const errorMessage = document.getElementById('errorMessage');
        
        function formatCurrency(value) {
            return new Intl.NumberFormat('en-US', {
                style: 'currency',
                currency: 'USD',
                minimumFractionDigits: 0,
                maximumFractionDigits: 0
            }).format(value);
        }
        
        function formatNumber(value) {
            return new Intl.NumberFormat('en-US', {
                minimumFractionDigits: 0,
                maximumFractionDigits: 0
            }).format(value);
        }
        
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            
            // Show loading
            btnText.style.display = 'none';
            loading.style.display = 'flex';
            submitBtn.disabled = true;
            errorMessage.classList.remove('visible');
            
            const data = {
                gross_income: parseFloat(document.getElementById('grossIncome').value),
                filing_status: parseInt(document.getElementById('filingStatus').value),
                exemptions: parseInt(document.getElementById('exemptions').value),
                purchase_price: parseFloat(document.getElementById('purchasePrice').value),
                down_payment: parseFloat(document.getElementById('downPayment').value),
                property_tax_rate: parseFloat(document.getElementById('propertyTaxRate').value),
                interest_rate: parseFloat(document.getElementById('interestRate').value),
                loan_term: parseInt(document.getElementById('loanTerm').value),
                home_appreciation: parseFloat(document.getElementById('homeAppreciation').value),
                income_growth: parseFloat(document.getElementById('incomeGrowth').value),
                expense_growth: parseFloat(document.getElementById('expenseGrowth').value),
                monthly_rent: parseFloat(document.getElementById('monthlyRent').value),
                rent_escalation: parseFloat(document.getElementById('rentEscalation').value),
                medical_expenses: parseFloat(document.getElementById('medicalExpenses').value) || 0,
                personal_property_tax: parseFloat(document.getElementById('personalPropertyTax').value) || 0,
                charitable_contributions: parseFloat(document.getElementById('charitableContributions').value) || 0,
                investment_return: parseFloat(document.getElementById('investmentReturn').value)
            };
            
            try {
                const response = await fetch('/api/analyze', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify(data)
                });
                
                if (!response.ok) {
                    const error = await response.json();
                    throw new Error(error.detail || 'Analysis failed');
                }
                
                const result = await response.json();
                displayResults(result);
                
            } catch (error) {
                errorMessage.textContent = 'Error: ' + error.message;
                errorMessage.classList.add('visible');
            } finally {
                btnText.style.display = 'inline';
                loading.style.display = 'none';
                submitBtn.disabled = false;
            }
        });
        
        function displayResults(result) {
            // Update stats
            document.getElementById('monthlyPayment').textContent = formatCurrency(result.monthly_payment);
            document.getElementById('loanAmount').textContent = formatCurrency(result.loan_amount);
            document.getElementById('closingCosts').textContent = formatCurrency(result.closing_costs);
            document.getElementById('annualMaintenance').textContent = formatCurrency(result.annual_maintenance);
            
            // Update verdict
            const verdictValue = document.getElementById('verdictValue');
            const verdictText = document.getElementById('verdictText');
            
            if (result.crossover_year) {
                verdictValue.className = 'verdict-value buy';
                verdictValue.textContent = `Buy in Year ${result.crossover_year}`;
                verdictText.textContent = `Buying becomes financially better after ${result.crossover_year} year${result.crossover_year > 1 ? 's' : ''}`;
            } else {
                verdictValue.className = 'verdict-value rent';
                verdictValue.textContent = 'Keep Renting';
                verdictText.textContent = 'Renting stays better for the full 20-year analysis';
            }
            
            // Update ledger
            const tbody = document.getElementById('ledgerBody');
            tbody.innerHTML = '';
            
            for (const year of result.years) {
                const row = document.createElement('tr');
                const diffClass = year.difference >= 0 ? 'positive' : 'negative';
                const badgeClass = year.decision === 'BUY' ? 'badge-buy' : 'badge-rent';
                
                row.innerHTML = `
                    <td>${year.year}</td>
                    <td><span class="badge ${badgeClass}">${year.decision}</span></td>
                    <td>${formatCurrency(year.re_cost_pv)}</td>
                    <td>${formatCurrency(year.rent_pv)}</td>
                    <td class="${diffClass}">${formatCurrency(year.difference)}</td>
                    <td>${formatCurrency(year.equity)}</td>
                    <td>${formatCurrency(year.tax_savings)}</td>
                    <td>${formatCurrency(year.home_value)}</td>
                `;
                tbody.appendChild(row);
            }
            
            // Show results
            results.classList.add('visible');
            results.scrollIntoView({ behavior: 'smooth' });
        }
    </script>
</body>
</html>'''


if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    uvicorn.run(app, host=args.host, port=args.port)
