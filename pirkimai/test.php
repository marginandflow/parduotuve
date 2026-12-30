<?php
// php test.php
require __DIR__ . '/src/lib.php';
function check(bool $ok, string $what): void { if (!$ok) { fwrite(STDERR, "FAIL $what\n"); exit(1); } }
$t = fn($id, $deadline) => ['id' => $id, 'title' => "Pirkimas $id", 'buyer' => 'Testas', 'cpv' => '72000000',
    'value' => 1000.0, 'deadline' => $deadline, 'url' => "https://example.test/$id"];
$db = db_open(':memory:');
$now = '2027-01-01 10:00';

check(is_it(['33183100-Implantai', '72000000-IT']), 'one IT code is enough');
check(!is_it(['33183100-Implantai', '30192000-Biuro reikmenys']), 'office supplies are not IT');

save_tender($db, $t('old', '2027-02-01 10:00'));
$token = sign_up($db, 'a@example.test', 1000);
check($token !== null && sign_up($db, 'a@example.test', 1001) === null, 'no second letter within an hour');
$sent = [];
$ok = function ($to, $s, $body) use (&$sent) { $sent[] = $body; return true; };
save_tender($db, $t('pre', '2027-02-01 10:00'));
check(send_digests($db, 'https://x', $now, $ok) === 0, 'unconfirmed gets nothing');
check(confirm($db, $token, 2000) && !confirm($db, 'wrong', 2000), 'confirm by token');
check(send_digests($db, 'https://x', $now, $ok) === 0, 'only tenders added after confirming');
save_tender($db, $t('new', '2027-02-01 10:00'));
save_tender($db, $t('closed', '2026-12-01 10:00'));
check(send_digests($db, 'https://x', $now, fn() => false) === 0, 'failed send');
check(send_digests($db, 'https://x', $now, $ok) === 1, 'failed letter is retried');
check(str_contains($sent[0], 'Pirkimas new') && !str_contains($sent[0], 'closed') && !str_contains($sent[0], 'Pirkimas old'), 'digest content');
confirm($db, $token, 3000);
save_tender($db, $t('new', '2027-03-01 10:00'));
check(send_digests($db, 'https://x', $now, $ok) === 0, 'updated tender is not mailed again');
unsubscribe($db, $token);
check((int) $db->query('SELECT COUNT(*) FROM subscribers')->fetchColumn() === 0, 'unsubscribe deletes the address');
for ($i = 0; $i < MAX_SIGNUPS_PER_DAY; $i++) { sign_up($db, "u$i@example.test", 5000); }
check(sign_up($db, 'late@example.test', 5001) === null, 'daily cap');
echo "ok\n";
