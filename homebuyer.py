#!/usr/bin/env python3
"""
Home Purchase vs. Rent — financial analysis core.

Stdlib-only Python port of HM26.TXT (Steven H. Rossi). Runs on stock
python3 with no third-party packages, and is also imported by app.py
(the FastAPI hosted version).

CLI usage:
    python3 homebuyer.py                # run with HM26.TXT defaults, print BASIC-style table
    python3 homebuyer.py --interactive  # prompt for each input like the BASIC program
    python3 homebuyer.py --json         # emit machine-readable JSON

Requires Python 3.7+.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import List, Optional


# =============================================================================
# DATA MODELS
# =============================================================================


@dataclass
class AnalysisInput:
    """Input parameters for the rent vs buy analysis."""

    # Income
    gross_income: float
    filing_status: int  # 1=Single 2=MFJ 3=MFS 4=HoH

    # House
    purchase_price: float
    down_payment: float
    property_tax_rate: float  # percent

    # Mortgage
    interest_rate: float  # percent
    loan_term: int  # years

    # Escalation rates (percent per year)
    home_appreciation: float
    income_growth: float
    expense_growth: float

    # Rent
    monthly_rent: float
    rent_escalation: float  # percent per year

    # Investment & inflation
    investment_return: float  # percent (after-tax)
    inflation_rate: float = 2.4  # percent, used to discount to present-day dollars

    # Schedule A inputs
    medical_expenses: float = 200.0
    personal_property_tax: float = 2000.0
    charitable_contributions: float = 2000.0

    # Exemptions are no longer federally deductible (TCJA/OBBBA); kept for VA.
    exemptions: int = 0

    # Virginia constants — defaults are 2026-current values. The original
    # BASIC used $5000/$3000 std deduction and $800/exemption (pre-2024 VA).
    # Pass legacy values here to reproduce the BASIC output exactly.
    va_standard_deduction_single: float = 8500.0
    va_standard_deduction_joint: float = 17000.0
    va_per_exemption: float = 930.0


@dataclass
class YearResult:
    """Detailed results for a single year."""

    year: int
    decision: str  # "BUY" or "RENT"

    # Fields used by the website
    re_cost_pv: float       # PROF3 — present-value cost of owning
    rent_pv: float          # RT2  — present-value cost of renting
    difference: float       # RT3  — rent_pv - re_cost_pv
    equity: float           # cumulative principal paid (no down payment)
    tax_savings: float      # TAX1 - TAX, this year only
    home_value: float       # SP * (1+E)^R, ignoring realtor fee
    loan_balance: float     # BOL — principal balance at year end

    # Extended detail (matches BASIC printout)
    taxable_income_no_home: float
    taxable_income_with_home: float
    sale_price_after_realtor: float
    net_after_sale: float
    cum_expenses: float
    interest_paid: float
    principal_paid: float
    cum_principal_with_down: float
    fed_tax_no_home: float
    fed_tax_with_home: float
    re_loss: float          # PROF2 — undiscounted real-estate loss
    cum_rent: float         # RT — undiscounted cumulative rent loss


@dataclass
class AnalysisResult:
    """Complete analysis results."""

    monthly_payment: float
    annual_payment: float
    loan_amount: float
    closing_costs: float
    annual_maintenance: float
    crossover_year: Optional[int]
    standard_deduction: float
    taxable_income_initial: float
    inflation_rate: float
    investment_rate: float
    years: List[YearResult] = field(default_factory=list)


# =============================================================================
# TAX FUNCTIONS — 2026 federal brackets (matches HM26.TXT)
# =============================================================================


def calc_tax_single(income: float) -> float:
    if income < 0:
        income = 0
    if income <= 12400:
        return 0.10 * income
    if income <= 50400:
        return 1240 + 0.12 * (income - 12400)
    if income <= 105700:
        return 5800 + 0.22 * (income - 50400)
    if income <= 201775:
        return 17966 + 0.24 * (income - 105700)
    if income <= 256225:
        return 41024 + 0.32 * (income - 201775)
    if income <= 640600:
        return 58448 + 0.35 * (income - 256225)
    return 192979.25 + 0.37 * (income - 640600)


def calc_tax_married_joint(income: float) -> float:
    if income < 0:
        income = 0
    if income <= 24800:
        return 0.10 * income
    if income <= 100800:
        return 2480 + 0.12 * (income - 24800)
    if income <= 211400:
        return 11600 + 0.22 * (income - 100800)
    if income <= 403550:
        return 35932 + 0.24 * (income - 211400)
    if income <= 512450:
        return 82048 + 0.32 * (income - 403550)
    if income <= 768700:
        return 116896 + 0.35 * (income - 512450)
    return 206583.5 + 0.37 * (income - 768700)


def calc_tax_married_sep(income: float) -> float:
    if income < 0:
        income = 0
    if income <= 12400:
        return 0.10 * income
    if income <= 50400:
        return 1240 + 0.12 * (income - 12400)
    if income <= 105700:
        return 5800 + 0.22 * (income - 50400)
    if income <= 201775:
        return 17966 + 0.24 * (income - 105700)
    if income <= 256225:
        return 41024 + 0.32 * (income - 201775)
    if income <= 384350:
        return 58448 + 0.35 * (income - 256225)
    return 103291.75 + 0.37 * (income - 384350)


def calc_tax_head_household(income: float) -> float:
    if income < 0:
        income = 0
    if income <= 17700:
        return 0.10 * income
    if income <= 67450:
        return 1770 + 0.12 * (income - 17700)
    if income <= 105700:
        return 7740 + 0.22 * (income - 67450)
    if income <= 201750:
        return 16155 + 0.24 * (income - 105700)
    if income <= 256200:
        return 39207 + 0.32 * (income - 201750)
    if income <= 640600:
        return 56631 + 0.35 * (income - 256200)
    return 191171 + 0.37 * (income - 640600)


_TAX_FUNCS = {
    1: calc_tax_single,
    2: calc_tax_married_joint,
    3: calc_tax_married_sep,
    4: calc_tax_head_household,
}


def calc_federal_tax(income: float, status: int) -> float:
    return _TAX_FUNCS.get(status, calc_tax_single)(income)


def calc_state_tax(income: float) -> float:
    """Virginia state income tax. Brackets are not indexed for inflation."""
    if income < 0:
        income = 0
    if income <= 3000:
        return 0.02 * income
    if income <= 5000:
        return 60 + 0.03 * (income - 3000)
    if income <= 17000:
        return 120 + 0.05 * (income - 5000)
    return 720 + 0.0575 * (income - 17000)


# Federal standard deduction, 2026 (matches HM26.TXT lines 2880-2910)
_STD_DED = {1: 16100.0, 2: 32200.0, 3: 16100.0, 4: 24150.0}


# =============================================================================
# ANALYSIS ENGINE
# =============================================================================


def run_analysis(params: AnalysisInput) -> AnalysisResult:
    DS = _STD_DED.get(params.filing_status, _STD_DED[2])
    S_initial = params.gross_income - DS

    SP = params.purchase_price
    DP = params.down_payment
    loan_amount = SP - DP

    closing_costs = SP * 0.025 + 0.01 * loan_amount
    annual_maintenance = SP * 0.03

    I = params.interest_rate / 100
    E = params.home_appreciation / 100
    E1 = params.income_growth / 100
    E2 = params.rent_escalation / 100
    E3 = params.expense_growth / 100
    RTP = params.property_tax_rate / 100
    DISC = 1 + params.investment_return / 100
    INF = params.inflation_rate / 100

    T = params.loan_term
    K = min(T, 20)

    BP1_va = (
        params.va_standard_deduction_single
        if params.filing_status in (1, 3)
        else params.va_standard_deduction_joint
    )

    # Amortization — month-by-month per BASIC (not closed-form)
    EQ = [0.0] * (K + 2)
    IN = [0.0] * (K + 2)

    months_remaining = T * 12
    P = loan_amount
    monthly_rate = I / 12
    M1 = 0.0

    for year in range(1, K + 1):
        for _ in range(12):
            if months_remaining <= 0:
                break
            rate_factor = (1 + monthly_rate) ** months_remaining
            M1 = P * monthly_rate * rate_factor / (rate_factor - 1)
            interest_portion = P * monthly_rate
            principal_portion = M1 - interest_portion
            EQ[year] += principal_portion
            IN[year] += interest_portion
            months_remaining -= 1
            P -= principal_portion

    monthly_payment = M1
    annual_payment = monthly_payment * 12

    # Initialize per BASIC line 120: R=1:RT=RT1:TS=0:EX=EX1:PROF=0:EQ=0
    RT1 = params.monthly_rent * 12
    RT = RT1
    TS = 0.0
    EX1 = annual_maintenance
    EX = annual_maintenance
    EQ_total = 0.0
    RTAX1 = 0.0
    TOT1 = annual_payment
    TOT = annual_payment
    DPL = DP + closing_costs
    S1 = S_initial
    S_current = S_initial

    REALTOR_FEE = 0.06
    AGI = params.gross_income
    medical_floor = AGI * 0.075

    results: List[YearResult] = []

    for R in range(1, K + 1):
        # Federal tax without itemizing (TAX1 in BASIC)
        TAX1 = calc_federal_tax(S_current, params.filing_status)

        # Schedule A — Virginia state tax computed iteratively
        # Pass 1: state tax assuming no itemized state-tax deduction yet
        SV = AGI - params.exemptions * params.va_per_exemption - BP1_va
        VTAX = calc_state_tax(SV)

        D1 = max(0.0, params.medical_expenses - medical_floor)
        escalated_price = SP * ((1 + E) ** R)
        RTAX = RTP * escalated_price
        D3 = IN[R]
        D4 = params.charitable_contributions
        D2 = VTAX + RTAX + params.personal_property_tax
        DT = D1 + D2 + D3 + D4
        Z = DT if DT > DS else DS

        # Pass 2: if itemizing, the federal deduction for state tax shrinks the
        # effective VA tax base (Schedule A subtracts itself). Re-run state tax
        # against the reduced base and recompute itemized total.
        if Z != DS and S_current != 0:
            SV = SV - (Z - VTAX)
            VTAX = calc_state_tax(SV)
            D2 = VTAX + RTAX + params.personal_property_tax
            DT = D1 + D2 + D3 + D4
            Z = DT if DT > DS else DS

        RTAX1 = RTAX + RTAX1 * DISC

        # Federal tax with house (using itemized vs standard, whichever larger)
        if Z == DS:
            TAX = TAX1
            S_with = S_current
        else:
            S_with = S_current - Z + DS
            TAX = calc_federal_tax(S_with, params.filing_status)

        tax_savings_year = TAX1 - TAX
        TS = TS + tax_savings_year

        EQ_total += EQ[R]
        BOL = loan_amount - EQ_total
        DPL = DPL * DISC

        SP1 = SP * ((1 + E) ** R) * (1 - REALTOR_FEE)
        SP2 = SP1 - SP

        TOT = TOT * DISC
        EX_at_year = EX * DISC

        PROF2 = -(SP1 + TS - TOT - BOL - DPL - EX_at_year - RTAX1)
        PROF3 = PROF2 / ((1 + INF) ** R)

        # Advance accumulators for next year (BASIC lines 630-680)
        TOT = TOT + TOT1
        EX1 = EX1 * (1 + E3)
        RT1 = RT1 * (1 + E2)
        TS = TS * DISC
        EX = EX_at_year + EX1

        RT_at_year = RT * DISC
        RT2 = RT_at_year / ((1 + INF) ** R)
        RT3 = RT2 - PROF3
        decision = "BUY" if RT3 >= 0 else "RENT"

        cum_principal_with_down = DP + EQ_total

        results.append(
            YearResult(
                year=R,
                decision=decision,
                re_cost_pv=PROF3,
                rent_pv=RT2,
                difference=RT3,
                equity=EQ_total,
                tax_savings=tax_savings_year,
                home_value=escalated_price,
                loan_balance=BOL,
                taxable_income_no_home=S_current,
                taxable_income_with_home=S_with,
                sale_price_after_realtor=SP1,
                net_after_sale=SP2,
                cum_expenses=EX_at_year,
                interest_paid=IN[R],
                principal_paid=EQ[R],
                cum_principal_with_down=cum_principal_with_down,
                fed_tax_no_home=TAX1,
                fed_tax_with_home=TAX,
                re_loss=PROF2,
                cum_rent=RT_at_year,
            )
        )

        RT = RT_at_year + RT1
        S1 = S1 * (1 + E1)
        S_current = S1

    crossover = next((r.year for r in results if r.decision == "BUY"), None)

    return AnalysisResult(
        monthly_payment=monthly_payment,
        annual_payment=annual_payment,
        loan_amount=loan_amount,
        closing_costs=closing_costs,
        annual_maintenance=annual_maintenance,
        crossover_year=crossover,
        standard_deduction=DS,
        taxable_income_initial=S_initial,
        inflation_rate=params.inflation_rate,
        investment_rate=params.investment_return,
        years=results,
    )


# =============================================================================
# BASIC-STYLE TEXT OUTPUT
# =============================================================================


def _bint(v: float) -> str:
    """Format a float as BASIC's `INT(v+.5)` would: integer, leading space if non-negative."""
    n = int(v + 0.5) if v >= 0 else -int(-v + 0.5)
    if n > 9999999:
        return ">9999999"
    if n < -9999999:
        return "<-9999999"
    return f" {n}" if n >= 0 else str(n)


