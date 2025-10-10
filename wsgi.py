from app import app
import logging

logging.basicConfig(
    format='%(asctime)s %(process)d,%(threadName)s %(thread)d, %(filename)s:%(lineno)d [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    level=logging.INFO)
gunicorn_logger = logging.getLogger('gunicorn.error')
app.logger.handlers = gunicorn_logger.handlers
app.logger.setLevel(gunicorn_logger.level)
