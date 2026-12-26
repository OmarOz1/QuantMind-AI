# Note added in Phase 8

The correlation table in this report renders incorrectly in Markdown: pair names
such as "Treasury Bills | Treasury Notes" contain a pipe character, which splits
the column. The report generator was fixed before run `03b1140c` (pairs now print
as "A vs B"). This archived report is left unchanged to preserve the audit trail;
the values in `experiment.json` are unaffected.
