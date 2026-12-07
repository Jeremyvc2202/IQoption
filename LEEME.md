# Trading Bot · IQ Option (solo DEMO)

## Uso
1. Enciende Laragon (Start All).
2. Solo la primera vez: doble clic en `instalar.bat`.
3. Doble clic en `iniciar_bot.bat` (deja la ventana abierta: es el motor).
4. Se abre `http://localhost/trading%20bot/` → ingresa tu correo y contraseña de IQ Option.
5. Ajusta la configuración y pulsa **Iniciar bot**.

## Estructura
- `index.php`, `assets/` — panel web (Laragon/Apache)
- `api.php` — puente PHP → motor Python
- `bot/server.py` — motor: sesión IQ Option, bucle de trading, gestión de riesgo
- `bot/strategy.py` — estrategia (cruce EMA 9/21 + filtro RSI 14)
- `data/trades.db` — historial (SQLite), `data/token.txt` — token local

## Seguridad
- Fuerza la cuenta PRACTICE y lo verifica antes de cada operación; si no es demo, no opera.
- La contraseña solo vive en memoria del motor; nunca se escribe en disco.
- El motor escucha solo en 127.0.0.1 y exige token.
- Stop loss, take profit, máximo de operaciones y pausa tras pérdidas seguidas.

Usa una librería NO oficial (`iqoptionapi`): IQ Option puede cambiar su protocolo y romperla.
