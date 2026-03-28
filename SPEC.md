# Web Terminal Emulator Specification

## Project Overview
- **Project name**: TermVue (Browser-based Terminal)
- **Type**: Web application (Python backend + HTML/JS frontend)
- **Core functionality**: Real-time terminal emulation in browser via WebSocket, displaying actual server shell
- **Target users**: Developers who need browser-based terminal access

## Technical Stack
- **Backend**: Flask + Flask-SocketIO
- **Terminal**: python-pty for pseudo-terminal
- **Frontend**: xterm.js for terminal UI

## UI/UX Specification

### Layout Structure
- Full viewport terminal (100vw x 100vh)
- No scrollbars on body, terminal handles scrolling
- Terminal fills entire browser window

### Visual Design
- **Background**: #0d1117 (dark terminal background)
- **Text color**: #c9d1d9 (GitHub dark mode terminal style)
- **Cursor**: Block cursor, #58a6ff (blue)
- **Font**: "JetBrains Mono", "Fira Code", "Consolas", monospace
- **Font size**: 14px
- **Line height**: 1.2
- **Cursor blink**: enabled

### Components
- xterm.js terminal instance
- Fit addon for responsive sizing
- WebSocket connection status indicator (subtle)

## Functionality Specification

### Core Features
1. **Real-time terminal streaming**: Server PTY output streamed to browser via WebSocket
2. **Input handling**: Keyboard input from browser sent to PTY via WebSocket
3. **Terminal resize**: Window resize triggers PTY resize
4. **Shell**: Default system shell (/bin/bash or /bin/sh)

### User Interactions
- Type in browser terminal → input sent to server PTY
- Click terminal → focuses for input
- Resize browser window → terminal resizes accordingly

### Data Flow
1. Client connects via WebSocket
2. Server spawns PTY with shell
3. PTY output → WebSocket → xterm.js
4. xterm.js keystrokes → WebSocket → PTY input

## Acceptance Criteria
- [ ] Server starts on port 4321
- [ ] Browser shows terminal UI on http://localhost:4321
- [ ] Terminal displays shell prompt from server
- [ ] Typing in browser executes commands on server
- [ ] Command output displays in browser terminal
- [ ] Terminal resizes with browser window
