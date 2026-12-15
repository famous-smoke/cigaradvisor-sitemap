# cigaradvisor-sitemap

The sitemap files for **www.famous-smoke.com/cigaradvisor** and **/cigars-for-beginners**, published
with GitHub Pages so Fastly can serve them on www. Webflow can't: its own sitemap lists webflow.io
paths without the `/cigaradvisor` prefix, and its custom sitemap only works on a domain connected to
Webflow. Public on purpose: a sitemap is public by design, and nothing else lives here.

| File | Public URL (served by Fastly) | Source |
|---|---|---|
| `cigaradvisor/sitemap.xml` | https://www.famous-smoke.com/cigaradvisor/sitemap.xml | `scripts/build_sitemap.py`, rebuilt daily from the live Webflow CMS (see Daily rebuild below) |
| `cigaradvisor/sitemap_index.xml` | https://www.famous-smoke.com/cigaradvisor/sitemap_index.xml | static, one entry; robots.txt already lists this URL |
| `cigars-for-beginners/sitemap.xml` | https://www.famous-smoke.com/cigars-for-beginners/sitemap.xml | static: the guide home and its 5 chapters |
| `cigars-for-beginners/sitemap_index.xml` | https://www.famous-smoke.com/cigars-for-beginners/sitemap_index.xml | static, one entry; robots.txt already lists this URL |

GitHub Pages copy: `https://famous-smoke.github.io/cigaradvisor-sitemap/<file>`. Fastly routes the four
public paths here (LSD-5670 section 1a) and caches them for 1 hour.

## Updating

Push to `main`. GitHub Pages republishes in a minute or two, and www shows the change within an hour.
No Fastly change or purge is needed. Every `<loc>` must be a www.famous-smoke.com URL that returns 200.

### Daily rebuild (LSD-6534)

`.github/workflows/sitemap.yml` runs `scripts/build_sitemap.py --check` every day at 09:17 UTC, and
on demand from the Actions tab (Run workflow). The script lists the live items in the 9 category
collections and the authors collection through the Webflow API, adds the 16 fixed pages, and
rewrites `cigaradvisor/sitemap.xml`. The workflow commits only when the file changed.

- **Secret:** `WEBFLOW_API_TOKEN`, a Webflow site token with CMS read access only.
- **`<lastmod>`** is each article's `last-updated` when set, else its `published-date` (LSD-6638), not
  Webflow's last-published time.
- **It refuses to write** when a new URL isn't 200 on cigaradvisor-origin.famous-smoke.com (the
  origin Fastly serves www from; cigar-advisor.webflow.io is only the staging preview), when a collection
  comes back empty, or when the URL count falls by more than 5%. The run then fails and GitHub
  emails the workflow's failure contact.
- **New fixed pages** (not CMS items) go in `SITE_PAGES` in the script.
- The Cigars for Beginners files and both index files are static; the workflow doesn't touch them.

To run it locally: `WEBFLOW_API_TOKEN=... python3 scripts/build_sitemap.py --check` (Python 3.9+,
standard library only).

## Tickets

- [LSD-6533](https://famous-smoke.atlassian.net/browse/LSD-6533) this repository and the four files (pre go-live)
- [LSD-5670](https://famous-smoke.atlassian.net/browse/LSD-5670) Fastly routing (section 1a)
- [LSD-6534](https://famous-smoke.atlassian.net/browse/LSD-6534) daily rebuild from the Webflow CMS with GitHub Actions (post go-live)

Cigars for Beginners URLs and lastmod dates match the sitemap AEM served on 2026-12-02; all 6 return 200
on cigar-advisor.webflow.io with a matching canonical.
