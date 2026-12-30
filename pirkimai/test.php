<?php
// php test.php
require __DIR__ . '/src/summary.php';
function check(bool $ok, string $what): void { if (!$ok) { fwrite(STDERR, "FAIL $what\n"); exit(1); } }
$t = fn($id, $deadline) => ['id' => $id, 'title' => "Pirkimas $id", 'buyer' => 'Testas', 'cpv' => '72000000',
    'value' => 1000.0, 'deadline' => $deadline, 'url' => "https://example.test/$id",
    'description' => 'Aprašymas', 'closed' => 0];
$db = db_open(':memory:');
$now = '2027-01-01 10:00';

check(is_it("72000000-IT\n33183100-Implantai"), 'main code is IT');
check(!is_it("33696500-Reagentai\n48180000-Programos"), 'software listed after reagents is not IT');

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
$db->exec("UPDATE tenders SET deadline = '2027-03-01 10:00' WHERE id = 'new'");
check(send_digests($db, 'https://x', $now, $ok) === 0, 'updated tender is not mailed again');
unsubscribe($db, $token);
check((int) $db->query('SELECT COUNT(*) FROM subscribers')->fetchColumn() === 0, 'unsubscribe deletes the address');
for ($i = 0; $i < MAX_SIGNUPS_PER_DAY; $i++) { sign_up($db, "u$i@example.test", 5000); }
check(sign_up($db, 'late@example.test', 5001) === null, 'daily cap');

// Import. The fixtures repeat the structure of real CVP IS pages.
$row = fn($id, $title, $value = '250000.0') => "<tr><td>1</td><td><a href='#'>$title</a></td><td> $id </td><td>Įstaiga (PV)</td><td></td>
    <td>Wed Dec 30 19:53:49 EET 2026</td><td>Fri Jan 15 14:00:00 EET 2027</td><td></td><td></td><td></td><td></td><td>$value</td><td>1</td></tr>";
$page = fn($pages, ...$rows) => "writePageSelection(\"$pages\", <table id='T01'><tbody>" . implode('', $rows) . '</tbody></table>';
$detail = fn($cpv) => "<dl><dt>BVPŽ kodai:</dt> <dd> $cpv<br/> 48000000-Programos<br/></dd><dt>Aprašymas:</dt><dd>Kas perkama</dd></dl>";
$list = parse_list($page(17, $row(5, 'Sistemos „X“ priežiūra', '2.5E7')));
check($list['pages'] === 17 && $list['rows'][0]['value'] === 2.5E7 && $list['rows'][0]['deadline'] === '2027-01-15 14:00'
    && $list['rows'][0]['buyer'] === 'Įstaiga' && $list['rows'][0]['title'] === 'Sistemos „X“ priežiūra', 'list row');
check(parse_list($page(1, $row(5, 'X', '')))['rows'][0]['value'] === 0.0, 'empty value means not stated');

$db = db_open(':memory:');
$pages = [1 => $page(2, $row(1, 'Svetainė'), $row(2, 'Reagentai')), 2 => $page(2, $row(3, 'Serveriai (NUTRAUKTAS)'), $row(4, 'Neveikia'))];
$reads = [];
$site = function ($url, $post = null) use (&$pages, &$reads, $detail) {
    if ($post) { return $pages[$post['d-3680175-p']]; }
    $reads[] = $id = explode('=', $url)[1];
    if ($id === '4') { throw new RuntimeException('down'); }
    return $detail($id === '2' ? '33696500-Reagentai' : '72000000-IT');
};
$titles = fn() => array_column(open_tenders($db, $now), 'title');
check(import_tenders($db, $site, 0) === 3 && $titles() === ['Svetainė'], 'only open IT tenders are listed');
$reads = [];
$pages = [1 => $page(1, $row(1, 'Nauja svetainė'))];
check(import_tenders($db, $site, 0) === 0 && $reads === [] && $titles() === ['Nauja svetainė'], 'known tender is updated without reading its page');
$pages = [1 => $page(1)];
try { import_tenders($db, $site, 0); check(false, 'empty result must throw'); } catch (RuntimeException) {}
check($titles() === ['Nauja svetainė'], 'failed import closes nothing');
$pages = [1 => $page(1, $row(3, 'Serveriai'))];
import_tenders($db, $site, 0);
check($titles() === ['Serveriai'], 'a tender gone from CVP IS is closed');

// Documents and summaries.
$zip = function (array $files) {
    $f = tempnam(sys_get_temp_dir(), 'test');
    $z = new ZipArchive(); $z->open($f, ZipArchive::OVERWRITE);
    foreach ($files as $name => $body) { $z->addFromString($name, $body); }
    $z->close(); $bytes = file_get_contents($f); unlink($f);
    return $bytes;
};
$docx = fn($text) => $zip(['word/document.xml' => "<w:p><w:t>$text</w:t></w:p><w:p><w:t>PHP &amp; SQL</w:t></w:p>"]);
check(doc_kind('PD/2 priedas. Techninė specifikacija.docx') === 'spec' && doc_kind('1_TS_GPU.docx') === 'spec'
    && doc_kind('4_kvalifikacija.docx') === 'req' && doc_kind('Sutarties Specialiosios sąlygos.docx') === null
    && doc_kind('Pasiūlymo forma TS.docx') === null && doc_kind('Informacinės sistemos techninė specifikacija.docx') === 'spec'
    && doc_kind('Techninė specifikacija.pdf') === null, 'document kinds');
$aiAnswer = str_repeat('Reikia sukurti svetainę. ', 4);
$aiAsked = null;
$web = function ($url, $post = null) use (&$aiAnswer, &$aiAsked, $zip, $docx) {
    if (is_string($post)) {
        $aiAsked = json_decode($post, true)['messages'][1]['content'];
        if ($aiAnswer === null) { throw new RuntimeException('429'); }
        return json_encode(['choices' => [['finish_reason' => 'stop', 'message' => ['content' => $aiAnswer]]]]);
    }
    return str_contains($url, 'listContractDocuments')
        ? "<a onclick=\"downloadDocForAnonymous('7')\">PD.zip</a>"
        : $zip(['PD/TS.docx' => $docx('Svetainė'), 'PD/kvalifikacija.docx' => $docx('PAŠALINIMAS KVALIFIKACIJOS REIKALAVIMAI')]);
};
$c = ['ai_model' => 'm', 'ai_url' => 'https://ai.test', 'ai_key' => 'k'];
$good = $aiAnswer;
$aiAnswer = null;
check(summarise($db, $c, $now, $web, 0) === 0 && open_tenders($db, $now)[0]['summary'] === null, 'AI outage is retried later');
$aiAnswer = $good;
check(summarise($db, $c, $now, $web, 0) === 1 && about(open_tenders($db, $now)[0]) === 'DI santrauka: ' . trim($good), 'summary saved and labelled');
check(str_contains($aiAsked, 'Svetainė PHP & SQL') && !str_contains($aiAsked, 'PAŠALINIMAS'), 'AI reads the specification and qualification');
$db->exec('UPDATE tenders SET summary = NULL');
$aiAnswer = 'Ne';
check(summarise($db, $c, $now, $web, 0) === 0 && about(open_tenders($db, $now)[0]) === 'Kas perkama', 'unusable answer falls back to the description');
echo "ok\n";
