#!/usr/bin/env bash
# Build lại 2 asset đã biên dịch sẵn cho trang /admin (không cần chạy trên Vercel):
#   static/js/admin/dashboard_maple_react.js  (React + ReactDOM + JSX đã compile)
#   static/css/admin_maple.css               (Tailwind utilities dùng trong dashboard)
#
# Chỉ cần chạy lại khi sửa static/js/admin/dashboard_maple_react.jsx
# hoặc templates/admin/dashboard.html.
#
# Yêu cầu: node >= 18 (dùng npx, không thêm package.json vào repo để Vercel không
# tưởng đây là project Node).
set -euo pipefail
cd "$(dirname "$0")/.."

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "[1/2] Build Tailwind CSS (chỉ class có trong dashboard)..."
printf '@tailwind base;\n@tailwind components;\n@tailwind utilities;\n' > "$TMP/in.css"
npx -y tailwindcss@3.4.17 \
  --content "templates/admin/dashboard.html,static/js/admin/dashboard_maple_react.jsx,static/js/admin/dashboard.js" \
  --minify -i "$TMP/in.css" -o static/css/admin_maple.css

echo "[2/2] Bundle React + JSX -> static/js/admin/dashboard_maple_react.js..."
npm --prefix "$TMP" i -s --no-audit --no-fund react@18.3.1 react-dom@18.3.1 >/dev/null
{
  echo 'import * as React from "react";'
  echo 'import * as ReactDOM from "react-dom";'
  echo 'globalThis.React = React; globalThis.ReactDOM = ReactDOM;'
  cat static/js/admin/dashboard_maple_react.jsx
} > "$TMP/entry.jsx"

NODE_PATH="$TMP/node_modules" npx -y esbuild@0.24.0 "$TMP/entry.jsx" --bundle --minify --target=es2018 \
  --format=iife --loader:.jsx=jsx --outfile=static/js/admin/dashboard_maple_react.js

echo "OK: đã ghi static/css/admin_maple.css + static/js/admin/dashboard_maple_react.js"
