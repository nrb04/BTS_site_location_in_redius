python3 - <<'PY'
import duckdb

con = duckdb.connect(
    "database/bangladesh_telecom.duckdb",
    read_only=True
)

df = con.execute("""
    SELECT
        b.OPERATOR,
        b."SITE CODE",
        b.ADDRESS,
        b.DIVISION,
        b.DISTRICT,
        b.THANA,
        b.LATITUDE,
        b.LONGITUDE
    FROM bts_sites b
    JOIN mapping_coverage m USING(record_id)
    WHERE m.matched_levels = 0
    ORDER BY b.OPERATOR, b."SITE CODE"
""").df()

print("\nTotal unmatched BTS:", len(df))
print(df.to_string(index=False))

print("\nOperator-wise summary:")
print(df.groupby("OPERATOR").size())

df.to_excel("unmatched_bts.xlsx", index=False)
df.to_csv("unmatched_bts.csv", index=False)

print("\nExported:")
print("  unmatched_bts.xlsx")
print("  unmatched_bts.csv")

con.close()
PY
