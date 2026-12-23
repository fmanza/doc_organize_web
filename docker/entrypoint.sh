#!/bin/sh
# Aplica las migraciones de config.db y ejecuta el comando del contenedor (API o worker).
set -eu
# torch no crea la carpeta de PYTORCH_KERNEL_CACHE_PATH (solo la de por defecto): se prepara en el tmpfs.
if [ -n "${PYTORCH_KERNEL_CACHE_PATH:-}" ]; then mkdir -p "$PYTORCH_KERNEL_CACHE_PATH"; fi
# Proxies de los que uvicorn acepta X-Forwarded-For y X-Forwarded-Proto. Lo que entra por el puerto publicado desde el
# propio host (el proxy inverso) llega desde la puerta de enlace de la red de Docker: por defecto, solo ella y local.
if [ -z "${FORWARDED_ALLOW_IPS:-}" ]; then
  FORWARDED_ALLOW_IPS=127.0.0.1,::1
  # /proc/net/route da la puerta de enlace en hexadecimal, con los octetos al revés.
  gateway=$(awk '$2 == "00000000" && $3 != "00000000" { print $3; exit }' /proc/net/route 2>/dev/null || true)
  if [ -n "$gateway" ]; then
    # shellcheck disable=SC2046,SC2183  # cuatro octetos: cuatro argumentos
    gateway=$(printf '%d.%d.%d.%d' $(echo "$gateway" | sed 's/\(..\)\(..\)\(..\)\(..\)/0x\4 0x\3 0x\2 0x\1/'))
    FORWARDED_ALLOW_IPS="$FORWARDED_ALLOW_IPS,$gateway"
  fi
  export FORWARDED_ALLOW_IPS
fi
cd /app
alembic upgrade head
exec "$@"
