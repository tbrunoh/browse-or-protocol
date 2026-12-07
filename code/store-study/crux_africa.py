"""Mark which Shopify storefronts in the 1 November 2026 crawl the Chrome UX Report places in an
African country (the origin appears in that country's CrUX dataset for October 2026).

Run with --dry first. Writes crux_africa.json: {origin: [country codes]}.
"""
import json
import subprocess
import sys

AFRICA = ("dz ao bj bw bf bi cv cm cf td km cg cd ci dj eg gq er sz et ga gm gh gn gw ke ls lr ly "
          "mg mw ml mr mu ma mz na ne ng rw st sn sc sl so za ss sd tz tg tn ug zm zw").split()
MONTH = int(sys.argv[sys.argv.index("--month") + 1]) if "--month" in sys.argv else 202610
SQL = f"""
WITH s AS (
  SELECT DISTINCT RTRIM(page, '/') AS origin
  FROM `httparchive.crawl.pages`
  WHERE date = '2026-11-01' AND client = 'mobile' AND is_root_page
    AND EXISTS (SELECT 1 FROM UNNEST(technologies) t WHERE t.technology = 'Shopify'))
SELECT c.origin, STRING_AGG(DISTINCT c.country_code) AS cc
FROM `chrome-ux-report.experimental.country` c JOIN s USING (origin)
WHERE c.yyyymm = {MONTH} AND c.country_code IN ({",".join(repr(x) for x in AFRICA)})
GROUP BY c.origin
"""
MAX_BYTES = 400 * 1024 ** 3


def main():
    dry = "--dry" in sys.argv
    cmd = ["bq", "query", "--use_legacy_sql=false", "--format=json", "--max_rows=1000000",
           f"--maximum_bytes_billed={MAX_BYTES}"] + (["--dry_run"] if dry else [])
    r = subprocess.run(cmd + [SQL], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(r.stderr[-800:] or r.stdout[-800:])
    if dry:
        b = int(json.loads(r.stdout)["statistics"]["totalBytesProcessed"])
        print(f"dry run: {b / 1024 ** 3:.1f} GiB would be scanned")
        return
    rows = json.loads(r.stdout)
    json.dump({x["origin"]: x["cc"].split(",") for x in rows}, open("crux_africa.json", "w"))
    print(len(rows), "Shopify origins in African CrUX datasets")


if __name__ == "__main__":
    main()
