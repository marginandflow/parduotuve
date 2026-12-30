<?php
// Cron, once a day: mails each confirmed subscriber the tenders added since their last letter.
require __DIR__ . '/../src/lib.php';
$c = require __DIR__ . '/../config.php';
$db = db_open($c['db']);
// Unconfirmed addresses are not kept longer than a week.
$db->prepare('DELETE FROM subscribers WHERE confirmed_at IS NULL AND requested_at < ?')->execute([time() - 7 * 86400]);
$n = send_digests($db, $c['base_url'], date('Y-m-d H:i'),
    fn($to, $subject, $body, $url) => send_mail($c['mail_from'], $to, $subject, $body, $url));
echo "sent $n\n";
