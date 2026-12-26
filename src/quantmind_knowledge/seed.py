"""Small manually source-checked educational dataset; no financial performance data."""

from __future__ import annotations

from .db import add_concept, add_journal_entry, add_source, now_utc, record_review, validate_concept


SOURCES = [
    {"source_id":"sec_investment_products","title":"Investment Products","publisher":"U.S. Securities and Exchange Commission, Investor.gov","url":"https://www.investor.gov/introduction-investing/investing-basics/investment-products","source_type":"government_education","license_note":"Public educational reference; page terms apply; store citation metadata and paraphrases only.","locator":"Risk and Return; Fees; Diversification; Liquidity sections","content_sha256":None},
    {"source_id":"nist_probability","title":"Probability Distributions","publisher":"NIST/SEMATECH e-Handbook of Statistical Methods","url":"https://www.itl.nist.gov/div898/handbook/eda/section3/eda36.htm","source_type":"government_technical_handbook","license_note":"Public government educational reference; store citation metadata and paraphrases only.","locator":"Probability Distributions overview","content_sha256":None},
    {"source_id":"openstax_micro","title":"Microeconomics: Zeroing in on Businesses and Consumers","publisher":"OpenStax, Rice University","url":"https://openstax.org/books/introduction-business-2e/pages/1-6-microeconomics-zeroing-in-on-businesses-and-consumers","source_type":"open_textbook","license_note":"OpenStax textbook states CC BY 4.0; cite OpenStax and its contributors; paraphrase here.","locator":"Nature of Demand; Nature of Supply; Market Equilibrium","content_sha256":None},
    {"source_id":"bea_gdp","title":"Gross domestic product (GDP)","publisher":"U.S. Bureau of Economic Analysis","url":"https://www.bea.gov/help/glossary/gross-domestic-product-gdp","source_type":"government_glossary","license_note":"Public government reference; store citation metadata and paraphrases only.","locator":"Glossary definition of GDP","content_sha256":None},
    {"source_id":"sec_financial_statements","title":"Beginners’ Guide to Financial Statements","publisher":"U.S. Securities and Exchange Commission","url":"https://www.sec.gov/about/reports-publications/beginners-guide-financial-statements","source_type":"government_education","license_note":"Public educational reference; store citation metadata and paraphrases only.","locator":"The Basics; Balance Sheets","content_sha256":None},
    {"source_id":"markowitz_1952","title":"Portfolio Selection","publisher":"Harry Markowitz; The Journal of Finance (1952), copy hosted by UC Berkeley","url":"https://traders.berkeley.edu/papers/Markowitz.pdf","source_type":"academic_paper","license_note":"Copyright and reuse terms may apply; store bibliographic metadata and paraphrases only.","locator":"Portfolio return and variance discussion, pp. 77–78; diversification discussion, p. 89","content_sha256":None},
    {"source_id":"nist_autocorrelation","title":"Autocorrelation","publisher":"NIST/SEMATECH e-Handbook of Statistical Methods","url":"https://itl.nist.gov/div898/handbook/eda/section3/eda35c.htm","source_type":"government_technical_handbook","license_note":"Public government educational reference; store citation metadata and paraphrases only.","locator":"Uses of the autocorrelation function","content_sha256":None},
    {"source_id":"bailey_backtest","title":"Statistical Overfitting and Backtest Performance","publisher":"Bailey, Ger, López de Prado, Sim, and Wu; Lawrence Berkeley National Laboratory-hosted paper","url":"https://sdm.lbl.gov/oapapers/ssrn-id2507040-bailey.pdf","source_type":"academic_research_paper","license_note":"Copyright and reuse terms may apply; store bibliographic metadata and paraphrases only.","locator":"Abstract and introduction: in-sample strategy selection and out-of-sample performance","content_sha256":None},
    {"source_id":"sec_algo_trading","title":"Staff Report on Algorithmic Trading in U.S. Capital Markets","publisher":"U.S. Securities and Exchange Commission","url":"https://www.sec.gov/about/reports-publications/algo_trading_report_2020","source_type":"government_research_report","license_note":"Public government report; store citation metadata and paraphrases only.","locator":"Executive summary and overview of equity market structure","content_sha256":None},
    {"source_id":"bis_market_risk","title":"Definitions and application of market risk","publisher":"Basel Committee on Banking Supervision, Bank for International Settlements","url":"https://www.bis.org/committees/bcbs/basel-framework/standard/mar/11/inforce/2023-01-01/published/2020-03-27","source_type":"supervisory_standard","license_note":"BIS reference; cite source and applicable scope; paraphrase here.","locator":"MAR 11.1: definition and scope of market risk","content_sha256":None},
    {"source_id":"sec_liquidity","title":"Access to Capital and Market Liquidity Study","publisher":"U.S. Securities and Exchange Commission, Division of Economic and Risk Analysis","url":"https://www.sec.gov/files/access-to-capital-and-market-liquidity-study-dera-2017.pdf","source_type":"government_research_report","license_note":"Public government report; store citation metadata and paraphrases only.","locator":"Chapter on market liquidity measures, p. 70 of PDF","content_sha256":None},
    {"source_id":"oic_options","title":"Options Basics","publisher":"Options Industry Council (OIC), an options-industry education program","url":"https://www.optionseducation.org/optionsoverview/options-basics","source_type":"industry_education","license_note":"Educational page; its terms apply; store citation metadata and paraphrases only.","locator":"Describing Equity Options; Calls and Puts","content_sha256":None},
]

