<?php
declare(strict_types=1);
require_once __DIR__ . '/lib.php';

const CVP = 'https://viesiejipirkimai.lt/epps/';
const MAX_DOWNLOAD = 30_000_000;

/** Returns the body, or throws. $post is form data, or a string sent as JSON. */
function http(string $url, array|string|null $post = null, array $headers = [], int $timeout = 60): string
{
    $body = '';
    $h = curl_init($url);
    curl_setopt_array($h, [CURLOPT_FOLLOWLOCATION => true, CURLOPT_MAXREDIRS => 5, CURLOPT_TIMEOUT => $timeout,
        CURLOPT_PROTOCOLS => CURLPROTO_HTTP | CURLPROTO_HTTPS, CURLOPT_COOKIEFILE => '',
        CURLOPT_USERAGENT => 'Mozilla/5.0 (compatible; tender-digest)', CURLOPT_HTTPHEADER => $headers,
        CURLOPT_WRITEFUNCTION => function ($h, $chunk) use (&$body) {
            $body .= $chunk;
            return strlen($body) > MAX_DOWNLOAD ? 0 : strlen($chunk);
        }]);
    if ($post !== null) {
        curl_setopt($h, CURLOPT_POSTFIELDS, is_array($post) ? http_build_query($post) : $post);
    }
    $ok = curl_exec($h);
    $code = curl_getinfo($h, CURLINFO_RESPONSE_CODE);
    if (!$ok || $code !== 200) {
        throw new RuntimeException("$url: HTTP $code " . curl_error($h), $code);
    }
    return $body;
}

function html(string $source): DOMXPath
{
    $d = new DOMDocument();
    @$d->loadHTML('<?xml encoding="UTF-8">' . $source);
    return new DOMXPath($d);
}

function squash(string $s): string
{
    return trim(preg_replace('/\s+/u', ' ', $s));
}

/** One page of search results: ['pages' => int, 'rows' => [['id', 'title', 'buyer', 'value', 'deadline', 'url'], ...]]. */
function parse_list(string $source): array
{
    $x = html($source);
    $rows = [];
    foreach ($x->query('//table[@id="T01"]/tbody/tr') as $tr) {
        $td = array_map(fn($n) => squash($n->textContent), iterator_to_array($x->query('td', $tr)));
        $deadline = DateTime::createFromFormat('D M d H:i:s T Y', $td[6] ?? '');
        if (!ctype_digit($td[2] ?? '') || !$deadline || !(is_numeric($v = $td[11] ?? '?') || $v === '')) {
            throw new RuntimeException('CVP IS result table has changed');
        }
        $rows[] = ['id' => $td[2], 'title' => $td[1], 'buyer' => preg_replace('/ \(PV\)$/', '', $td[3]),
            'value' => (float) $v, 'deadline' => $deadline->format('Y-m-d H:i'),
            'url' => CVP . 'cft/prepareViewCfTWS.do?resourceId=' . $td[2]];
    }
    return ['pages' => preg_match('/writePageSelection\("(\d+)"/', $source, $m) ? (int) $m[1] : 1, 'rows' => $rows];
}

/** CPV codes and description from a tender's own page. */
function parse_detail(string $source): array
{
    $x = html($source);
    $field = fn($label) => $x->query("//dt[starts-with(normalize-space(), '$label')]/following-sibling::dd[1]")->item(0);
    $cpv = [];
    foreach ($field('BVPŽ kodai')?->childNodes ?? [] as $n) {
        if (preg_match('/^\d{8}-/', $code = squash($n->textContent))) {
            $cpv[] = $code;
        }
    }
    if (!$cpv) {
        throw new RuntimeException('no CPV codes on the tender page');
    }
    return ['cpv' => implode("\n", $cpv), 'description' => squash($field('Aprašymas')?->textContent ?? '')];
}

/** Returns the number of tenders added. Nothing is closed unless every result page was read. */
function import_tenders(PDO $db, callable $http, int $pauseMs = 1000): int
{
    $search = ['mode' => 'search', 'isFTS' => 'true', 'type' => 'cftFTS', 'isPopup' => 'false',
        'status' => 'cft.status.tender.submission', 'cpvLabels' => implode(',', it_codes())];
    $rows = [];
    for ($p = 1, $pages = 1; $p <= $pages; $p++) {
        $list = parse_list($http(CVP . 'viewCFTSAction.do', $search + ['d-3680175-p' => $p]));
        if (!$list['rows']) {
            throw new RuntimeException("CVP IS result page $p is empty");
        }
        $pages = $list['pages'];
        $rows += array_column($list['rows'], null, 'id');
        usleep($pauseMs * 1000);
    }

    // Buyers mark a cancelled tender in its title while CVP IS still lists it as open.
    $rows = array_map(fn($r) => $r + ['closed' => (int) (preg_match('/NUTRAUK(T|IA)/iu', $r['title']) === 1)], $rows);
    $known = array_flip($db->query('SELECT id FROM tenders')->fetchAll(PDO::FETCH_COLUMN));

    // In one step, so visitors and an interrupted run never see open tenders as closed.
    $db->beginTransaction();
    $db->exec('UPDATE tenders SET closed = 1');
    $update = $db->prepare('UPDATE tenders SET title = :title, buyer = :buyer, value = :value, deadline = :deadline,
        url = :url, closed = :closed WHERE id = :id');
    foreach (array_intersect_key($rows, $known) as $row) {
        $update->execute($row);
    }
    $db->commit();

    // CVP IS lists the newest first; add the oldest first, so the newest get the highest seq.
    $added = 0;
    foreach (array_reverse(array_diff_key($rows, $known), true) as $id => $row) {
        try {
            $detail = parse_detail($http($row['url']));
        } catch (RuntimeException $e) {
            error_log("pirkimai: tender $id left for the next run: {$e->getMessage()}");
            continue;
        }
        save_tender($db, $row + $detail);
        $added++;
        usleep($pauseMs * 1000);
    }
    return $added;
}
