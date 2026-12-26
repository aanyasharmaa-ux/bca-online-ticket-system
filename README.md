# TransitOS Backend

Flask + PyMySQL backend for **TransitOS**, connected to the shared TiDB Cloud database (`bus_ticket`).

## Setup (for team members)

1. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Install packages:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill in your TiDB Cloud credentials (`DB_NAME=bus_ticket` and the path to `isrgrootx1.pem`).
4. Start the server:
   ```powershell
   python app.py
   ```
5. Open `http://127.0.0.1:5000/api/v1/health` in your browser — you should see `{"status": "ok"}`.

## Database SQL Scripts

- `database/002_*.sql` through `database/009_*.sql` were run on the shared TiDB Cloud **`bus_ticket`** database.
- `database/001_create_database.sql` is only a reference template for local MySQL practice.
