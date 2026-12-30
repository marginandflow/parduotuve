<?php
// Copy to config.php on the server. Every value is required.
return [
    'base_url' => 'https://example.lt',          // no trailing slash
    'mail_from' => 'pranesimai@example.lt',      // must be an address on the site's own domain
    'operator' => 'Vardas Pavardė, kontaktinis el. paštas', // shown in the privacy notice
    'db' => __DIR__ . '/data/pirkimai.sqlite',   // must stay outside public/
];
