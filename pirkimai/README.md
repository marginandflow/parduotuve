# IT viešųjų pirkimų pranešimai

A public list of open Lithuanian IT tenders and a daily email with new ones. PHP and SQLite, runs on the existing Hostinger plan.

- `public/` is the only folder the web server may serve.
- `bin/digest.php`: daily cron job that sends the letters.
- `php test.php` runs the checks.
- Setup: copy `config.example.php` to `config.php` and fill it in.

Not built yet: the import from CVP IS (`save_tender()` is its entry point) and AI summaries (`tenders.summary`).
