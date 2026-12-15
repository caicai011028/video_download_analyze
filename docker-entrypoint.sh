#!/bin/sh
set -e

# 后台启动后端 API（仅内网 127.0.0.1:8000）
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!

# 后台启动 nginx（对外 80），由 nginx 托管前端并反代 /api
nginx -g 'daemon off;' &
NGINX_PID=$!

# 任一进程退出时关闭另一个并退出容器
trap 'kill $BACKEND_PID $NGINX_PID 2>/dev/null || true' EXIT TERM INT
while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$NGINX_PID" 2>/dev/null; do
    sleep 1
done
