# Phase 3 provider review

Review performed 2026-12-03. This review checked provider documentation and page accessibility; it did not download market data. Policies can change and should be rechecked before use.

| Provider | Verified access and terms | Data notes | Decision |
|---|---|---|---|
| Yahoo Finance | Historical pages were viewable. Yahoo Help says historical CSV download requires Finance Gold. Yahoo Terms prohibit automated collection without express permission. | Yahoo describes `Close` as split adjusted and `Adj Close` as adjusted for splits and distributions; retrospective adjustments can alter prior values. The view page does not establish a storage or redistribution license. | Not selected for automated ingestion. No paid access or scraping. |
| Stooq | Historical and terms pages returned a JavaScript browser verification page. Scripted access and current official terms could not be verified. | No data-quality conclusion was made without accessing an authoritative export or methodology. | Not selected; no bypass or automated request. |
| FRED | Official observations API documentation is accessible and requires a registered API key. | FRED API terms prohibit storing/caching/archiving or database incorporation and prohibit API use for software or ML development. That conflicts with this persistent data/ML research platform. | Not selected; no key requested and no API call made. |

Consequently, Phase 3 implements a provider-neutral importer for a locally supplied CSV only after the operator records a permitted or authorized rights status. The importer records the stated provider, URL or local-source description, retrieval timestamp, raw SHA-256, adjustment basis, currency, venue description, and volume basis. It does not make a rights determination for the operator. No market data was acquired and no financial result is reported.

## Primary references

- [Yahoo Finance historical data page](https://finance.yahoo.com/quote/SPY/history/)
- [Yahoo Help: download historical data](https://help.yahoo.com/kb/SLN2311.html)
- [Yahoo Terms of Service](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)
- [Yahoo Help: adjusted close](https://help.yahoo.com/kb/SLN28256.html)
- [Stooq historical data access check](https://stooq.com/q/d/?s=spy.us)
- [Stooq terms access check](https://stooq.com/t/?i=11)
- [FRED observations API documentation](https://fred.stlouisfed.org/docs/api/fred/series_observations.html)
- [FRED API Terms of Use](https://fred.stlouisfed.org/docs/api/terms_of_use.html)

Stooq references document the pages inspected and the access result only; they do not support a conclusion about its license.
