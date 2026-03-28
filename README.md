# TermVue

Browser-based terminal emulator with multi-tab support.

## Features

- 🖥️ Real terminal access via web browser
- 📑 Multi-tab support with isolated sessions
- 🔐 Authentication with Flask-Login
- 🔄 Automatic session cleanup (1 hour idle timeout)
- 🎨 GitHub dark theme with xterm.js
- 📱 Responsive design

## Tech Stack

- **Backend**: Flask + Flask-SocketIO
- **Frontend**: xterm.js + Socket.IO
- **Terminal**: Python PTY

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run server
python app.py
```

Access at http://localhost:4321

## Default Credentials

- Username: `admin`
- Password: `password123`

## Configuration

Set environment variables:
- `SECRET_KEY`: Flask secret key (auto-generated if not set)

## License

MIT
