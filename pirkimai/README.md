# IT viešųjų pirkimų pranešimai

A public list of open Lithuanian IT tenders and a daily email with new ones. PHP and SQLite, runs on the existing Hostinger plan.

- `public/` is the only folder the web server may serve.
- `bin/import.php`: daily cron job that reads open IT tenders from CVP IS and, when `ai_key` is set, summarises new ones from their technical specification. The first run takes about 10 minutes, plus about a minute for each summary (25 a day at most).
- `bin/digest.php`: daily cron job that sends the letters. Run it after the import.
- `src/it-cpv.txt`: the CPV codes counted as IT. CVP IS search matches exact codes only, so every code is listed.
- `php test.php` runs the checks.
- Setup: copy `config.example.php` to `config.php` and fill it in. Needs the PHP extensions curl, dom, pdo_sqlite and zip.
