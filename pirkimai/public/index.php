<?php
declare(strict_types=1);
require __DIR__ . '/../src/lib.php';
mb_internal_encoding('UTF-8');
$c = require __DIR__ . '/../config.php';
$db = db_open($c['db']);
header("Content-Security-Policy: default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
header('Referrer-Policy: no-referrer');

$h = fn($s) => htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8');
$page = is_string($_GET['p'] ?? null) ? $_GET['p'] : '';
$token = is_string($_GET['t'] ?? null) ? $_GET['t'] : '';
$post = $_SERVER['REQUEST_METHOD'] === 'POST';
$msg = '';

if ($page === 'registruotis' && $post) {
    $email = is_string($_POST['email'] ?? null) ? strtolower(trim($_POST['email'])) : '';
    if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
        http_response_code(400);
        $msg = 'Patikrinkite el. pašto adresą ir bandykite dar kartą.';
    } else {
        $new = sign_up($db, $email, time());
        if ($new && !send_mail($c['mail_from'], $email, 'Patvirtinkite registraciją',
            "Kad gautumėte naujus IT viešuosius pirkimus, patvirtinkite adresą:\n{$c['base_url']}/?p=patvirtinti&t=$new\n\nJei nesiregistravote, šį laišką ignoruokite.\n")) {
            error_log('pirkimai: confirmation mail failed');
        }
        $msg = 'Jei adresas dar neregistruotas, netrukus gausite laišką su patvirtinimo nuoroda.';
    }
} elseif ($page === 'patvirtinti' && $post) {
    $msg = confirm($db, $token, time()) ? 'Patvirtinta. Laišką gausite, kai atsiras naujų pirkimų.'
        : 'Nuoroda nebegalioja. Užsiregistruokite iš naujo.';
} elseif ($page === 'atsisakyti' && $post) {
    unsubscribe($db, $token);
    $msg = 'Laiškų nebesiųsime, jūsų adresas ištrintas.';
}
// Links in letters open a page with a button, because mail scanners follow links on their own.
$ask = !$post ? (['patvirtinti' => 'Patvirtinti registraciją', 'atsisakyti' => 'Nebegauti laiškų'][$page] ?? null) : null;
?>
<!doctype html>
<html lang="lt">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>IT viešieji pirkimai</title>
<meta name="description" content="Nauji IT viešieji pirkimai Lietuvoje viename sąraše ir jūsų el. pašte.">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header><a href="./">IT viešieji pirkimai</a></header>
<main>
<?php if ($msg): ?>
<p class="msg" role="status"><?= $h($msg) ?></p>
<?php endif; if ($ask): ?>
<h1><?= $h($ask) ?>?</h1>
<form method="post" action="?p=<?= $h($page) ?>&amp;t=<?= $h(rawurlencode($token)) ?>"><button><?= $h($ask) ?></button></form>
<?php elseif ($page === 'privatumas'): ?>
<h1>Privatumas</h1>
<p>Duomenis tvarko: <?= $h($c['operator']) ?>.</p>
<p>Saugome tik jūsų el. pašto adresą ir registracijos laiką, kad jūsų sutikimu siųstume pranešimus apie pirkimus. Nepatvirtintus adresus ištriname per savaitę, patvirtintus – kai atsisakote laiškų. Slapukų nenaudojame, reklamai adresų neperduodame.</p>
<p>Galite paprašyti savo duomenų kopijos, juos ištaisyti ar ištrinti, taip pat pateikti skundą Valstybinei duomenų apsaugos inspekcijai.</p>
<?php else: $list = open_tenders($db, date('Y-m-d H:i')); ?>
<h1>Nauji IT pirkimai jūsų el. pašte</h1>
<p>Kasdien atrenkame IT viešuosius pirkimus Lietuvoje. Laišką siunčiame tik tada, kai yra naujų. Nemokamai.</p>
<form method="post" action="?p=registruotis" class="signup">
<label for="email">El. paštas</label>
<input id="email" name="email" type="email" required autocomplete="email">
<button>Gauti pranešimus</button>
<small>Registruodamiesi sutinkate gauti pranešimus. <a href="?p=privatumas">Privatumas</a></small>
</form>
<h2>Dabar vykstantys pirkimai (<?= count($list) ?>)</h2>
<?php if (!$list): ?><p>Šiuo metu sąrašas tuščias.</p><?php endif; ?>
<ul>
<?php foreach ($list as $t): ?>
<li><a href="<?= $h($t['url']) ?>" rel="noopener"><?= $h($t['title']) ?></a>
<?php if ($t['summary']): ?><p><?= $h($t['summary']) ?></p><?php endif; ?>
<dl><dt>Pirkėjas</dt><dd><?= $h($t['buyer']) ?></dd><dt>Vertė</dt><dd><?= $h(money($t['value'])) ?></dd><dt>Pasiūlymai iki</dt><dd><?= $h($t['deadline']) ?></dd></dl></li>
<?php endforeach; ?>
</ul>
<?php endif; ?>
</main>
<footer>Duomenų šaltinis: <a href="https://viesiejipirkimai.lt">CVP IS</a>. Tai nėra oficiali valstybės svetainė. <a href="?p=privatumas">Privatumas</a></footer>
</body>
</html>
