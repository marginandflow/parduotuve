<?php
// Cron, once a day before digest.php: reads open IT tenders from CVP IS, then summarises new ones.
require __DIR__ . '/../src/summary.php';
$c = require __DIR__ . '/../config.php';
$db = db_open($c['db']);
echo 'added ', import_tenders($db, http(...)), "\n";
if ($c['ai_key'] !== '') {
    echo 'summarised ', summarise($db, $c, date('Y-m-d H:i'), http(...)), "\n";
}
