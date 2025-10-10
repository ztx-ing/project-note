workers = 1
worker_class = 'gevent'
worker_connections = 1000
backlog = 2048
timeout = 600
keepalive = 24
graceful_timeout = 30

loglevel = "info"
errorlog = "/doc_recognition/log/error.log"
accesslog = "/doc_recognition/log/access.log"
