"""Draw Shopify storefronts from the HTTP Archive crawl of 1 November 2026.

Run with --dry to print bytes that would be billed. Writes stores_all.json with every
Shopify root page (mobile client), rank bucket and top-level domain.
"""
import json
import subprocess
import sys

SQL = """
SELECT page, rank
FROM `httparchive.crawl.pages`
WHERE date = '2026-11-01' AND client = 'mobile' AND is_root_page
  AND EXISTS (SELECT 1 FROM UNNEST(technologies) t WHERE t.technology = 'Shopify')
"""

MAX_BYTES = 400 * 1024 ** 3  # refuse anything above 400 GiB


def main():
    dry = "--dry" in sys.argv
    cmd = ["bq", "query", "--use_legacy_sql=false", "--format=json", "--max_rows=2000000",
           f"--maximum_bytes_billed={MAX_BYTES}"]
    if dry:
        cmd.append("--dry_run")
    r = subprocess.run(cmd + [SQL], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(r.stderr[-800:] or r.stdout[-800:])
    if dry:
        try:
            b = int(json.loads(r.stdout)["statistics"]["totalBytesProcessed"])
            print(f"dry run: {b / 1024 ** 3:.1f} GiB would be scanned")
        except Exception:  # noqa: BLE001
            print(r.stdout.strip()[-600:])
        return
    rows = json.loads(r.stdout)
    for row in rows:
        host = row["page"].split("/")[2]
        row["host"] = host
        row["tld"] = host.rsplit(".", 1)[-1]
        row["rank"] = int(row["rank"])
    json.dump(rows, open("stores_all.json", "w"))
    print(len(rows), "shopify root pages written")


if __name__ == "__main__":
    main()