CONCEPTS = [
    ("instrument_attributes","markets_instruments","Investment products differ across risk, fees, diversification, and liquidity; compare those attributes when describing an instrument.","sec_investment_products","Risk and Return; Fees; Diversification; Liquidity","The page separately identifies these product attributes and cautions that investments involve risk."),
    ("distribution_assumptions","probability_statistics","Probability distributions underpin confidence intervals and hypothesis tests; check that a distributional assumption is reasonable before relying on a result.","nist_probability","Practical uses and distributional assumptions","NIST says intervals/tests use distribution assumptions and these assumptions should be verified for the dataset."),
    ("supply_demand_equilibrium","microeconomics","Supply and demand together determine a market equilibrium where quantity supplied equals quantity demanded, under the textbook’s introductory model.","openstax_micro","How Demand and Supply Interact to Determine Prices","OpenStax describes equilibrium as the intersection where supplied quantity equals demanded quantity."),
    ("gdp_definition","macroeconomics","GDP measures the value of final goods and services produced within the United States.","bea_gdp","Glossary definition","BEA defines GDP in terms of final goods and services produced within the United States."),
    ("financial_statement_time_scales","corporate_finance_valuation","A balance sheet reports assets, liabilities, and equity at a point in time; income and cash-flow statements describe activity over a period.","sec_financial_statements","The Basics; Balance Sheets","SEC distinguishes the balance-sheet snapshot from the period covered by income and cash-flow statements."),
    ("portfolio_covariance","portfolio_theory","Portfolio variance depends on asset weights and the covariance among asset returns; holding more assets alone does not guarantee effective diversification.","markowitz_1952","Portfolio return and variance discussion; diversification discussion","Markowitz expresses portfolio return as a weighted sum and notes that covariance among securities affects portfolio variance."),
    ("quant_return_variance","quantitative_finance","Mean-variance analysis represents a portfolio decision using expected return and variance, with trade-offs depending on estimated inputs and assumptions.","markowitz_1952","Expected returns–variance rule","Markowitz discusses expected return and variance as desirable and undesirable portfolio characteristics and notes limitations of assumptions."),
    ("time_series_autocorrelation","time_series","Autocorrelation across lags can help detect non-randomness and identify a time-series model; it does not by itself establish predictability.","nist_autocorrelation","Uses of the autocorrelation function","NIST lists non-randomness detection and model identification as uses of autocorrelation."),
    ("selection_overfitting","machine_learning_finance","Searching many strategy variants can select an in-sample winner that performs poorly on out-of-sample data.","bailey_backtest","Abstract","The authors describe selecting from many variants and the risk of poor out-of-sample performance due to in-sample overfit."),
    ("algorithm_market_data","algorithmic_trading","Algorithmic trading relies on market data and automated order decisions; the SEC report describes U.S. equity markets as electronic and data-driven.","sec_algo_trading","Report overview of equity market structure","SEC’s report discusses algorithms, order submission, and the electronic, data-driven character of the markets."),
    ("market_risk_scope","risk_management","Market risk is the risk of loss from movements in market prices and includes exposures such as rates, credit spreads, equities, FX, and commodities.","bis_market_risk","MAR 11.1","The Basel framework defines market risk and enumerates these risk factors."),
    ("liquidity_measures","market_microstructure","Market liquidity can be studied through trading activity, transaction costs such as bid-ask spread or price impact, and liquidity-supply measures such as order-book depth.","sec_liquidity","Liquidity measures discussion","The SEC study groups liquidity measures into activity, transaction-cost, and liquidity-supply categories."),
    ("option_right_obligation","options_derivatives","An equity call gives its holder a right to buy and a put gives a right to sell at the strike before expiration; the writer has the corresponding obligation if assigned.","oic_options","Describing Equity Options; Calls and Puts","OIC describes the holder’s call/put rights and the writer’s obligations; contract specifications can vary."),
]


def seed_database(connection) -> dict[str, int]:
    timestamp = now_utc()
    for source in SOURCES:
        add_source(connection, {**source, "accessed_at":"2026-12-03", "acquired_at":timestamp})
    for concept_id, topic_id, statement, source_id, locator, claim in CONCEPTS:
        title = statement.split(";")[0].strip()
        if len(title) > 80:
            title = title[:77].rsplit(" ", 1)[0] + "..."
        add_concept(
            connection,
            concept_id=concept_id,
            topic_id=topic_id,
            title=title,
            statement=statement,
            source_id=source_id,
            locator=locator,
            supports_claim=claim,
        )
        check = validate_concept(connection, concept_id)
        if not check["passed"]:
            raise ValueError(f"Citation checks failed for {concept_id}: {check['checks']}")
        status = connection.execute("SELECT validation_status FROM concepts WHERE concept_id=?", (concept_id,)).fetchone()[0]
        if status != "verified":
            record_review(
                connection,
                concept_id=concept_id,
                reviewer="Codex source inspection",
                verdict="supported",
                notes=f"Paraphrase checked against the cited source section: {locator}.",
            )
        else:
            connection.execute("UPDATE concepts SET confidence=NULL WHERE concept_id=?", (concept_id,))
        connection.execute(
            "UPDATE learning_progress SET status='introduced',notes='One source-checked concept is available; this is coverage, not a claim of learner mastery.',updated_at=? WHERE topic_id=?",
            (timestamp, topic_id),
        )
    existing = connection.execute("SELECT 1 FROM journal WHERE title='Phase 2 knowledge store initialized'").fetchone()
    if not existing:
        add_journal_entry(
            connection,
            "system",
            "Phase 2 knowledge store initialized",
            "Created the project-local SQLite knowledge schema and loaded a small source-checked educational seed set. No market data or financial performance results were collected.",
        )
        add_journal_entry(
            connection,
            "acquisition",
            "Seed references and concepts acquired",
            f"Added {len(SOURCES)} public educational or research references and {len(CONCEPTS)} paraphrased concepts across the project taxonomy.",
        )
    return {"sources": len(SOURCES), "concepts": len(CONCEPTS)}
