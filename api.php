<?php
// Puente entre el panel web y el motor Python (127.0.0.1:5055).
header('Content-Type: application/json; charset=utf-8');

$allowed = ['status' => 'GET', 'config' => 'POST', 'login' => 'POST', 'login2fa' => 'POST',
            'logout' => 'POST', 'start' => 'POST', 'stop' => 'POST', 'backtest' => 'POST', 'estudio' => 'POST'];
$action = $_GET['action'] ?? '';
if (!isset($allowed[$action])) {
    http_response_code(400);
    echo json_encode(['ok' => false, 'error' => 'Accion no valida']);
    exit;
}

$tokenFile = __DIR__ . '/data/token.txt';
if (!is_file($tokenFile)) {
    echo json_encode(['ok' => false, 'motor' => false,
        'error' => 'El motor del bot no esta encendido. Ejecuta iniciar_bot.bat']);
    exit;
}
$token = trim(file_get_contents($tokenFile));
$method = $allowed[$action];
$body = $method === 'POST' ? file_get_contents('php://input') : null;

$ch = curl_init("http://127.0.0.1:5055/$action");
curl_setopt_array($ch, [
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_CUSTOMREQUEST => $method,
    CURLOPT_HTTPHEADER => ['Content-Type: application/json', "X-Bot-Token: $token"],
    CURLOPT_CONNECTTIMEOUT => 3,
    CURLOPT_TIMEOUT => 60,
]);
if ($body !== null) curl_setopt($ch, CURLOPT_POSTFIELDS, $body ?: '{}');
$out = curl_exec($ch);
if ($out === false) {
    echo json_encode(['ok' => false, 'motor' => false,
        'error' => 'El motor del bot no responde. Ejecuta iniciar_bot.bat']);
    exit;
}
http_response_code(curl_getinfo($ch, CURLINFO_HTTP_CODE));
echo $out;
