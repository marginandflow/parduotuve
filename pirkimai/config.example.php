<?php
// Copy to config.php on the server. Every value is required, except that ai_key may stay empty (then no AI summaries).
return [
    'base_url' => 'https://example.lt',          // no trailing slash
    'mail_from' => 'pranesimai@example.lt',      // must be an address on the site's own domain
    'operator' => 'Vardas Pavardė, kontaktinis el. paštas', // shown in the privacy notice
    'db' => __DIR__ . '/data/pirkimai.sqlite',   // must stay outside public/
    'ai_key' => '',                              // free key from console.groq.com
    'ai_url' => 'https://api.groq.com/openai/v1/chat/completions',
    'ai_model' => 'openai/gpt-oss-120b',
];
