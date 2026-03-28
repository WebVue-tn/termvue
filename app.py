import os
import uuid
import time
import pty
import select
import subprocess
import threading
import logging

from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from flask_socketio import SocketIO, emit, join_room, leave_room
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
import datetime

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', os.urandom(32).hex())

# Cache busting version - increment to force browser cache refresh
CACHE_VERSION = int(time.time())

# Inject cache version into all templates
@app.context_processor
def inject_cache_version():
    return dict(cache_version=CACHE_VERSION)

socketio = SocketIO(app, cors_allowed_origins='*', async_mode='threading')

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# In production, use a proper user database
USERS = {
    'admin': 'password123'
}

class User(UserMixin):
    def __init__(self, id):
        self.id = id

@login_manager.user_loader
def load_user(user_id):
    if user_id in USERS:
        return User(user_id)
    return None


class TerminalSession:
    """
    Manages a single PTY terminal session.
    Each session is bound to a specific socket ID (sid).
    """
    
    def __init__(self, sid: str, socketio: SocketIO):
        self.sid = sid
        self.socketio = socketio
        self.master_fd = None
        self.process = None
        self.running = False
        self.last_activity = time.time()
        self.thread = None
        
        self._start_shell()
    
    def _start_shell(self):
        """Spawn a new PTY with bash shell."""
        try:
            self.master_fd, slave_fd = pty.openpty()
            
            env = os.environ.copy()
            env['TERM'] = 'xterm-256color'
            env['COLORTERM'] = 'truecolor'
            
            self.process = subprocess.Popen(
                ['bash', '-l'],  # Login shell for proper env
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                preexec_fn=os.setsid,
                env=env
            )
            
            os.close(slave_fd)
            self.running = True
            self.last_activity = time.time()
            
            # Start output reader thread
            self.thread = threading.Thread(target=self._read_output, daemon=True)
            self.thread.start()
            
            logger.info(f"Started terminal session for sid={self.sid[:8]}...")
            
        except Exception as e:
            logger.error(f"Failed to start shell for sid={self.sid}: {e}")
            self.socketio.emit('terminal_output', {
                'data': f'\r\n\x1b[31mFailed to start shell: {e}\x1b[0m\r\n'
            }, room=self.sid)
    
    def _read_output(self):
        """Continuously read PTY output and emit to socket room."""
        while self.running and self.master_fd:
            try:
                ready, _, _ = select.select([self.master_fd], [], [], 0.1)
                
                if ready:
                    try:
                        data = os.read(self.master_fd, 65536)
                        if data:
                            text = data.decode('utf-8', errors='replace')
                            # CRITICAL: Emit to specific room (sid), not broadcast
                            self.socketio.emit('terminal_output', {
                                'data': text,
                                'session_id': self.sid
                            }, room=self.sid)
                            self.last_activity = time.time()
                        else:
                            # EOF - shell exited
                            break
                    except OSError:
                        break
                        
            except Exception as e:
                logger.error(f"Error reading output for sid={self.sid}: {e}")
                break
        
        # Shell exited
        self.running = False
        self.socketio.emit('session_closed', {
            'session_id': self.sid,
            'message': 'Shell exited'
        }, room=self.sid)
        logger.info(f"Terminal session ended for sid={self.sid[:8]}...")
    
    def write_input(self, data: str):
        """Write user input to PTY."""
        if self.master_fd and self.running:
            try:
                os.write(self.master_fd, data.encode('utf-8'))
                self.last_activity = time.time()
            except OSError as e:
                logger.error(f"Failed to write input for sid={self.sid}: {e}")
    
    def resize(self, cols: int, rows: int):
        """Resize PTY window."""
        if self.master_fd:
            try:
                import fcntl
                import termios
                import struct
                winsize = struct.pack('HHHH', rows, cols, 0, 0)
                fcntl.ioctl(self.master_fd, termios.TIOCSWINSZ, winsize)
                self.last_activity = time.time()
            except Exception as e:
                logger.error(f"Failed to resize for sid={self.sid}: {e}")
    
    def is_idle(self, timeout: int = 3600) -> bool:
        """Check if session has been idle too long."""
        return (time.time() - self.last_activity) > timeout
    
    def close(self):
        """Clean up session resources."""
        self.running = False
        
        if self.master_fd:
            try:
                os.close(self.master_fd)
            except:
                pass
            self.master_fd = None
        
        if self.process:
            try:
                self.process.terminate()
                self.process.wait(timeout=2)
            except:
                try:
                    self.process.kill()
                except:
                    pass
        
        logger.info(f"Closed terminal session sid={self.sid[:8]}...")