def _zone(s: str, width: int = 14) -> str:
    """Pad `s` to `width` characters with trailing spaces (BASIC PRINT zone)."""
    return s + " " * max(0, width - len(s))


def _row(year_str: str, cells: List[str]) -> str:
    """Compose a row: year zone + ':   ' + cell + ':   ' + cell ..."""
    parts = [_zone(year_str, 14)]
    for c in cells:
        parts.append(":   " + _zone(c, 10))
    return "".join(parts).rstrip()


def format_basic_output(params: AnalysisInput, result: AnalysisResult, notes: str = "") -> str:
    """Return BASIC-style output matching HM26.TXT's printout."""
    bar = "-" * 126
    lines: List[str] = []
    lines.append(bar)

    DS = result.standard_deduction
    S = result.taxable_income_initial
    SP = params.purchase_price

    # Header block (3 columns of label/value pairs)
    lines.append(
        f"    TAXABLE INCOME............ {int(S):<10} :    "
        f"SELLING PRICE OF HOME .... {int(SP):<10}:    ESCALATION RATES OF:"
    )
    lines.append(
        f"    MONTHLY RENT.............. {int(params.monthly_rent):<10} :    "
        f"DOWNPAYMENT............... {int(params.down_payment):<10}:      "
        f"SALE PRICE OF HOME.... {params.home_appreciation:g} %"
    )
    lines.append(
        f"    ANNUAL EXPENSES........... {int(result.annual_maintenance):<10} :    "
        f"MORTGAGE INTEREST RATE.... {params.interest_rate:g} %    :      "
        f"YOUR TAXABLE INCOME... {params.income_growth:g} %"
    )
    lines.append(
        f"    CLOSING EXPENSES.......... {int(result.closing_costs):<10} :    "
        f"TERM OF LOAN IN YEARS..... {params.loan_term:<10}:      "
        f"ANNUAL EXPENSES....... {params.expense_growth:g} %"
    )
    lines.append(
        f"    AFTER-TAX INVEST RATE..... {params.investment_return:g} %        :    "
        f"MONTHLY MORTGAGE PAYMENT.. {round(result.monthly_payment, 2):<8} :      "
        f"RENT.................. {params.rent_escalation:g} %"
    )
    lines.append(bar)

    # First detail block headers
    lines.append(
        " YEARS AFTER  :   TAXABLE   :   TAXABLE   : SALE  PRICE :  NET AFTER  :"
        " CUM. ANNUAL :  INTEREST   :  PRINCIPAL  : CUM. PRINC."
    )
    lines.append(
        " PURCHASE     :   INCOME    :   INCOME    :  AFTER  6%  :  SALE  (1)  :"
        "  EXPENSES   :   PAYMENT   : THIS   YEAR :  INCLUDING"
    )
    lines.append(
        "              : W/O   HOME  : WITH  HOME  : REALTOR FEE :             :"
        "  THIS YEAR  :             :             : DOWNPAYMENT"
    )
    lines.append(bar)

    for y in result.years:
        lines.append(
            _row(
                f"     {_bint(y.year)}",
                [
                    _bint(y.taxable_income_no_home),
                    _bint(y.taxable_income_with_home),
                    _bint(y.sale_price_after_realtor),
                    _bint(y.net_after_sale),
                    _bint(y.cum_expenses),
                    _bint(y.interest_paid),
                    _bint(y.principal_paid),
                    _bint(y.cum_principal_with_down),
                ],
            )
        )

    lines.append(bar)
    lines.append(
        " YEARS AFTER  : FEDERAL TAX : FEDERAL TAX :  R.E. LOSS  :R.E. LOSS IN :"
        " CUM. ANNUAL : RENT LOSS IN:DIFF BETWEEN :LIVE  IN FOR"
    )
    year_label = date.today().year
    lines.append(
        f" PURCHASE     : W/O   HOME  : WITH  HOME  :     (2)     :{year_label}  DOLLARS:"
        f"  RENT LOSS  :{year_label}  DOLLARS: R.E. & RENT :THESE  YEARS"
    )
    lines.append(
        f"              :             :             :             :     (3)     :"
        f"             :     (4)     :LOSS IN {year_label}$:I(WE) SHOULD"
    )
    lines.append(bar)

    for y in result.years:
        lines.append(
            _row(
                f"     {_bint(y.year)}",
                [
                    _bint(y.fed_tax_no_home),
                    _bint(y.fed_tax_with_home),
                    _bint(y.re_loss),
                    _bint(y.re_cost_pv),
                    _bint(y.cum_rent),
                    _bint(y.rent_pv),
                    _bint(y.difference),
                    f" {y.decision}",
                ],
            )
        )

    lines.append(bar)
    crossover = (
        f" BUY IN YEAR {result.crossover_year}"
        if result.crossover_year is not None
        else " IT DOESN'T PAY TO BUY."
    )
    note_str = f"{notes}. " if notes else ""
    lines.append(
        f"FOOTNOTES: {note_str}Run {date.today().strftime('%m-%d-%Y')}. "
        f"Inflation {params.inflation_rate:g} %.{crossover}"
    )
    lines.append(
        "(1) NET AFTER SALE IS THE SALE PRICE AFTER REAL ESTATE FEES MINUS "
        "THE ORIGINAL SALE PRICE OF THE HOME AT PURCHASE."
    )
    lines.append(
        "(2) NET AFTER SALE + TAX SAVINGS + PRINC. - "
        "(MORT PAYMENTS, INT LOSS ON DNPAYMENT, CUM. ANNUAL & CLOSING EXPENSES & RE TAXES)."
    )
    lines.append(f"(3) THIS IS THE EQUIVALENT TO R.E. LOSS IN {year_label} DOLLARS.")
    lines.append(f"(4) THIS IS THE EQUIVALENT RENT LOSS IN {year_label} DOLLARS.")
    lines.append("(5) DISCLAIMER: THE NUMBERS HERE ARE FOR ESTIMATES ONLY.")
    lines.append(
        "(C) COPYRIGHT 1984-2026 STEVEN H. ROSSI, P.E., PMP, LEED AP, CCP, CFM. "
        "ALL RIGHTS RESERVED."
    )

    return "\n".join(lines)


