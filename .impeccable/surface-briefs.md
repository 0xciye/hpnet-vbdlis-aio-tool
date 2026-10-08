# Surface briefs

Development-only. Never copy into templates, static assets or the desktop app.

## Public website (`server/templates/public`, `server/static/site.css`)

Mode: Persuade. Audience: commune land-records staff and their managers deciding whether to buy a key. Action: download the installer or contact the seller from `/pricing#contact`. Proof: the real tool list, the real workflow (preview before export), the live price list and release history. No invented claims.

## Admin panel (`server/templates/*.html`, `server/static/admin.css`)

Mode: Operate. Task: issue and manage license keys, edit prices, publish releases, set public support channels. Daily, by one administrator, on desktop, sometimes on a phone.

## Launcher and Python tools (`src/launcher_ui`, shared by `src/tools/*` windows)

Mode: Operate. Task: pick a tool, run its guided steps, read previews and logs. All day, Windows office PC, daytime light.

## Direction contract

THESIS: The category standard played straight: a calm, light SaaS product whose screens look like the software working, not like marketing art. It refuses the current blue-gradient badges, eyebrow labels above every heading, glass headers and soft-shadowed card grids.

OWN-WORLD: White ground, cool-neutral second layer (#f6f7f9) for rails and table heads, ink #0f1115 for text and primary buttons, one blue accent #1f5eff reserved for links, selection and focus. Status colours green/amber/red only where they mean something. 1px #e7e9ee hairlines, 8px control radius, 12px window radius. Be Vietnam Pro, self-hosted, tabular figures for data.

STORY: A visitor sees the actual TBXN check screen with real-looking rows, understands "it checks before it creates", picks a plan or downloads. An admin finds a key, sees its status and device at a glance, acts from one row menu.

FIRST VIEWPORT: Website: slim top bar (H mark, nav, black Tải xuống button); centred headline (existing copy) with lead and two buttons; below it a large product window showing step 5 of the TBXN builder with a status table, cropped by the fold. Admin: light rail left, page title with + Tạo license on the right, a joined four-to-six cell metric strip, filter row, bordered table.

FORM: Canon (category standard), chosen by the user over three domain directions; quality bar Stripe and Notion. Seed key: none (concept-seed not run; user took the standing exit).

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
