#FROM registry.digiwincloud.com.cn/teamcloud/base/python:3.10.0
FROM  registry.digiwincloud.com.cn/teamcloud/base/doc_recognition2:v2
WORKDIR /app
# 设置容器的环境变量
ENV FLASK_APP=app.py
ENV FLASK_RUN_HOST=0.0.0.0

# 暴露端口，例如 5000，让外部访问
EXPOSE 8087

COPY . .

RUN mkdir -p /doc_recognition/log && touch /doc_recognition/log/error.log && chmod +w /doc_recognition/log/error.log && ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime
#RUN pip install --no-cache-dir --default-timeout=200 -r requirements.txt -i http://172.16.2.113:18080/repository/pypi-public/simple --trusted-host 172.16.2.113
#RUN pip install --no-cache-dir --default-timeout=200 -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
RUN pip install --no-cache-dir --default-timeout=200 opencv-python==4.12.0.88 img2pdf==0.6.3 pillow==12.0.0 cryptography==46.0.3 -i https://pypi.tuna.tsinghua.edu.cn/simple
ENTRYPOINT ["gunicorn", "-c","gunicorn.py","wsgi:app" ,"-b", "0.0.0.0:8087"]

#ENTRYPOINT  ["tail","-f","/dev/null"]