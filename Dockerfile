FROM python:3.10.0

WORKDIR /app
# 设置容器的环境变量
ENV FLASK_APP=app.py
ENV FLASK_RUN_HOST=0.0.0.0

# 暴露端口，例如 5000，让外部访问
EXPOSE 8087

COPY . .

RUN mkdir -p /rag/log && touch /rag/log/error.log && chmod +w /rag/log/error.log && ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime
RUN pip install --no-cache-dir -r requirements.txt -i http://172.16.2.113:18080/repository/pypi-public/simple --trusted-host 172.16.2.113
#RUN pip install --no-cache-dir -r requirements.txt -i http://172.16.101.224:18080/repository/pypi-public/simple --trusted-host 172.16.101.224
ENTRYPOINT ["gunicorn", "-c","gunicorn.py","wsgi:app" ,"-b", "0.0.0.0:8087"]