# =============================================================================
# CLI
# =============================================================================


# HM26.TXT defaults — used when running non-interactive
_BASIC_DEFAULTS = AnalysisInput(
    gross_income=228000.0,
    filing_status=2,
    purchase_price=920000.0,
    down_payment=200000.0,
    property_tax_rate=1.1225,
    interest_rate=6.25,
    loan_term=30,
    home_appreciation=3.0,
    income_growth=3.0,
    expense_growth=1.0,
    monthly_rent=3800.0,
    rent_escalation=10.0,
    investment_return=9.0,
    inflation_rate=2.4,
    medical_expenses=200.0,
    personal_property_tax=2000.0,
    charitable_contributions=2000.0,
    exemptions=0,
)


def _ask(prompt: str, default: float) -> float:
    raw = input(f"{prompt} (CR={default}): ").strip()
    if not raw:
        return default
    return float(raw)


def _ask_int(prompt: str, default: int) -> int:
    raw = input(f"{prompt} (CR={default}): ").strip()
    if not raw:
        return default
    return int(raw)


def _interactive_input() -> tuple[AnalysisInput, str]:
    """Reproduce HM26.TXT's interactive input prompts."""
    print("This program estimates whether to buy or rent a home in Virginia.")
    print("Press Enter to accept each default.\n")

    inflation = _ask("WHAT INFLATION RATE DO YOU PREDICT", 2.4)
    gross = _ask("WHAT IS YOUR ADJUSTED GROSS INCOME", 228000)
    print("(1) SNGL (2) MAR JNT (3) MAR SEP (4) HEAD OF HOUSE")
    status = _ask_int("ENTER FILING STATUS", 2)
    sp = _ask("WHAT IS THE SELLING PRICE OF THE HOME", 920000)
    dp = _ask("HOW MUCH DOWN PAYMENT", 200000)
    rtp = _ask("ENTER PROPERTY TAX RATE IN PERCENT", 1.1225)
    i = _ask("WHAT IS THE INTEREST RATE OF YOUR MORTGAGE", 6.25)
    t = _ask_int("WHAT IS THE TERM OF YOUR LOAN IN YEARS", 30)
    print("INPUT YOUR ESCALATION PREDICTIONS OF...")
    e = _ask("...THE SELLING PRICE OF YOUR HOME", 3)
    e1 = _ask("...YOUR INCOME", 3)
    e3 = _ask("...THE ANNUAL EXPENSES OF YOUR HOME", 1)
    rt = _ask("ENTER MONTHLY RENT", 3800)
    e2 = _ask("AT WHAT RATE DO YOU EXPECT YOUR RENT TO ESCALATE", 10)
    print("ENTER MEDICINE AND DRUG EXPENSES, INSURANCE PREMIUMS")
    mt = _ask("AND OTHER MEDICAL EXPENSES", 200)
    ptax = _ask("ENTER ALL PERSONAL PROPERTY TAX PAID", 2000)
    d4 = _ask("CONTRIBUTIONS TO CHARITY", 2000)
    disc = _ask("ENTER AFTER-TAX INVEST RATE", 9)
    notes = input("NOTES? (NO COMMA): ").strip()

    return (
        AnalysisInput(
            gross_income=gross,
            filing_status=status,
            purchase_price=sp,
            down_payment=dp,
            property_tax_rate=rtp,
            interest_rate=i,
            loan_term=t,
            home_appreciation=e,
            income_growth=e1,
            expense_growth=e3,
            monthly_rent=rt,
            rent_escalation=e2,
            investment_return=disc,
            inflation_rate=inflation,
            medical_expenses=mt,
            personal_property_tax=ptax,
            charitable_contributions=d4,
            exemptions=0,
        ),
        notes,
    )


def _result_to_dict(result: AnalysisResult) -> dict:
    return asdict(result)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="prompt for each input (mirrors HM26.TXT)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable JSON instead of the BASIC-style table",
    )
    args = parser.parse_args(argv)

    if args.interactive:
        params, notes = _interactive_input()
    else:
        params, notes = _BASIC_DEFAULTS, ""

    result = run_analysis(params)

    if args.json:
        print(json.dumps(_result_to_dict(result), indent=2))
    else:
        print(format_basic_output(params, result, notes=notes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