class TerminalManager:
    """
    Manages all terminal sessions with proper isolation.
    Maps socket IDs to TerminalSession instances.
    """
    
    def __init__(self, socketio: SocketIO):
        self.socketio = socketio
        self.sessions: dict = {}
        self.lock = threading.Lock()
        
        # Start cleanup thread
        self.cleanup_thread = threading.Thread(target=self._cleanup_loop, daemon=True)
        self.cleanup_thread.start()
    
    def _cleanup_loop(self):
        """Periodically clean up idle sessions."""
        while True:
            time.sleep(60)
            self.cleanup_idle_sessions()
    
    def cleanup_idle_sessions(self, timeout: int = 3600):
        """Remove sessions idle for more than timeout seconds."""
        with self.lock:
            idle_sids = [
                sid for sid, sess in self.sessions.items() 
                if sess.is_idle(timeout)
            ]
            
            for sid in idle_sids:
                logger.info(f"Cleaning up idle session sid={sid[:8]}...")
                sess = self.sessions.pop(sid, None)
                if sess:
                    sess.close()
                    self.socketio.emit('session_expired', {
                        'session_id': sid
                    }, room=sid)
    
    def create_session(self, sid: str) -> TerminalSession:
        """Create a new terminal session for the given socket ID."""
        with self.lock:
            # Close existing session if any
            if sid in self.sessions:
                self.sessions[sid].close()
            
            session = TerminalSession(sid, self.socketio)
            self.sessions[sid] = session
            return session
    
    def get_session(self, sid: str):
        """Get session by socket ID."""
        return self.sessions.get(sid)
    
    def close_session(self, sid: str):
        """Close and remove a session."""
        with self.lock:
            session = self.sessions.pop(sid, None)
            if session:
                session.close()
    
    def close_all_sessions(self):
        """Close all sessions (for shutdown)."""
        with self.lock:
            for session in list(self.sessions.values()):
                session.close()
            self.sessions.clear()


# Global terminal manager
terminal_manager = TerminalManager(socketio)


# ==================== Routes ====================

@app.route('/')
@login_required
def index():
    return render_template('index.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '')
        password = request.form.get('password', '')
        
        if username in USERS and USERS[username] == password:
            user = User(username)
            login_user(user, remember=True, duration=datetime.timedelta(days=7))
            session['user_id'] = username
            next_page = request.args.get('next') or url_for('index')
            return redirect(next_page)
        
        error = 'Invalid username or password'
    
    return render_template('login.html', error=error)


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/clear-cache')
@login_required
def clear_cache():
    """Bust browser cache by updating version"""
    global CACHE_VERSION
    CACHE_VERSION = int(time.time())
    logger.info(f"Cache cleared, new version: {CACHE_VERSION}")
    return jsonify({'status': 'ok', 'version': CACHE_VERSION})


# ==================== Socket Events ====================

@socketio.on('connect')
def handle_connect():
    """Client connected - join their personal room."""
    if not current_user.is_authenticated:
        emit('auth_required', {'message': 'Please log in'})
        return
    
    sid = request.sid
    
    # Join personal room (using socket ID)
    join_room(sid)
    
    emit('connected', {
        'session_id': sid,
        'message': 'Connected to terminal server'
    })
    
    logger.info(f"Client connected: sid={sid[:8]}..., user={current_user.id}")


@socketio.on('disconnect')
def handle_disconnect():
    """Client disconnected - clean up their session."""
    sid = request.sid
    
    # Leave room
    leave_room(sid)
    
    # Clean up terminal session
    terminal_manager.close_session(sid)
    
    logger.info(f"Client disconnected: sid={sid[:8]}...")


@socketio.on('start_session')
def handle_start_session():
    """Start a new terminal session for this client."""
    sid = request.sid
    
    session = terminal_manager.create_session(sid)
    
    emit('session_started', {
        'session_id': sid,
        'message': 'Terminal session started'
    })
    
    # Initial resize
    session.resize(80, 24)


@socketio.on('terminal_input')
def handle_terminal_input(data):
    """Handle user input from terminal."""
    sid = request.sid
    
    session = terminal_manager.get_session(sid)
    if session:
        input_data = data.get('data', '')
        session.write_input(input_data)


@socketio.on('resize')
def handle_resize(data):
    """Handle terminal resize."""
    sid = request.sid
    
    session = terminal_manager.get_session(sid)
    if session:
        cols = data.get('cols', 80)
        rows = data.get('rows', 24)
        session.resize(cols, rows)


@socketio.on('ping')
def handle_ping():
    """Keep-alive ping."""
    emit('pong')


# ==================== Main ====================

if __name__ == '__main__':
    logger.info("Starting TermVue server on port 4321...")
    socketio.run(
        app, 
        host='0.0.0.0', 
        port=4321, 
        debug=False,
        allow_unsafe_werkzeug=True
    )
