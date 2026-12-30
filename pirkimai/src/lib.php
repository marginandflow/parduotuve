<?php
declare(strict_types=1);
date_default_timezone_set('Europe/Vilnius');

// shortcut: one global cap instead of per-visitor limits, add those if real sign-ups ever hit it
const MAX_SIGNUPS_PER_DAY = 100;

function db_open(string $path): PDO
{
    if ($path !== ':memory:' && !is_dir(dirname($path))) {
        mkdir(dirname($path), 0700, true);
    }
    $db = new PDO('sqlite:' . $path, null, null, [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
        PDO::ATTR_TIMEOUT => 10,
    ]);
    $db->exec('CREATE TABLE IF NOT EXISTS tenders (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE, title TEXT NOT NULL, buyer TEXT NOT NULL,
        cpv TEXT NOT NULL, value REAL, deadline TEXT NOT NULL, url TEXT NOT NULL,
        description TEXT NOT NULL, is_it INTEGER NOT NULL, closed INTEGER NOT NULL, summary TEXT)');
    $db->exec('CREATE TABLE IF NOT EXISTS subscribers (
        email TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, requested_at INTEGER NOT NULL,
        confirmed_at INTEGER, last_seq INTEGER NOT NULL DEFAULT 0)');
    return $db;
}

/** BVPŽ (CPV) codes counted as IT: software, IT services, computers, networks, computer repair. */
function it_codes(): array
{
    static $codes;
    return $codes ??= file(__DIR__ . '/it-cpv.txt', FILE_IGNORE_NEW_LINES);
}

/** $cpv has one code per line, such as "72000000-IT paslaugos". Only the first, main one counts:
 *  lab reagents and trucks often list some software further down. */
function is_it(string $cpv): bool
{
    return in_array(substr($cpv, 0, 8), it_codes(), true);
}

/** Deadline is "YYYY-MM-DD HH:MM", Vilnius time. Non-IT tenders are kept too, so their pages are read only once. */
function save_tender(PDO $db, array $t): void
{
    $db->prepare('INSERT INTO tenders (id, title, buyer, cpv, value, deadline, url, description, is_it, closed)
        VALUES (:id, :title, :buyer, :cpv, :value, :deadline, :url, :description, :is_it, :closed)')
        ->execute($t + ['is_it' => (int) is_it($t['cpv'])]);
}

function open_tenders(PDO $db, string $now, int $afterSeq = 0): array
{
    $q = $db->prepare('SELECT * FROM tenders WHERE is_it = 1 AND closed = 0 AND deadline > ? AND seq > ? ORDER BY deadline');
    $q->execute([$now, $afterSeq]);
    return $q->fetchAll();
}

/** Returns the token to mail, or null when nothing should be sent (the page shows the same text either way). */
function sign_up(PDO $db, string $email, int $now): ?string
{
    $q = $db->prepare('SELECT * FROM subscribers WHERE email = ?');
    $q->execute([$email]);
    $old = $q->fetch();
    if ($old && ($old['confirmed_at'] || $old['requested_at'] > $now - 3600)) {
        return null;
    }
    $q = $db->prepare('SELECT COUNT(*) FROM subscribers WHERE requested_at > ?');
    $q->execute([$now - 86400]);
    if ((int) $q->fetchColumn() >= MAX_SIGNUPS_PER_DAY) {
        error_log('pirkimai: daily sign-up cap reached');
        return null;
    }
    $token = bin2hex(random_bytes(24));
    $db->prepare('INSERT INTO subscribers (email, token, requested_at) VALUES (?, ?, ?)
        ON CONFLICT(email) DO UPDATE SET token = excluded.token, requested_at = excluded.requested_at')
        ->execute([$email, $token, $now]);
    return $token;
}

function confirm(PDO $db, string $token, int $now): bool
{
    $q = $db->prepare('UPDATE subscribers SET confirmed_at = COALESCE(confirmed_at, :now),
        last_seq = CASE WHEN confirmed_at IS NULL THEN (SELECT COALESCE(MAX(seq), 0) FROM tenders) ELSE last_seq END
        WHERE token = :token');
    $q->execute(['now' => $now, 'token' => $token]);
    return $q->rowCount() === 1;
}

function unsubscribe(PDO $db, string $token): void
{
    $db->prepare('DELETE FROM subscribers WHERE token = ?')->execute([$token]);
}

function money(?float $v): string
{
    return $v ? number_format($v, 0, ',', ' ') . ' €' : 'nenurodyta';
}

/** The AI summary if there is one, else the buyer's own description unless it only repeats the title. */
function about(array $t): string
{
    if ($t['summary']) {
        return 'DI santrauka: ' . $t['summary'];
    }
    return $t['description'] === $t['title'] ? '' : $t['description'];
}

function digest_text(array $tenders, string $unsubscribeUrl): string
{
    $out = "Nauji IT viešieji pirkimai\n\n";
    foreach ($tenders as $t) {
        $out .= "{$t['title']}\nPirkėjas: {$t['buyer']}\nVertė: " . money($t['value'])
            . "\nPasiūlymai iki: {$t['deadline']}\n" . (($about = about($t)) ? "$about\n" : '') . "{$t['url']}\n\n";
    }
    return $out . "Šaltinis: CVP IS. Prieš teikdami pasiūlymą patikrinkite terminą pirkimo puslapyje.\n"
        . "Atsisakyti laiškų: $unsubscribeUrl\n";
}

/** $send(email, subject, body, unsubscribeUrl): bool. A failed letter is retried on the next run. */
function send_digests(PDO $db, string $baseUrl, string $now, callable $send): int
{
    $sent = 0;
    $max = (int) $db->query('SELECT COALESCE(MAX(seq), 0) FROM tenders')->fetchColumn();
    foreach ($db->query('SELECT * FROM subscribers WHERE confirmed_at IS NOT NULL')->fetchAll() as $s) {
        $new = open_tenders($db, $now, (int) $s['last_seq']);
        if (!$new) {
            continue;
        }
        $url = "$baseUrl/?p=atsisakyti&t={$s['token']}";
        if ($send($s['email'], 'Nauji IT pirkimai: ' . count($new), digest_text($new, $url), $url)) {
            $db->prepare('UPDATE subscribers SET last_seq = ? WHERE email = ?')->execute([$max, $s['email']]);
            $sent++;
        }
    }
    return $sent;
}

function send_mail(string $from, string $to, string $subject, string $body, ?string $unsubscribeUrl = null): bool
{
    $headers = ['From' => $from, 'MIME-Version' => '1.0', 'Content-Type' => 'text/plain; charset=UTF-8',
        'Content-Transfer-Encoding' => 'base64'];
    if ($unsubscribeUrl) {
        $headers['List-Unsubscribe'] = "<$unsubscribeUrl>";
        $headers['List-Unsubscribe-Post'] = 'List-Unsubscribe=One-Click';
    }
    return mail($to, mb_encode_mimeheader($subject, 'UTF-8'), chunk_split(base64_encode($body)), $headers);
}
