import logging
import logging.handlers
import os

def setup_logging():
    log_dir = "logs"
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)

    log_file = os.path.join(log_dir, "app.log")

    # Get the root logger
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    # Check if handlers are already configured to avoid duplicates
    if logger.hasHandlers():
        return

    # Create console handler
    c_handler = logging.StreamHandler()
    c_handler.setLevel(logging.INFO)

    # Create file handler (Rotating: 10MB, keep 5 backups)
    f_handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=10*1024*1024, backupCount=5, encoding='utf-8')
    f_handler.setLevel(logging.INFO)

    # Create formatter
    log_format = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    c_handler.setFormatter(log_format)
    f_handler.setFormatter(log_format)

    # Add handlers to the logger
    logger.addHandler(c_handler)
    logger.addHandler(f_handler)
    setup_error_logs(log_dir, root=logger)
    install_crash_hooks()


FRONTEND_LOGGER = 'frontend'
LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
MAX_CLIENT_TEXT = 2000


class _ServerErrors(logging.Filter):
    """Errors, plus the warnings that mean the server stopped answering."""

    def filter(self, record):
        if record.name == FRONTEND_LOGGER:
            return False
        message = record.getMessage()
        if 'has been deleted' in message and message.startswith('The parent'):
            return False  # NiceGUI: the page closed while a timer was running; nobody is left to see it
        return record.levelno >= logging.ERROR or 'Event loop stalled' in str(record.msg)


def _rotating(path):
    handler = logging.handlers.RotatingFileHandler(path, maxBytes=10*1024*1024, backupCount=5, encoding='utf-8')
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt='%Y-%m-%d %H:%M:%S'))
    return handler


def setup_error_logs(log_dir="logs", root=None):
    """errors.log: what went wrong on the server. frontend.log: what went wrong in the browsers."""
    os.makedirs(log_dir, exist_ok=True)
    root = root or logging.getLogger()

    server = _rotating(os.path.join(log_dir, "errors.log"))
    server.setLevel(logging.WARNING)
    server.addFilter(_ServerErrors())
    root.addHandler(server)

    frontend = logging.getLogger(FRONTEND_LOGGER)
    for old in list(frontend.handlers):
        frontend.removeHandler(old)
        old.close()
    frontend.setLevel(logging.INFO)
    frontend.propagate = False  # its own file only
    frontend.addHandler(_rotating(os.path.join(log_dir, "frontend.log")))


def _clean(value, limit):
    text = value if isinstance(value, str) else ('' if value is None else str(value))
    return ' '.join(text.split())[:limit]


def client_error_line(report, user, agent):
    """One line per browser report. The text comes from outside: no line breaks, bounded length."""
    kind = _clean(report.get('kind'), 20).split(' ')[0] or 'error'
    parts = [f"[{kind}]", f"user={_clean(user, 60) or '-'}", f"page={_clean(report.get('page'), 200) or '-'}",
             _clean(report.get('message'), MAX_CLIENT_TEXT)]
    source = _clean(report.get('source'), 300)
    if source:
        parts.append(f'at {source}')
    line = ' '.join(parts)
    agent = _clean(agent, 200)
    return f'{line} | {agent}' if agent else line


def record_client_error(report, user=None, agent=None):
    logging.getLogger(FRONTEND_LOGGER).error(client_error_line(report, user, agent))


def install_crash_hooks():
    """Exceptions nobody caught, in the main thread or any other, reach the logs too."""
    import sys
    import threading

    crash = logging.getLogger('crash')

    def on_exception(kind, value, trace):
        if not issubclass(kind, KeyboardInterrupt):
            crash.critical('Uncaught exception', exc_info=(kind, value, trace))

    sys.excepthook = on_exception
    threading.excepthook = lambda args: crash.error(
        'Uncaught exception in thread %s', getattr(args.thread, 'name', '?'),
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
