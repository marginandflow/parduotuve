<?php
declare(strict_types=1);
date_default_timezone_set('Europe/Vilnius');

// BVPŽ (CPV) prefixes counted as IT: software, IT services, computers, networks, computer repair.
const IT_CPV = ['48', '72', '302', '324', '5031', '5032'];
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
        cpv TEXT NOT NULL, value REAL, deadline TEXT NOT NULL, url TEXT NOT NULL, summary TEXT)');
    $db->exec('CREATE TABLE IF NOT EXISTS subscribers (
        email TEXT PRIMARY KEY, token TEXT NOT NULL UNIQUE, requested_at INTEGER NOT NULL,
        confirmed_at INTEGER, last_seq INTEGER NOT NULL DEFAULT 0)');
    return $db;
}

/** $cpv is a list of codes such as "72000000-Informacinių technologijų paslaugos". */
function is_it(array $cpv): bool
{
    foreach ($cpv as $code) {
        foreach (IT_CPV as $prefix) {
            if (str_starts_with(trim($code), $prefix)) {
                return true;
            }
        }
    }
    return false;
}

/** Deadline is "YYYY-MM-DD HH:MM", Vilnius time. A changed tender keeps its seq, so it is not mailed twice. */
function save_tender(PDO $db, array $t): void
{
    $db->prepare('INSERT INTO tenders (id, title, buyer, cpv, value, deadline, url)
        VALUES (:id, :title, :buyer, :cpv, :value, :deadline, :url)
        ON CONFLICT(id) DO UPDATE SET title = excluded.title, buyer = excluded.buyer, cpv = excluded.cpv,
        value = excluded.value, deadline = excluded.deadline, url = excluded.url')->execute($t);
}

function open_tenders(PDO $db, string $now, int $afterSeq = 0): array
{
    $q = $db->prepare('SELECT * FROM tenders WHERE deadline > ? AND seq > ? ORDER BY deadline');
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

function digest_text(array $tenders, string $unsubscribeUrl): string
{
    $out = "Nauji IT viešieji pirkimai\n\n";
    foreach ($tenders as $t) {
        $out .= "{$t['title']}\nPirkėjas: {$t['buyer']}\nVertė: " . money($t['value'])
            . "\nPasiūlymai iki: {$t['deadline']}\n" . ($t['summary'] ? $t['summary'] . "\n" : '') . "{$t['url']}\n\n";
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
